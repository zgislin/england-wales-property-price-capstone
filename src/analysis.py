"""Execute and export the capstone's read-only business analysis queries."""

import argparse
import csv
import json
from time import perf_counter

from psycopg.types.json import Jsonb

from .database import ROOT, connect, verify_target
from .historical import OUTPUT, write_json

REPORT_DIR = OUTPUT / "business_analysis"
REPORTS = (
    "national", "region", "country_type", "region_type", "postcode",
    "quality", "extremes", "check_national", "check_median", "postcode_probe", "country_type_growth",
)


def execute_report(connection, name, *, plan=False):
    """Return one approved SELECT result with its client elapsed time."""
    statement = (ROOT / "sql/dql" / f"business_{name}.sql").read_text(encoding="utf-8")
    parameters = None
    if name == "country_type_growth":
        annual = json.loads((REPORT_DIR / "country_type.json").read_text(encoding="utf-8"))["rows"]
        parameters = {"annual": Jsonb(annual)}
    started = perf_counter()
    if plan:
        data, = connection.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters).fetchone()
        return {"seconds": round(perf_counter() - started, 3), "plan": data[0]}
    cursor = connection.execute(statement, parameters)
    columns = [column.name for column in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return {"seconds": round(perf_counter() - started, 3), "columns": columns,
            "rows": json.loads(json.dumps(rows, default=str))}


def export(name, result):
    """Write only compact aggregate outputs, retaining exact decimal text."""
    write_json(REPORT_DIR / f"{name}.json", result)
    if "rows" in result:
        path = REPORT_DIR / f"{name}.csv"
        temporary = path.with_suffix(".csv.part")
        with temporary.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=result["columns"])
            writer.writeheader()
            writer.writerows(result["rows"])
        temporary.replace(path)


def main():
    """Run requested reports against the verified target in a read-only transaction."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", choices=REPORTS, nargs="+")
    parser.add_argument("--explain", action="store_true", help="record an actual query plan")
    args = parser.parse_args()
    with connect() as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        verify_target(connection)
        connection.execute("SET LOCAL work_mem = '64MB'")
        for name in args.reports:
            result = execute_report(connection, name, plan=args.explain)
            export(name + ("_plan" if args.explain else ""), result)
            summary = f"{len(result['rows'])} rows" if "rows" in result else "execution plan"
            print(f"{name}: {summary} in {result['seconds']:.3f}s", flush=True)


if __name__ == "__main__":
    main()
