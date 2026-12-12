#!/bin/bash
# Resolve paths from this script so launching outside the repository still works.
# Stop on errors or unset variables rather than start with a partial configuration.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON="$PROJECT_ROOT/.venv/bin/python"
PGDATA="$PROJECT_ROOT/.local/postgres"
PG_CTL="/Applications/Postgres.app/Contents/Versions/19/bin/pg_ctl"

if [[ ! -x "$PYTHON" ]]; then
    echo "The project Python environment is missing. Follow docs/team_setup.md to create .venv and install requirements.txt." >&2
    exit 1
fi

if [[ -f "$PGDATA/PG_VERSION" ]]; then
    # A database cluster must use its matching PostgreSQL major-version tools.
    if [[ "$(cat "$PGDATA/PG_VERSION")" != "19" ]]; then
        echo "The project database requires its matching PostgreSQL version. See docs/mac_setup.md." >&2
        exit 1
    fi
    if [[ ! -x "$PG_CTL" ]]; then
        echo "PostgreSQL 19 is missing from /Applications/Postgres.app. See docs/mac_setup.md." >&2
        exit 1
    fi
    if ! "$PG_CTL" -D "$PGDATA" status >/dev/null 2>&1; then
        # Reuse an already-running cluster; persist startup errors in its own log.
        "$PG_CTL" -D "$PGDATA" -l "$PGDATA/server.log" -w start
    fi
fi

# Validate the saved release before serving it; starting the app never rebuilds it.
"$PYTHON" -m src.dashboard_data --check
# exec lets interrupts reach Streamlit directly; loopback keeps this a local app.
exec "$PYTHON" -m streamlit run dashboard.py --server.address 127.0.0.1
