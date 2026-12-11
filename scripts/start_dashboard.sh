#!/bin/bash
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
    if [[ "$(cat "$PGDATA/PG_VERSION")" != "19" ]]; then
        echo "The project database requires its matching PostgreSQL version. See docs/mac_setup.md." >&2
        exit 1
    fi
    if [[ ! -x "$PG_CTL" ]]; then
        echo "PostgreSQL 19 is missing from /Applications/Postgres.app. See docs/mac_setup.md." >&2
        exit 1
    fi
    if ! "$PG_CTL" -D "$PGDATA" status >/dev/null 2>&1; then
        "$PG_CTL" -D "$PGDATA" -l "$PGDATA/server.log" -w start
    fi
fi

"$PYTHON" -m src.dashboard_data --check
exec "$PYTHON" -m streamlit run dashboard.py --server.address 127.0.0.1
