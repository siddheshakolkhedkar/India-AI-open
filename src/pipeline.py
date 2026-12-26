"""Load, clean and analyze the Zippto Night Owl dataset."""

import argparse
import csv
import json
from contextlib import contextmanager
from pathlib import Path

import duckdb

if __package__:
    from .experiment import prepare_experiment
    from .validation import (
        render_reconciliation,
        render_unit_economics,
        unit_economics_exports,
        validate_cleaning,
        validate_unit_economics,
    )
else:
    from experiment import prepare_experiment
    from validation import (
        render_reconciliation,
        render_unit_economics,
        unit_economics_exports,
        validate_cleaning,
        validate_unit_economics,
    )


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATABASE_PATH = PROJECT_ROOT / "data" / "zippto.duckdb"
INGESTION_SQL = PROJECT_ROOT / "sql" / "01_ingestion.sql"
CLEANING_SQL = PROJECT_ROOT / "sql" / "03_cleaning.sql"
UNIT_ECONOMICS_SQL = PROJECT_ROOT / "sql" / "04_unit_economics.sql"
EXPERIMENT_SQL = PROJECT_ROOT / "sql" / "06_experiment_base.sql"
RECONCILIATION = PROJECT_ROOT / "reports" / "cleaning_reconciliation.md"
UNIT_ECONOMICS_REPORT = PROJECT_ROOT / "reports" / "unit_economics.md"

SOURCES = {
    "raw.orders": "orders.csv",
    "raw.customers": "customers.csv",
    "raw.stores": "stores.csv",
    "raw.riders": "riders.csv",
    "raw.experiment_assignment": "experiment_assignment.csv",
    "raw.rider_costs": "cost_rider_by_hour.csv",
    "raw.cost_sheet": "cost_sheet.json",
}


def execute_sql_script(connection: duckdb.DuckDBPyConnection, path: Path) -> None:
    connection.execute(path.read_text(encoding="utf-8"))


def count_source_records(path: Path) -> int:
    if path.suffix == ".json":
        with path.open(encoding="utf-8") as source:
            if not isinstance(json.load(source), dict):
                raise ValueError(f"Expected a single JSON object in {path}")
        return 1

    with path.open(encoding="utf-8", newline="") as source:
        records = csv.reader(source, strict=True)
        next(records)  # Header
        return sum(1 for record in records if record)


@contextmanager
def transaction(connection: duckdb.DuckDBPyConnection):
    connection.begin()
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def _load_raw(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, int, int]]:
    connection.execute("SET VARIABLE raw_dir = ?", [RAW_DIR.as_posix()])
    execute_sql_script(connection, INGESTION_SQL)
    counts = []
    for table, filename in SOURCES.items():
        expected = count_source_records(RAW_DIR / filename)
        (loaded,) = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        if expected != loaded:
            raise ValueError(f"{table}: {expected:,} source records, {loaded:,} loaded rows")
        counts.append((table, expected, loaded))
    return counts


def ingest(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, int, int]]:
    with transaction(connection):
        return _load_raw(connection)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ingest-only", action="store_true", help="Load and validate the raw data only.")
    mode.add_argument("--clean-only", action="store_true", help="Clean and validate the existing raw tables.")
    args = parser.parse_args()

    counts = []
    report = None
    economics_report = None
    with duckdb.connect(str(DATABASE_PATH)) as connection:
        with transaction(connection):
            if not args.clean_only:
                counts = _load_raw(connection)
            if not args.ingest_only:
                execute_sql_script(connection, CLEANING_SQL)
                checks = validate_cleaning(connection)
                report = render_reconciliation(connection, checks)
            if not args.ingest_only and not args.clean_only:
                execute_sql_script(connection, UNIT_ECONOMICS_SQL)
                economics_checks = validate_unit_economics(connection)
                economics_report = render_unit_economics(connection, economics_checks, checks)
                economics_exports = unit_economics_exports(connection)
                experiment_checks = prepare_experiment(connection, EXPERIMENT_SQL)

    if counts:
        print("Raw ingestion validation")
        print(f"{'Table':<28} {'Source':>10} {'Loaded':>10}  Result")
        for table, expected, loaded in counts:
            print(f"{table:<28} {expected:>10,} {loaded:>10,}  PASS")
    if report is not None:
        RECONCILIATION.parent.mkdir(exist_ok=True)
        RECONCILIATION.write_text(report, encoding="utf-8")
        print(f"Cleaning validation: {len(checks)} checks passed")
        print(f"Wrote {RECONCILIATION}")
    if economics_report is not None:
        UNIT_ECONOMICS_REPORT.write_text(economics_report, encoding="utf-8")
        for filename, (columns, rows) in economics_exports.items():
            with (UNIT_ECONOMICS_REPORT.parent / filename).open("w", encoding="utf-8", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(columns)
                writer.writerows(rows)
        print(f"Unit economics validation: {len(economics_checks)} checks passed")
        print(f"Wrote {UNIT_ECONOMICS_REPORT} and {len(economics_exports)} CSV reports")
        print(f"Experiment dataset validation: {len(experiment_checks)} checks passed")


if __name__ == "__main__":
    main()
