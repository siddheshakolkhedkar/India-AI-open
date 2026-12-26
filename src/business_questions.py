"""Generate and reconcile the answers to the 12 official questions."""

import csv
import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from math import isclose

import duckdb

if __package__:
    from .pipeline import DATABASE_PATH, PROJECT_ROOT, RAW_DIR
else:
    from pipeline import DATABASE_PATH, PROJECT_ROOT, RAW_DIR


SQL_PATH = PROJECT_ROOT / "sql" / "05_business_questions.sql"
REPORTS = PROJECT_ROOT / "reports"
QUESTION_NUMBERS = list(range(1, 13))
LAUNCH = datetime(2026, 9, 28)
DIMENSIONS = ("city", "time_band", "experiment_group")
METRICS = (
    ("Cleaned deliveries", "delivered_orders", "All cleaned deliveries across the 16-week dataset."),
    ("City net GMV", "net_gmv_inr", "Original GMV less linked refunds, grouped by the original delivery city."),
    ("Night order share", "night_share_pct", "Night deliveries divided by all post-launch deliveries."),
    ("Average order value", "average_order_value_inr", "Original GMV divided by delivered orders in each time band."),
    ("On-time delivery", "on_time_pct", "Deliveries with actual minutes at or below promised minutes divided by deliveries in each time band."),
    ("Contribution per order", "contribution_per_order_inr", "Aggregate official contribution divided by deliveries in each time band. Fixed night costs include the full enabled store-night calendar."),
    ("Lowest city night contribution", "contribution_per_order_inr", "Official night contribution divided by night deliveries in each city. The lowest unrounded value wins, with city name breaking ties."),
    ("Night repeat rate", "repeat_rate_pct", "Customers with at least two night deliveries divided by customers with at least one."),
    ("Refund rate", "refund_rate_pct", "Linked refund amount divided by original GMV in each original delivery time band."),
    ("Excess duplicates", "excess_duplicate_rows", "Raw rows above one per validated order ID and status, before test or status exclusions."),
    ("Raw UTC rows", "utc_transaction_rows", "Original rows carrying a valid UTC Z timestamp. All original raw rows are eligible."),
    ("Experiment orders and lift", "orders_per_assigned_user", "Night deliveries divided by all users assigned to each group, including zero-order users. Lift is the relative difference from the unrounded control rate."),
)


def load_questions() -> dict[int, str]:
    matches = re.findall(r"(?m)^(\d+)\. (.+)$", (RAW_DIR / "questions.md").read_text(encoding="utf-8"))
    if [int(number) for number, _ in matches] != QUESTION_NUMBERS:
        raise ValueError("Expected 12 numbered official questions")
    return {int(number): wording for number, wording in matches}


def load_queries() -> dict[int, str]:
    source = SQL_PATH.read_text(encoding="utf-8")
    markers = list(re.finditer(r"(?m)^-- Q(\d+) ", source))
    if [int(marker[1]) for marker in markers] != QUESTION_NUMBERS or source[:markers[0].start()].strip():
        raise ValueError("Expected SQL blocks numbered Q1 through Q12")
    ends = [marker.start() for marker in markers[1:]] + [len(source)]
    return {int(marker[1]): source[marker.start():end].rstrip() for marker, end in zip(markers, ends)}


def execute_answers(connection: duckdb.DuckDBPyConnection, queries: dict[int, str]) -> dict:
    answers = {}
    for number, query in queries.items():
        statements = connection.extract_statements(query)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise ValueError(f"Q{number} must contain exactly one read-only query")
        result = connection.execute(query)
        columns = [column[0] for column in result.description]
        answers[number] = [dict(zip(columns, row)) for row in result.fetchall()]
    return answers


def prior_reconciliation() -> tuple[dict, dict, int]:
    report = (REPORTS / "cleaning_reconciliation.md").read_text(encoding="utf-8")
    steps = {}
    for line in report.splitlines():
        if line.startswith("|"):
            label, *cells = [cell.strip() for cell in line.strip("|").split("|")]
            if label in {"Deduplicate by order ID and status", "Dimension joins and feature derivation"}:
                steps[label] = [int(cell.replace(",", "")) for cell in cells]
    converted = re.search(r"converted ([\d,]+) UTC timestamps", report)
    if len(steps) != 2 or converted is None:
        raise ValueError("Required counts are missing from the cleaning reconciliation")

    with (REPORTS / "data_quality_summary.csv").open(encoding="utf-8", newline="") as stream:
        audit = {
            (r["metric"], r["scope"], r["segment"], r["unit"]): r["value"]
            for r in csv.DictReader(stream)
        }
    return steps, audit, int(converted[1].replace(",", ""))


def validate_answers(connection: duckdb.DuckDBPyConnection, answers: dict) -> list[str]:
    checks = []

    def check(label, passed):
        if not passed:
            raise ValueError(f"Business answer validation failed: {label}")
        checks.append(label)

    def single(number):
        row, = answers[number]
        return row

    def by_band(number):
        rows = {row["time_band"]: row for row in answers[number]}
        check(f"Q{number} has exactly one result per time band", len(answers[number]) == 2 and set(rows) == {"Night", "Day"})
        return rows

    def matches_ratio(observed, numerator, denominator):
        if denominator == 0:
            return observed is None
        return observed is not None and isclose(observed, numerator / denominator, rel_tol=1e-12, abs_tol=1e-12)

    steps, audit, converted = prior_reconciliation()
    q1, q3, q8, q10, q11 = (single(number) for number in (1, 3, 8, 10, 11))
    check("Q1 matches the cleaning reconciliation and audit's diagnostic non-test deliveries",
          q1["delivered_orders"] == steps["Dimension joins and feature derivation"][1]
          == Decimal(audit["non-test records", "diagnostically deduplicated", "DELIVERED", "rows"]))
    before, after, excess, _ = steps["Deduplicate by order ID and status"]
    check("Q10 matches cleaning's before, after and excess counts and the audit's cross-source excess",
          (q10["raw_transaction_rows"], q10["deduplicated_transaction_rows"], q10["excess_duplicate_rows"])
          == (before, after, excess)
          and excess == Decimal(audit["city and IST equivalent rows across sources", "raw", "orders", "excess rows"]))
    check("Q11 matches the cleaning conversion count and the raw UTC audit count",
          q11["utc_transaction_rows"] == converted == Decimal(audit["UTC rows", "raw", "all statuses", "rows"]))

    identities, utc_rows, raw_rows = set(), 0, 0
    with (RAW_DIR / "orders.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            raw_rows += 1
            identities.add((row["order_id"], row["status"]))
            utc_rows += row["created_at"].endswith("Z")
    check("Q10 and Q11 independently match the original CSV identity and Z-suffix counts",
          raw_rows == q10["raw_transaction_rows"] == q11["raw_transaction_rows"]
          and raw_rows - len(identities) == q10["excess_duplicate_rows"]
          and utc_rows == q11["utc_transaction_rows"])

    refunds = dict(connection.execute("""
        SELECT original_order_id, sum(refund_amount) FROM clean.refunds GROUP BY original_order_id
    """).fetchall())
    counts, on_time, night_by_customer = Counter(), Counter(), Counter()
    city_net, gmv, refund_amount = defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
    total_orders = 0
    orders = connection.execute("""
        SELECT order_id, customer_id, city, created_at_ist, gmv, delivered_minutes, promised_minutes
        FROM clean.orders
    """)
    while batch := orders.fetchmany(8192):
        for order_id, customer, city, timestamp, original_gmv, delivered, promised in batch:
            total_orders += 1
            if timestamp < LAUNCH:
                continue
            band = "Night" if timestamp.hour < 4 else "Day"
            refund = refunds.get(order_id, 0)
            counts[band] += 1
            on_time[band] += delivered <= promised
            gmv[band] += original_gmv
            refund_amount[band] += refund
            city_net[city] += original_gmv - refund
            if band == "Night":
                night_by_customer[customer] += 1

    check("Q1 independently matches a scan of clean deliveries", total_orders == q1["delivered_orders"])
    ranked = sorted(city_net.items(), key=lambda pair: (-pair[1], pair[0]))
    check("Q2 city ranks and net GMV match delivery-linked refunds and reconcile to the post-launch total",
          [(row["city"], row["net_gmv_inr"]) for row in answers[2]] == ranked
          and [row["city_rank"] for row in answers[2]] == [1 + sum(v > value for v in city_net.values()) for _, value in ranked]
          and sum(row["net_gmv_inr"] for row in answers[2]) == sum(gmv.values()) - sum(refund_amount.values()))
    check("Q3 night and day volumes reconcile to all post-launch deliveries and the reported share",
          q3["night_orders"] == counts["Night"] and q3["delivered_orders"] == sum(counts.values())
          and matches_ratio(q3["night_share_pct"], 100 * counts["Night"], sum(counts.values())))

    aov, sla, cm, refund_rates = (by_band(number) for number in (4, 5, 6, 9))
    check("Q4 uses original GMV divided by delivered orders in each band",
          all(r["gmv_inr"] == gmv[b] and r["delivered_orders"] == counts[b]
              and matches_ratio(r["average_order_value_inr"], gmv[b], counts[b]) for b, r in aov.items()))
    check("Q5 recomputes on-time deliveries from the minutes and band totals",
          all(r["on_time_orders"] == on_time[b] and r["delivered_orders"] == counts[b]
              and matches_ratio(r["on_time_pct"], 100 * on_time[b], counts[b]) for b, r in sla.items()))
    check("Q9 uses the ratio of monetary sums on the original delivery's time band",
          all(r["refunds_inr"] == refund_amount[b] and r["gmv_inr"] == gmv[b]
              and matches_ratio(r["refund_rate_pct"], 100 * refund_amount[b], gmv[b])
              for b, r in refund_rates.items()))

    night_financials = connection.execute("""
        SELECT sum(total_variable_cm), sum(fixed_store_cost),
            coalesce(sum(fixed_store_cost) FILTER (WHERE zero_order_flag), 0)
        FROM analytics.store_night_economics
    """).fetchone()
    day_variable_cm, = connection.execute("""
        SELECT sum(variable_cm) FROM analytics.order_economics WHERE is_post_launch AND NOT is_night
    """).fetchone()
    financials = {"Night": night_financials, "Day": (day_variable_cm, 0, 0)}
    check("Q6 reconciles to the full Phase 4 store-night calendar and day order contribution",
          all((r["variable_cm_inr"], r["fixed_store_cost_inr"], r["idle_fixed_store_cost_inr"]) == financials[b]
              and r["total_contribution_margin_inr"] == financials[b][0] - financials[b][1]
              and r["delivered_orders"] == counts[b]
              and matches_ratio(r["contribution_per_order_inr"], r["total_contribution_margin_inr"], counts[b])
              for b, r in cm.items()))
    cities = connection.execute("""
        SELECT city, sum(night_orders), sum(total_contribution_margin)
        FROM analytics.store_night_economics GROUP BY city HAVING sum(night_orders) > 0
    """).fetchall()
    city, night_orders, contribution = min(cities, key=lambda r: (r[2] / r[1], r[0]))
    q7 = single(7)
    check("Q7 independently ranks Phase 4 store-night totals by unrounded contribution per delivery",
          (q7["city"], q7["night_orders"], q7["total_contribution_margin_inr"]) == (city, night_orders, contribution)
          and matches_ratio(q7["contribution_per_order_inr"], contribution, night_orders))

    repeat = sum(number >= 2 for number in night_by_customer.values())
    check("Q8 repeat customers are bounded by and reconcile to distinct night customers",
          0 <= q8["repeat_customers"] == repeat <= q8["night_customers"] == len(night_by_customer)
          and matches_ratio(q8["repeat_rate_pct"], 100 * repeat, len(night_by_customer)))

    assignments = connection.execute("SELECT customer_id, experiment_group FROM clean.experiment_assignment").fetchall()
    raw_assignments = connection.execute("SELECT customer_id, experiment_group FROM raw.experiment_assignment").fetchall()
    assigned = Counter(group for _, group in assignments)
    zero_orders = Counter(group for customer, group in assignments if customer not in night_by_customer)
    assigned_orders = Counter()
    for customer, group in assignments:
        assigned_orders[group] += night_by_customer[customer]
    check("Q12 uses a complete population with every raw assigned customer represented exactly once",
          len({customer for customer, _ in assignments}) == len(assignments)
          and Counter(assignments) == Counter(raw_assignments) and set(assigned) == {"free_delivery", "control"})
    experiment = {row["experiment_group"]: row for row in answers[12]}
    check("Q12 denominators include zero-order users and group orders reconcile to all post-launch night orders",
          len(answers[12]) == 2 and set(experiment) == set(assigned)
          and sum(assigned_orders.values()) == counts["Night"]
          and all((row["assigned_users"], row["assigned_users_without_night_orders"], row["night_orders"])
                  == (assigned[group], zero_orders[group], assigned_orders[group])
                  and matches_ratio(row["orders_per_assigned_user"], assigned_orders[group], assigned[group])
                  for group, row in experiment.items()))
    treatment, control = "free_delivery", "control"
    # Cross-multiply the counts to verify relative lift without precomputing rounded or floating rates.
    lift_numerator = 100 * (assigned_orders[treatment] * assigned[control] - assigned_orders[control] * assigned[treatment])
    lift_denominator = assigned[treatment] * assigned_orders[control]
    check("Q12 relative lift independently reconciles from exact cohort counts",
          experiment[control]["lift_pct"] is None
          and matches_ratio(experiment[treatment]["lift_pct"], lift_numerator, lift_denominator))
    return checks


def display(field, value):
    if value is None:
        return "—"
    if field.endswith("_inr"):
        return f"INR {value:,.2f}"
    if field.endswith("_pct"):
        return f"{value:.4f}%"
    if field == "orders_per_assigned_user":
        return f"{value:.9f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def markdown_table(headers, rows):
    def line(cells):
        return "| " + " | ".join(str(cell).replace("|", "\\|") for cell in cells) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def render_report(questions, queries, answers, checks) -> str:
    summaries = []
    details = []
    abbreviations = {"gmv": "GMV", "inr": "INR", "utc": "UTC", "pct": "%"}
    for number, (label, metric, definition) in enumerate(METRICS, 1):
        result = answers[number]
        columns = tuple(result[0])
        short_answer = []
        for row in result:
            segment = next((row[dimension] for dimension in DIMENSIONS if dimension in row), None)
            value = display(metric, row[metric])
            short_answer.append(f"{segment} {value}" if segment else value)
        if number == 8:
            row, = result
            short_answer[0] += f" ({row['repeat_customers']:,} / {row['night_customers']:,})"
        if number == 12:
            treatment = next(row for row in result if row["experiment_group"] == "free_delivery")
            short_answer.append(f"lift {display('lift_pct', treatment['lift_pct'])}")
        summaries.append((f"Q{number}", label, ", ".join(short_answer)))
        headers = [" ".join(abbreviations.get(word, word.title()) for word in field.split("_"))
                   for field in columns]
        details.extend([
            f"### Q{number}. {questions[number]}",
            definition,
            markdown_table(headers, ([display(field, row[field]) for field in columns] for row in result)),
            f"```sql\n{queries[number]}\n```",
        ])

    return "\n\n".join([
        "# Zippto Night Owl official business answers",
        "Launch is 28 September 2026 at 00:00 IST. Night runs from 00:00 up to 04:00 IST. "
        "Q10 and Q11 use original transaction rows. All delivery metrics use cleaned, non-test deliveries.",
        "Refunds are linked to the original delivery using the validated terminal `-R` convention. "
        "The official contribution formula uses merchandise margin on original GMV less discounts, "
        "plus delivery fees, less rider, packaging and fixed store costs. Refunds are tracked separately. "
        "The experiment lift is descriptive. A dash represents an undefined or inapplicable value.",
        "## Summary",
        markdown_table(["Question", "Metric", "Answer"], summaries),
        "## Answers and executed SQL",
        *details,
        "## Validation",
        markdown_table(["Check", "Result"], [(label, "PASS") for label in checks]),
        "The companion CSV preserves unrounded numeric values, with one row per metric and result row.",
    ]) + "\n"


def write_csv(answers):
    with (REPORTS / "business_answers.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["question_id", "result_row", *DIMENSIONS, "metric", "value", "unit"])
        for number, rows in answers.items():
            for index, row in enumerate(rows, 1):
                for field, value in row.items():
                    if field in DIMENSIONS:
                        continue
                    unit = {"inr": "INR", "pct": "percent"}.get(field.rsplit("_", 1)[-1], "count")
                    unit = {"orders_per_assigned_user": "orders_per_user", "city_rank": "rank"}.get(field, unit)
                    writer.writerow([f"Q{number}", index, *(row.get(d) for d in DIMENSIONS), field, value, unit])


def main() -> None:
    questions, queries = load_questions(), load_queries()
    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        answers = execute_answers(connection, queries)
        checks = validate_answers(connection, answers)
    report = render_report(questions, queries, answers, checks)
    (REPORTS / "answer_table.md").write_text(report, encoding="utf-8")
    write_csv(answers)
    print(f"Generated {len(answers)} answers with {len(checks)} passing validation checks.")


if __name__ == "__main__":
    main()
