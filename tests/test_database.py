"""Verify that the database entry point is restricted to the development target."""

import os
from unittest.mock import Mock
from uuid import uuid4

import pytest
from psycopg import sql
from psycopg.errors import InsufficientPrivilege

from src import database


@pytest.fixture
def local_settings(monkeypatch):
    """Provide synthetic environment settings without reading the local .env."""
    monkeypatch.setattr(database, "load_dotenv", Mock())
    for key, value in {
        "PGHOST": "localhost",
        "PGPORT": "5432",
        "PGDATABASE": database.TARGET,
        "PGUSER": "test_user",
        "PGPASSWORD": "test_password",
    }.items():
        monkeypatch.setenv(key, value)
    connection = Mock()
    monkeypatch.setattr(database.psycopg, "connect", connection)
    return connection


@pytest.mark.parametrize(("key", "value"), [("PGDATABASE", "postgres"), ("PGHOST", "db.example.test")])
def test_connect_rejects_other_targets(monkeypatch, local_settings, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(database.ConfigurationError, match="Only the local"):
        database.connect()
    local_settings.assert_not_called()


def test_connect_opts_into_loopback(local_settings):
    database.connect()
    assert local_settings.call_args.kwargs["hostaddr"] == "127.0.0.1"
    assert local_settings.call_args.kwargs["dbname"] == database.TARGET


def test_dashboard_login_never_uses_administrative_password(monkeypatch, local_settings):
    paths = []

    def read_settings(path, **kwargs):
        paths.append(path.name)
        return {"DASHBOARD_PGPASSWORD": "reader_test_secret"}

    monkeypatch.delenv("DASHBOARD_PGPASSWORD", raising=False)
    monkeypatch.setattr(database, "dotenv_values", read_settings)
    database.connect_dashboard()
    assert paths == [".env.dashboard"]
    assert local_settings.call_args.kwargs["user"] == "dashboard_reader"
    assert local_settings.call_args.kwargs["password"] == "reader_test_secret"
    monkeypatch.setattr(database, "dotenv_values", lambda *args, **kwargs: {})
    local_settings.reset_mock()
    with pytest.raises(database.ConfigurationError, match="DASHBOARD_PGPASSWORD"):
        database.connect_dashboard()
    local_settings.assert_not_called()


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the configured restricted local login")
def test_live_dashboard_privileges_and_synthetic_write_denials():
    """Verify login privileges and exercise write denials on a rolled-back probe."""
    with database.connect_dashboard() as reader:
        database.verify_target(reader)
        assert reader.execute("SELECT current_user").fetchone() == ("dashboard_reader",)
        assert reader.execute("""
            SELECT rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolreplication, rolbypassrls,
                   EXISTS (SELECT FROM pg_auth_members WHERE member = pg_roles.oid)
            FROM pg_roles WHERE rolname = current_user
        """).fetchone() == (False,) * 7
        assert reader.execute("""
            SELECT has_schema_privilege('staging', 'USAGE'),
                   has_schema_privilege('public', 'USAGE'),
                   has_schema_privilege('analytics', 'CREATE'),
                   has_schema_privilege('core', 'CREATE'),
                   has_database_privilege(current_database(), 'TEMP'),
                   has_any_column_privilege('core.fact_transactions', 'SELECT, INSERT, UPDATE'),
                   has_table_privilege('core.fact_transactions', 'DELETE, TRUNCATE')
        """).fetchone() == (False,) * 7

    probe = sql.Identifier("core", f"capstone_permission_probe_{uuid4().hex}")
    create_probe = sql.Identifier("core", f"capstone_create_probe_{uuid4().hex}")
    with database.connect() as admin, admin.transaction(force_rollback=True):
        database.verify_target(admin)
        admin.execute(sql.SQL("CREATE TABLE {} (value integer)").format(probe))
        admin.execute("SET LOCAL ROLE dashboard_reader")
        for statement in (
            sql.SQL("INSERT INTO {} VALUES (1)").format(probe),
            sql.SQL("UPDATE {} SET value = 1").format(probe),
            sql.SQL("DELETE FROM {}").format(probe),
            sql.SQL("CREATE TABLE {} (value integer)").format(create_probe),
            sql.SQL("DROP TABLE {}").format(probe),
        ):
            with pytest.raises(InsufficientPrivilege), admin.transaction():
                admin.execute(statement)
