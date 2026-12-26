"""Build the standalone release candidate from the private analyst workspace."""

import csv
import re
import shutil
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow.parquet as pq

from dashboard.metrics import Filters
from dashboard.public_data import ASSETS, BONUS_ASSETS, CUSTOMER_BOUNDARIES, STATISTICS, public_metrics
from src.business_questions import execute_answers, load_queries
from src.pipeline import DATABASE_PATH, PROJECT_ROOT


DESTINATION = PROJECT_ROOT / "release_candidate"
RANGES = [(start, stop - 1) for start, stop in combinations(CUSTOMER_BOUNDARIES, 2)]
SUBMISSION_DOCUMENTS = {"README.md", "AI_Judgment.md", "Zippto_CFO_Memo.pdf", "Zippto_Business_Report.pdf"}
SOURCE_FILES = (
    ".streamlit/config.toml", "dashboard/public_app.py", "dashboard/public_data.py",
    "dashboard/components.py", "dashboard/views.py", "dashboard/metrics.py", "dashboard/bonus_views.py",
    "dashboard/requirements.txt", "requirements-analysis.txt",
    "sql/01_ingestion.sql", "sql/02_data_audit.sql", "sql/03_cleaning.sql", "sql/04_unit_economics.sql",
    "sql/05_business_questions.sql", "sql/06_experiment_base.sql", "sql/07_daytime_behaviour.sql",
    "sql/07_public_dashboard.sql",
    "src/pipeline.py", "src/audit.py", "src/validation.py", "src/business_questions.py", "src/experiment.py",
    "src/treatment_effects.py", "src/novelty_analysis.py", "src/daytime_analysis.py", "src/forecast.py",
    "src/export_public_dashboard.py", "reports/public_release.md",
    "AI_USAGE.md", "reports/answer_table.md", "reports/business_answers.csv",
    "reports/cleaning_reconciliation.md", "reports/randomization_checks.md", "reports/treatment_effects.md",
)
SOURCE_ID = re.compile(r"\b(?:[OT]\d{7}(?:-R)?|C\d{6}|C_TEST_\w+|S[A-Z]{3}\d{2}|R[A-Z]{3}\d{3})\b")
FORBIDDEN_FIELDS = {
    "order_id", "customer_id", "rider_id", "store_id", "cell_id", "activity_codes", "multiplicity",
    "order_hour", "operating_date", "created_at",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def floor(values, limit, label):
    """Reject small nonzero results. Zeros can reflect structural absence."""
    minimum = min(value for value in values if value > 0)
    require(minimum >= limit, f"{label} has a positive count below {limit}")
    return minimum


def check_operational_support(connection):
    counts = connection.execute("""
        SELECT count(*), count(*) FILTER (WHERE refund_amount > 0),
            count(*) FILTER (WHERE discount > 0), count(*) FILTER (WHERE delivery_fee > 0),
            count(*) FILTER (WHERE is_on_time), count(*) FILTER (WHERE NOT is_on_time)
        FROM analytics.order_economics GROUP BY city, week_number, time_band, experiment_group
    """).fetchall()
    return floor((n for row in counts for n in row), 5, "Operational contributor support")


def check_customer_counts(connection):
    # Independent direct aggregation from delivery rows, without prefix sums.
    checks = connection.execute("""
        WITH ranges AS (SELECT unnest(?) AS week_from, unnest(?) AS week_to),
        frequencies AS (
            SELECT city, experiment_group, week_from, week_to,
                CASE WHEN grouping(time_band) = 1 THEN 'All' ELSE time_band END AS time_band,
                customer_id, count(*) AS deliveries
            FROM analytics.order_economics JOIN ranges ON week_number BETWEEN week_from AND week_to
            GROUP BY GROUPING SETS (
                (city, experiment_group, week_from, week_to, time_band, customer_id),
                (city, experiment_group, week_from, week_to, customer_id)
            )
        )
        SELECT city, experiment_group, week_from, week_to, time_band,
            count(*) AS active, count(*) FILTER (WHERE deliveries >= 2) AS repeat
        FROM frequencies GROUP BY ALL
    """, [list(start for start, _ in RANGES), list(end for _, end in RANGES)]).fetchall()
    direct = {tuple(row[:5]): tuple(row[5:]) for row in checks}
    published = connection.execute("SELECT * FROM release_customer_counts").fetchall()
    keys = {tuple(row[:5]) for row in published}
    require(len(keys) == len(published) and direct.keys() <= keys, "Unexpected customer lookup coverage")
    by_partition = defaultdict(dict)
    for city, arm, start, end, band, active, repeat in published:
        require((active, repeat) == direct.get((city, arm, start, end, band), (0, 0)), "Customer lookup mismatch")
        by_partition[city, arm][start, end + 1, band] = (active, repeat, active - repeat)

    evidence = []
    for cells in by_partition.values():
        for start, end in RANGES:
            stop = end + 1
            evidence.append(cells[start, stop, "Night"][0] + cells[start, stop, "Day"][0]
                            - cells[start, stop, "All"][0])
            for band in ("Night", "Day", "All"):
                for i, value in enumerate(cells[start, stop, band]):
                    evidence.append(value)
                    for inner_start in (x for x in CUSTOMER_BOUNDARIES if start < x <= stop):
                        for inner_stop in (x for x in CUSTOMER_BOUNDARIES if inner_start <= x < stop):
                            right = cells.get((inner_start, stop, band), (0, 0, 0))[i]
                            left = cells.get((start, inner_stop, band), (0, 0, 0))[i]
                            inside = cells.get((inner_start, inner_stop, band), (0, 0, 0))[i]
                            evidence.extend((value - right, value - left, abs(value - right - left + inside)))
    return floor(evidence, 10, "Customer count and overlap support")


def write_exports(connection, directory):
    minimum = check_operational_support(connection)
    connection.execute((PROJECT_ROOT / "sql/07_public_dashboard.sql").read_text(encoding="utf-8"))
    partitions = connection.execute("""
        SELECT count(*) FROM (
            SELECT customer_id FROM analytics.order_economics GROUP BY customer_id
            HAVING customer_id IS NULL OR count(DISTINCT city) <> 1 OR count(DISTINCT experiment_group) <> 1
                OR bool_or(city IS NULL OR experiment_group IS NULL)
        )
    """).fetchone()[0]
    require(partitions == 0, "Customers must belong to disjoint city and experiment partitions")
    connection.execute("""
        CREATE TEMP TABLE release_customer_counts AS SELECT * FROM public_customer_ranges
        WHERE week_from IN (SELECT unnest(?)) AND week_to IN (SELECT unnest(?))
    """, [list(CUSTOMER_BOUNDARIES[:-1]), [stop - 1 for stop in CUSTOMER_BOUNDARIES[1:]]])
    customer_min = check_customer_counts(connection)
    queries = {
        "operations.parquet": "SELECT * FROM public_operations ORDER BY city, week_number, time_band, experiment_group",
        "customer_counts.parquet": "SELECT * FROM release_customer_counts ORDER BY ALL",
        "store_costs_by_week.parquet": "SELECT * FROM public_store_weeks ORDER BY city, week_number",
        "break_even.parquet": """SELECT * EXCLUDE (store_id) FROM analytics.night_break_even
            WHERE scope IN ('Overall', 'City') ORDER BY scope, city""",
        "demand_sensitivity.parquet": "SELECT * FROM analytics.night_demand_sensitivity ORDER BY growth_pct",
    }
    directory.mkdir(parents=True)
    for filename, query in queries.items():
        table = connection.sql(query).to_arrow_table()
        require(not FORBIDDEN_FIELDS.intersection(table.column_names), f"Identifying field in {filename}")
        pq.write_table(table, directory / filename, compression="zstd")
    return minimum, customer_min


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def export_statistics(directory):
    for name in STATISTICS:
        if name != "novelty_tests.csv":
            shutil.copyfile(PROJECT_ROOT / "reports" / name, directory / name)
    retention = read_csv(directory / "retention_cohorts.csv")
    floor((n for row in retention if row["observable"].lower() == "true"
           for n in (int(Decimal(row["retained_customers"])),
                     int(Decimal(row["eligible_customers"]) - Decimal(row["retained_customers"])))),
          10, "Retention count and complement support")
    rows = read_csv(PROJECT_ROOT / "reports" / "novelty_tests.csv")
    tail = {f"active_weeks_{week}" for week in range(5, 9)}
    merged = {}
    exported = []
    for row in rows:
        if row["test"] != "engagement_summary" or row["outcome_id"] not in tail:
            exported.append(row)
            continue
        scope = row["scope"]
        if scope not in merged:
            merged[scope] = {**row, "outcome_id": "active_weeks_5–8", "count": "0"}
            exported.append(merged[scope])
        merged[scope]["count"] = str(int(Decimal(merged[scope]["count"]) + Decimal(row["count"])))
    floor((int(row["count"]) for row in merged.values()), 10, "Active-week tail support")
    for row in merged.values():
        for share, denom in (("assigned_share", "assigned_users"), ("night_customer_share", "night_customers")):
            row[share] = str(Decimal(row["count"]) / Decimal(row[denom]))
    with (directory / "novelty_tests.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(exported)
    return merged


def export_bonus(directory):
    for name in BONUS_ASSETS:
        source = PROJECT_ROOT / "reports" / name
        rows = read_csv(source)
        require(rows and not FORBIDDEN_FIELDS.intersection(rows[0]), f"Identifying field or empty export in {name}")
        if name == "daytime_behaviour.csv":
            allowed_groups = {"Night adopters", "Non-adopters", "Adopters minus non-adopters", "Free delivery minus control"}
            require(all(row["group"] in allowed_groups and int(row["n"]) >= 10 for row in rows),
                    "Unreviewed or small daytime cohort")
        shutil.copyfile(source, directory / name)


def write_reports(stage, merged):
    source = PROJECT_ROOT / "reports"
    target = stage / "reports"
    report = (source / "data_quality_audit.md").read_text(encoding="utf-8")
    report = report.split("## Issue register")[0] + """## Illustrative examples

These invented identifiers and scenarios illustrate the rules. They are unrelated to source records.

| Example | Scenario | Diagnostic |
| --- | --- | --- |
| DEMO-DELIVERY and DEMO-DELIVERY-R | Delivery and associated refund | Treat linked statuses as distinct transactions. |
| DEMO-TIME | Two timestamp representations of the same event | Compare both in IST before identifying duplicates. |

The release omits record examples and granular diagnostic tables.

""" + "## Recommended cleaning sequence" + report.split("## Recommended cleaning sequence")[1]
    (target / "data_quality_audit.md").write_text(report, encoding="utf-8")

    report = (source / "unit_economics.md").read_text(encoding="utf-8")
    report = re.sub(r"(?ms)^## Hourly profitability\n.*?(?=^## Fixed store cost reconciliation)", "", report)
    report = re.sub(r"(?m)^\| S[A-Z]{3}\d{2} \|.*\n", "", report)
    (target / "unit_economics.md").write_text(
        report + "\nPublic edition omits store and individual-hour tables.\n", encoding="utf-8")

    report = (source / "novelty_analysis.md").read_text(encoding="utf-8")
    before, engagement = report.split("## Sustained engagement", 1)
    counts = " | ".join(f"{int(merged[scope]['count']):,}" for scope in ("overall", "free_delivery", "control"))
    engagement, matched = re.subn(r"(?m)(?:^\| [5-8] \|[^\n]*\n){4}", f"| 5–8 | {counts} |\n", engagement)
    require(matched == 1, "Could not coarsen engagement tail in the report")
    (target / "novelty_analysis.md").write_text(
        before + "## Sustained engagement" + engagement, encoding="utf-8")


def compare(actual, expected, label):
    require(isclose(float(actual), float(expected), rel_tol=1e-12, abs_tol=1e-8), f"Reconciliation failed for {label}")


def reconcile(connection, stage):
    answers = execute_answers(connection, load_queries())
    files = stage / "data/dashboard"
    operations, counts, calendar = (
        pq.read_table(files / name).to_pandas()
        for name in ("operations.parquet", "customer_counts.parquet", "store_costs_by_week.parquet")
    )
    first = int(operations.loc[operations.is_post_launch, "week_number"].min())
    weeks = tuple(range(first, int(operations.week_number.max()) + 1))

    def metrics(city=None, band=None, arm=None, period=weeks):
        return public_metrics(operations, counts, calendar, Filters(
            cities=(city,) if city else None, weeks=period, time_bands=(band,) if band else None,
            experiment_groups=(arm,) if arm else None,
        ))

    def verify(question, official_row, computed, fields):
        for expected, actual in fields.items():
            compare(computed[actual], official_row[expected], f"Q{question} {expected}")

    verify(1, answers[1][0], metrics(period=None), {"delivered_orders": "delivered_orders"})
    cities = sorted(operations.city.unique(), key=lambda city: (-metrics(city=city)["net_gmv"], city))
    for city, row in zip(cities, answers[2], strict=True):
        require(city == row["city"], "Q2 city ranks diverge")
        verify(2, row, metrics(city=city), {"net_gmv_inr": "net_gmv", "gmv_inr": "gmv", "refunds_inr": "refund_amount"})
    overall = metrics()
    verify(3, answers[3][0], {**overall, "share_pct": overall["night_order_share"] * 100},
           {"night_orders": "night_orders", "delivered_orders": "delivered_orders", "night_share_pct": "share_pct"})
    mappings = {
        4: {"average_order_value_inr": "aov", "gmv_inr": "gmv"},
        5: {"on_time_orders": "on_time_orders", "on_time_pct": "on_time_pct"},
        6: {"contribution_per_order_inr": "contribution_per_order", "total_contribution_margin_inr": "final_contribution",
            "variable_cm_inr": "variable_cm", "fixed_store_cost_inr": "total_fixed_store_cost",
            "idle_fixed_store_cost_inr": "idle_store_cost"},
        9: {"refund_rate_pct": "refund_rate_pct", "refunds_inr": "refund_amount", "gmv_inr": "gmv"},
    }
    for question, mapping in mappings.items():
        for row in answers[question]:
            band = metrics(band=row["time_band"])
            verify(question, row, {**band, "on_time_pct": band["on_time_rate"] * 100,
                                   "refund_rate_pct": band["refund_rate"] * 100}, mapping)
    worst = min(cities, key=lambda city: (metrics(city=city, band="Night")["contribution_per_order"], city))
    require(worst == answers[7][0]["city"], "Q7 ranked city diverges")
    verify(7, answers[7][0], metrics(city=worst, band="Night"), {"night_orders": "night_orders",
           "contribution_per_order_inr": "contribution_per_order", "total_contribution_margin_inr": "final_contribution"})
    night = metrics(band="Night")
    verify(8, answers[8][0], {**night, "repeat_pct": night["repeat_rate"] * 100},
           {"repeat_customers": "repeat_customers", "night_customers": "distinct_customers", "repeat_rate_pct": "repeat_pct"})
    official_metrics = {(question, index, metric) for question, rows in answers.items()
                        for index, row in enumerate(rows, 1) for metric in row
                        if metric not in {"city", "time_band", "experiment_group"}}
    csv_answers = read_csv(stage / "reports/business_answers.csv")
    csv_metrics = {(int(row["question_id"][1:]), int(row["result_row"]), row["metric"]) for row in csv_answers}
    require(csv_metrics == official_metrics and len(csv_answers) == len(csv_metrics), "Official CSV coverage diverges")
    for row in csv_answers:
        if row["value"]:
            expected = answers[int(row["question_id"][1:])][int(row["result_row"]) - 1][row["metric"]]
            compare(Decimal(row["value"]), expected, f"{row['question_id']} official CSV")
    assignments = {row["scope"]: int(Decimal(row["assigned_users"]))
                   for row in read_csv(files / "novelty_tests.csv") if row["outcome_id"] == "active_weeks_0"}
    rates = {}
    for row in answers[12]:
        arm = row["experiment_group"]
        result = metrics(band="Night", arm=arm)
        compare(assignments[arm], row["assigned_users"], "Q12 assignment size")
        compare(assignments[arm] - result["distinct_customers"], row["assigned_users_without_night_orders"], "Q12 zero-night users")
        compare(result["delivered_orders"], row["night_orders"], "Q12 night orders")
        rates[arm] = result["delivered_orders"] / assignments[arm]
        compare(rates[arm], row["orders_per_assigned_user"], "Q12 rate")
    compare((rates["free_delivery"] / rates["control"] - 1) * 100, answers[12][0]["lift_pct"], "Q12 lift")
    require(metrics(period=(9,))["distinct_customers"] is None, "Unsupported customer count exposed")


def install_candidate(stage):
    files = {p.relative_to(stage) for p in stage.rglob("*") if p.is_file()}
    if DESTINATION.exists():
        extras = {p.relative_to(DESTINATION) for p in DESTINATION.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts} - files - {Path(p) for p in SUBMISSION_DOCUMENTS}
        require(not extras, f"Candidate contains files outside the release manifest: {sorted(extras)}")
    for name in sorted(files):
        target = DESTINATION / name
        target.parent.mkdir(parents=True, exist_ok=True)
        (stage / name).replace(target)


def main():
    scratch = PROJECT_ROOT / "data/processed"
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=scratch) as temp:
        stage = Path(temp)
        for name in SOURCE_FILES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PROJECT_ROOT / name, target)
        with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
            files = stage / "data/dashboard"
            operations_min, customer_min = write_exports(connection, files)
            require({p.name for p in files.iterdir()} == set(ASSETS) - set(STATISTICS + BONUS_ASSETS),
                    "Unexpected parquet files")
            merged = export_statistics(files)
            export_bonus(files)
            require({p.name for p in files.iterdir()} == set(ASSETS), "Unexpected dashboard release files")
            write_reports(stage, merged)
            reconcile(connection, stage)
        notes = (PROJECT_ROOT / "reports/public_release.md").read_text(encoding="utf-8")
        notes += ("\n## Build verification\n\n"
                  f"The minimum positive operational contributor count was {operations_min}. "
                  f"The minimum positive tested customer count or difference was {customer_min}. "
                  "An independent DuckDB aggregation matched every released customer count. "
                  "The exported dashboard assets and official answer CSV reconciled to all 12 queries.\n")
        (stage / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")
        for path in stage.rglob("*"):
            if path.suffix in {".md", ".csv", ".sql", ".py", ".toml"}:
                require(not SOURCE_ID.search(path.read_text(encoding="utf-8")), f"Source identifier in {path.relative_to(stage)}")
        install_candidate(stage)
        readme = DESTINATION / "README.md"
        if not readme.exists():
            shutil.copyfile(DESTINATION / "RELEASE_NOTES.md", readme)
    print(f"Verified public release candidate at {DESTINATION}")


if __name__ == "__main__":
    main()
