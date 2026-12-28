"""Build a local dashboard release from already downloaded, verified source files.

Run initial acquisition, schema setup, historical selection/download and the base
2025/reference load first. Resume an interrupted build with an explicit
--start-at stage after reviewing its log; completed stages are never auto-skipped.
This keeps a progress file from being mistaken for proof that data is still valid.
"""

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
import sys

from filelock import FileLock, Timeout


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
LOGS = LOCAL / "build_logs"
STATUS = LOCAL / "build_status.json"
# Keep this administrator step in the same checked subprocess/log flow as stages.
GRANTS_CODE = """from src.database import ROOT, connect, verify_target
with connect() as connection:
    verify_target(connection)
    connection.execute((ROOT / 'sql/dcl/dashboard_reader.sql').read_text(encoding='utf-8'))
print('Dashboard reader grants applied.')
"""
# Order matters: validate reports before publishing, then pin dependent caches to
# that release. A final read-only check tests what the dashboard will consume.
STAGES = (
    ("profile", ["-m", "src.historical", "profile", "--workers", "2"]),
    ("load-history", ["-m", "src.load_history", "--all", "--tune"]),
    ("history-audit", ["-m", "src.history_audit"]),
    ("analytics", ["-m", "src.analytics"]),
    ("national-cache", ["-m", "src.analytics", "--cache-national"]),
    ("analytics-audit", ["-m", "src.analytics_audit"]),
    ("reports", ["-m", "src.analysis", "national", "quality", "postcode",
                 "check_national", "check_median", "region", "country_type"]),
    ("growth-report", ["-m", "src.analysis", "country_type_growth"]),
    ("business-validation", ["-m", "src.business_validation"]),
    ("dashboard-grants", ["-c", GRANTS_CODE]),
    ("publish", ["-m", "src.dashboard_data", "--publish-existing"]),
    ("postcode-cache", ["-m", "src.postcode_analysis", "--refresh"]),
    ("property-sales", ["-m", "src.property_sales"]),
    ("buyer-tools", ["-m", "src.buyer_tools"]),
    ("market-map", ["-m", "src.market_map"]),
    ("top-rankings", ["-m", "src.property_rankings", "--refresh"]),
    ("housing-context", ["-m", "src.housing_context", "--refresh"]),
    ("check", ["-m", "src.dashboard_data", "--check"]),
)
NAMES = [name for name, _ in STAGES]


def now():
    """Use UTC so progress and log times stay unambiguous across clock changes."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def save_status(status):
    """Replace the whole progress file so readers never see half-written JSON."""
    status["updated_at"] = now()
    temporary = STATUS.with_suffix(".json.part")
    temporary.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    temporary.replace(STATUS)


def build(start, stop):
    """Stop on failure so later stages cannot publish partially prepared results.

    Status describes this attempt; append-only per-stage logs preserve earlier
    attempts so the operator can choose a safe explicit resume point.
    """
    status = {"started_at": now(), "start_at": start, "stop_after": stop,
              "completed": [], "current": None, "error": None, "log": None}
    save_status(status)
    for name, arguments in STAGES[NAMES.index(start):NAMES.index(stop) + 1]:
        log = LOGS / f"{name}.log"
        status.update(current=name, error=None, log=log.relative_to(ROOT).as_posix())
        save_status(status)
        print(f"Started {name}; log: {status['log']}", flush=True)
        try:
            with log.open("a", encoding="utf-8") as stream:
                stream.write(f"\n=== Started {name} at {now()} ===\n")
                stream.flush()
                # Use this environment's Python, unbuffered, with one ordered log.
                result = subprocess.run([sys.executable, "-u", *arguments], cwd=ROOT,
                                        stdout=stream, stderr=subprocess.STDOUT, check=False)
            if result.returncode:
                status["error"] = {"stage": name, "returncode": result.returncode}
                save_status(status)
                print(f"Failed {name}; log: {status['log']}", flush=True)
                # subprocess represents a signal as -N; shells report it as 128+N.
                return result.returncode if result.returncode > 0 else 128 - result.returncode
        except KeyboardInterrupt:
            status["error"] = {"stage": name, "reason": "interrupted"}
            save_status(status)
            print(f"Interrupted {name}; log: {status['log']}", flush=True)
            return 130
        except OSError as error:
            status["error"] = {"stage": name, "reason": type(error).__name__}
            save_status(status)
            print(f"Could not run {name}; log: {status['log']}", flush=True)
            return 1
        status["completed"].append(name)
        status["current"] = None
        save_status(status)
        print(f"Completed {name}; log: {status['log']}", flush=True)
    return 0


def main(argv=None):
    """Choose an explicit stage range and prevent competing release builds."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-at", choices=NAMES, default=NAMES[0])
    parser.add_argument("--stop-after", choices=NAMES, default=NAMES[-1])
    args = parser.parse_args(argv)
    if NAMES.index(args.stop_after) < NAMES.index(args.start_at):
        parser.error("--stop-after must be at or after --start-at")
    LOGS.mkdir(parents=True, exist_ok=True)
    try:
        # Fail immediately rather than queue an unintended second expensive build.
        with FileLock(LOCAL / "build_release.lock", timeout=0):
            return build(args.start_at, args.stop_after)
    except Timeout:
        print("A dashboard release build is already running.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
