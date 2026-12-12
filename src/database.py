"""Guard access to the local capstone database and install its ingestion schema.

Loaders use the administrative connection; the dashboard has a separate reader
login and secret. Both paths enforce the same local database target so a copied
environment setting cannot redirect setup or ingestion to another database.
"""

import argparse
import logging
import os
from pathlib import Path

import psycopg
from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parents[1]
TARGET = "property_capstone_dev"
DASHBOARD_USER = "dashboard_reader"
LOG = logging.getLogger(__name__)
SCRIPTS = (
    "01_create_schemas.sql",
    "02_create_source_registry.sql",
    "03_create_staging_tables.sql",
    "04_create_dimension_tables.sql",
    "05_create_fact_tables.sql",
    "06_create_indexes.sql",
)
TABLES = {
    "staging": {"price_paid", "cpih", "postcode_directory"},
    "core": {"source_file", "dim_geography", "dim_inflation",
             "dim_property_type", "fact_transactions"},
    "analytics": set(),
}


class ConfigurationError(Exception):
    """Report an actionable setup problem without including credentials."""


def connect():
    """Return an administrative connection using environment or root .env settings.

    The caller owns the connection context and therefore its commit or rollback.
    Password interpolation is disabled so characters in a secret remain literal.
    """
    load_dotenv(ROOT / ".env", interpolate=False)
    return _connect(os.getenv("PGUSER"), os.getenv("PGPASSWORD"),
                    "Set PGUSER and PGPASSWORD in the local .env file.")


def connect_dashboard():
    """Return the fixed dashboard reader login using its separate password.

    Reading .env.dashboard directly avoids loading administrative credentials
    into this path. A missing reader password is an error, never an admin fallback.
    Database grants, rather than the Python caller, enforce the reader's limits.
    """
    settings = dotenv_values(ROOT / ".env.dashboard", interpolate=False)
    password = os.environ.get("DASHBOARD_PGPASSWORD", settings.get("DASHBOARD_PGPASSWORD"))
    return _connect(DASHBOARD_USER, password,
                    "Set DASHBOARD_PGPASSWORD in the local .env.dashboard file.", settings)


def _connect(username, password, missing_message, settings=None):
    """Validate settings and return a connection pinned to the loopback interface.

    Environment settings override file settings, but cannot override the target
    guard. Supplying hostaddr also avoids a hostname resolving outside loopback.
    Configuration errors contain setup advice without including secret values.
    """
    settings = settings or {}
    host = os.getenv("PGHOST", settings.get("PGHOST") or "localhost")
    database = os.getenv("PGDATABASE", settings.get("PGDATABASE") or TARGET)
    try:
        port = int(os.getenv("PGPORT", settings.get("PGPORT") or "5432"))
    except ValueError as error:
        raise ConfigurationError("PGPORT must be an integer.") from error
    if not 1 <= port <= 65535:
        raise ConfigurationError("PGPORT must be between 1 and 65535.")
    if host not in {"localhost", "127.0.0.1", "::1"} or database != TARGET:
        raise ConfigurationError(f"Only the local {TARGET} database is allowed.")
    if not username or not password:
        raise ConfigurationError(missing_message)
    connection = psycopg.connect(
        host=host, hostaddr="::1" if host == "::1" else "127.0.0.1",
        port=port, dbname=database, user=username, password=password,
        connect_timeout=5,
    )
    return connection


def verify_target(connection):
    """Check the server's actual database and version before project operations.

    Client settings alone cannot prove which database answered. PostgreSQL 15 is
    the minimum supported version for the checked-in schema definitions.
    """
    target, version = connection.execute(
        "SELECT current_database(), current_setting('server_version')"
    ).fetchone()
    if target != TARGET:
        raise ConfigurationError(f"The server did not confirm the required database {TARGET}.")
    if connection.info.server_version < 150000:
        raise ConfigurationError("The project DDL requires PostgreSQL 15 or later.")
    LOG.info("Verified database %s on PostgreSQL %s", target, version)


def verify_catalog(connection):
    """Reject incomplete or changed ingestion tables, constraints and indexes.

    Exact inventories catch schema drift before a load can rely on missing
    validation or keys. Analytics objects are managed separately, so this check
    requires its schema but inventories only staging and core tables.
    """
    schemas = set(TABLES)
    present = {name for name, in connection.execute(
        "SELECT nspname FROM pg_namespace WHERE nspname = ANY(%s)", (sorted(schemas),)
    )}
    if present != schemas:
        raise ConfigurationError("The required project schemas are missing.")
    ingestion_schemas = [schema for schema, tables in TABLES.items() if tables]
    rows = connection.execute("""
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_schema = ANY(%s) AND table_type = 'BASE TABLE'
    """, (ingestion_schemas,)).fetchall()
    expected = set()
    for schema, tables in TABLES.items():
        for table in tables:
            expected.add((schema, table))
    if set(rows) != expected:
        raise ConfigurationError("The project table inventory differs from the expected eight tables.")
    constraints = connection.execute("""
        SELECT n.nspname, c.contype::text, COUNT(*), BOOL_AND(c.convalidated)
        FROM pg_constraint AS c
        JOIN pg_namespace AS n ON n.oid = c.connamespace
        WHERE n.nspname = ANY(%s) AND c.contype IN ('p', 'f', 'u', 'c')
        GROUP BY n.nspname, c.contype
    """, (ingestion_schemas,)).fetchall()
    expected_counts = {
        ("core", "p"): 5, ("core", "f"): 7, ("core", "u"): 2, ("core", "c"): 18,
        ("staging", "p"): 3, ("staging", "f"): 3, ("staging", "c"): 3,
    }
    if {(schema, kind): count for schema, kind, count, _ in constraints} != expected_counts:
        raise ConfigurationError("The primary, foreign, unique or check constraint counts differ.")
    if not all(validated for _, _, _, validated in constraints):
        raise ConfigurationError("A project constraint is not validated.")
    required = connection.execute("""
        SELECT table_schema, COUNT(*)
        FROM information_schema.columns
        WHERE table_schema = ANY(%s) AND is_nullable = 'NO'
        GROUP BY table_schema
    """, (ingestion_schemas,)).fetchall()
    if dict(required) != {"core": 20, "staging": 6}:
        raise ConfigurationError("The required-column inventory differs.")
    indexes = connection.execute("""
        SELECT ns.nspname, idx.relname, i.indisvalid AND i.indisready
        FROM pg_index AS i
        JOIN pg_class AS idx ON idx.oid = i.indexrelid
        JOIN pg_namespace AS ns ON ns.oid = idx.relnamespace
        WHERE ns.nspname = ANY(%s)
    """, (ingestion_schemas,)).fetchall()
    expected_indexes = {(schema, f"{table}_pkey") for schema, table in expected}
    expected_indexes.update(("core", name) for name in (
        "source_file_snapshot_key", "dim_property_type_property_type_name_key",
        "fact_transactions_transfer_date_idx", "fact_transactions_geography_idx",
        "fact_transactions_inflation_idx", "fact_transactions_source_uuid_idx",
        "dim_geography_region_idx",
    ))
    if {(schema, name) for schema, name, _ in indexes} != expected_indexes:
        raise ConfigurationError("The project index inventory differs.")
    if not all(valid for _, _, valid in indexes):
        raise ConfigurationError("A project index is not valid and ready.")
    LOG.info("Verified three schemas and eight ingestion tables, %d key/check constraints, "
             "%d required columns and %d indexes",
             sum(expected_counts.values()), sum(dict(required).values()), len(indexes))


def setup(connection):
    """Create or verify the schema inside the caller's single transaction.

    The transaction lock prevents concurrent setup/load commands from racing.
    Existing installations are verified instead of replaying DDL. Synthetic
    inserts exercise constraints inside a savepoint that is always rolled back,
    so successful validation cannot leave example records in the database.
    """
    connection.execute("SELECT pg_advisory_xact_lock(313426899)")
    present = {
        row[0] for row in connection.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname = ANY(%s)", (list(TABLES),)
        )
    }
    if present and present != set(TABLES):
        raise ConfigurationError("Only some project schemas exist. Review them before setup.")
    if not present:
        for filename in SCRIPTS:
            connection.execute((ROOT / "sql" / "ddl" / filename).read_text(encoding="utf-8-sig"))
            LOG.info("Applied %s in the setup transaction", filename)
    else:
        LOG.info("Project schemas already exist. Checking them without replaying DDL.")
    verify_catalog(connection)
    # A forced rollback to this savepoint removes even successful synthetic writes.
    connection.execute("SAVEPOINT synthetic_validation")
    connection.execute((ROOT / "sql" / "dml" / "validate_development.sql").read_text(encoding="utf-8-sig"))
    connection.execute("ROLLBACK TO SAVEPOINT synthetic_validation")
    connection.execute("RELEASE SAVEPOINT synthetic_validation")
    LOG.info("Synthetic validation passed. All synthetic writes rolled back.")


def main(argv=None):
    """Check the local connection, or explicitly apply and validate the project's DDL."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="apply and validate the project DDL")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        with connect() as connection:
            verify_target(connection)
            if args.setup:
                setup(connection)
        if args.setup:
            LOG.info("Development database setup and validation complete.")
    except ConfigurationError as error:
        LOG.error("%s", error)
        return 1
    except psycopg.Error as error:
        # Emit only diagnostic fields controlled by the server or the repository SQL.
        state = error.sqlstate or "unavailable"
        if isinstance(error, psycopg.OperationalError) and not error.sqlstate:
            LOG.error("Connection failed. Check the local service, port, account and .env password.")
        else:
            LOG.error("Database check failed [SQLSTATE %s]: %s", state,
                      error.diag.message_primary or type(error).__name__)
        return 1
    except OSError:
        LOG.error("Unable to read a project SQL file.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
