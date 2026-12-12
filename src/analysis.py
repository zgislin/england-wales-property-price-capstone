"""Run approved business SELECTs and export compact, reusable report artifacts.

SQL files define the questions and reporting populations. Python supplies their
parameters, records elapsed time and writes JSON/CSV aggregates; it does not
load raw sales or update project tables. Decimal values remain text on export
so later validation can reconstruct their exact values.
"""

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
    """Return named rows or an actual plan for a report name from REPORTS.

    The caller establishes a read-only transaction. Country/type growth consumes
    the previously exported annual aggregate as JSON, avoiding another expensive
    full-history aggregation. plan=True uses EXPLAIN ANALYZE, which executes the
    SELECT and returns timing/plan evidence instead of report rows.
    """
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
    """Write JSON and, for row results, CSV while retaining exact decimal text.

    CSV is written to a temporary sibling then replaced, so an interrupted
    export cannot leave a partially written CSV at the published report path.
    Execution-plan results have no rows and therefore need only JSON.
    """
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
    """Run CLI-selected reports with a verified target and read-only transaction.

    Read-only mode is an additional guard on this administrative connection;
    dashboard requests use a separate restricted login elsewhere in the project.
    work_mem applies only to this transaction's analytical sorting/aggregation.
    """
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
