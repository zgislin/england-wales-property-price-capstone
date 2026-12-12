#!/bin/bash
# Address only this repository's cluster, even when run from another directory.
# Fail on an unexpected command error instead of claiming the server stopped.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PGDATA="$PROJECT_ROOT/.local/postgres"
PG_CTL="/Applications/Postgres.app/Contents/Versions/19/bin/pg_ctl"

if [[ ! -f "$PGDATA/PG_VERSION" ]]; then
    echo "No project-local PostgreSQL cluster exists."
    exit 0
fi
if [[ "$(cat "$PGDATA/PG_VERSION")" != "19" ]]; then
    # Cluster files must be controlled by tools from the same major version.
    echo "The project database requires its matching PostgreSQL version. See docs/mac_setup.md." >&2
    exit 1
fi
if [[ ! -x "$PG_CTL" ]]; then
    echo "PostgreSQL 19 is missing from /Applications/Postgres.app. See docs/mac_setup.md." >&2
    exit 1
fi
if "$PG_CTL" -D "$PGDATA" status >/dev/null 2>&1; then
    # Fast shutdown rolls back active work and waits for a clean server stop.
    "$PG_CTL" -D "$PGDATA" -m fast -w stop
else
    echo "The project-local PostgreSQL server is already stopped."
fi
