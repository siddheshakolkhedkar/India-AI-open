"""Run the read-only Phase 2.2 audit and write its Markdown and CSV reports."""

import csv
from decimal import Decimal
from typing import NamedTuple

import duckdb

if __package__:
    from .pipeline import DATABASE_PATH, PROJECT_ROOT, execute_sql_script
else:
    from pipeline import DATABASE_PATH, PROJECT_ROOT, execute_sql_script


AUDIT_SQL = PROJECT_ROOT / "sql" / "02_data_audit.sql"
REPORTS = PROJECT_ROOT / "reports"
RAW = "raw"
DIAGNOSTIC = "diagnostically deduplicated"
ALL_STATUSES = "all statuses"
REFUND_CANDIDATE = "REFUNDED / candidate ID after stripping terminal -R"
SECTIONS = (
    "Profiling", "Duplicates", "Cities", "Timestamps", "Status",
    "Refunds", "Business rules", "References", "Experiment",
)


class Result(NamedTuple):
    section: str
    metric: str
    scope: str
    segment: str
    unit: str
    value: str | None
    denominator: int | None
    percentage: Decimal | None

    @property
    def display_value(self) -> str:
        if self.value is None:
            return "—"
        if self.unit == "timestamp":
            return self.value
        return format(Decimal(self.value), ",.2f" if self.unit == "INR" else ",.0f")

    @property
    def display_percentage(self) -> str:
        return f"{self.percentage:.2f}%" if self.percentage is not None else "—"


def markdown_table(headers, rows) -> str:
    def row(cells):
        escaped = [str(cell).replace("|", "\\|").replace("\n", " ") for cell in cells]
        return "| " + " | ".join(escaped) + " |"

    return "\n".join([row(headers), row(["---"] * len(headers)), *(row(cells) for cells in rows)])


def render_report(results: list[Result], examples: list[tuple[str, str, str]]) -> str:
    by_key = {(r.section, r.metric, r.scope, r.segment, r.unit): r for r in results}

    def fact(section, metric, segment=ALL_STATUSES, unit="rows", scope=RAW):
        return by_key[section, metric, scope, segment, unit]

    def count(section, metric, segment=ALL_STATUSES, unit="rows", scope=RAW):
        return fact(section, metric, segment, unit, scope).display_value

    def issue(section, metric, segment, explanation, fix, unit="rows", scope=RAW):
        result = fact(section, metric, segment, unit, scope)
        return metric, result.display_value, result.display_percentage, explanation, fix

    exact = count("Duplicates", "exact duplicate rows", "orders", "excess rows")
    within = count("Duplicates", "city and IST equivalent rows within source", "orders", "excess rows")
    across = count("Duplicates", "city and IST equivalent rows across sources", "orders", "excess rows")
    raw_orders = count("Profiling", "row count", "orders")
    diagnostic_orders = count("Status", "records", scope=DIAGNOSTIC)
    orphan = count("Refunds", "no delivered order ID match", "REFUNDED")
    raw_refunds = count("Refunds", "refund records", "REFUNDED")
    diagnostic_orphan = count("Refunds", "no delivered order ID match", "REFUNDED", scope=DIAGNOSTIC)
    diagnostic_refunds = count("Refunds", "refund records", "REFUNDED", scope=DIAGNOSTIC)
    candidate_links = count("Refunds", "linked refund with matching identity", REFUND_CANDIDATE, scope=DIAGNOSTIC)
    raw_excess_refunds = count("Refunds", "cumulative negative refunds exceed original GMV", REFUND_CANDIDATE, "order IDs")
    diagnostic_excess_refunds = count("Refunds", "cumulative negative refunds exceed original GMV",
                                     REFUND_CANDIDATE, "order IDs", DIAGNOSTIC)
    raw_refund_gmv = count("Refunds", "absolute refund GMV", "REFUNDED", "INR")
    diagnostic_refund_gmv = count("Refunds", "absolute refund GMV", "REFUNDED", "INR", DIAGNOSTIC)
    utc = count("Timestamps", "UTC rows")
    ist = count("Timestamps", "IST rows")
    city_changes = count("Cities", "order city needs standardization")
    missing_test_customers = count("References", "test records with missing customer reference")
    missing_non_test_customers = count("References", "non-test records with missing customer reference")
    discount_test = count("Business rules", "test records with discount exceeding non-refund GMV")
    discount_non_test = count("Business rules", "non-test records with discount exceeding non-refund GMV")
    prelaunch = count("Timestamps", "pre-launch night records in IST")
    prelaunch_refunds = count("Timestamps", "pre-launch night records in IST", "REFUNDED")
    disabled = count("Business rules", "night at non-night-enabled store")
    disabled_refunds = count("Business rules", "night at non-night-enabled store", "REFUNDED")
    free_positive = count("Experiment", "positive fee on or after assignment date", "free_delivery", scope=DIAGNOSTIC)
    free_eligible = count("Experiment", "on or after assignment date", "free_delivery", scope=DIAGNOSTIC)
    control_zero = count("Experiment", "zero fee on or after assignment date", "control", scope=DIAGNOSTIC)
    control_eligible = count("Experiment", "on or after assignment date", "control", scope=DIAGNOSTIC)

    parts = [
        "# Zippto Night Owl data quality audit",
        "## Executive summary",
        f"- Profiled all seven raw tables. The {raw_orders} order rows yield {diagnostic_orders} "
        f"diagnostic rows. Exact matching identifies {exact} excess rows, city and time matching "
        f"within source identifies {within}, and matching across timestamp sources identifies {across}. "
        "These are overlapping comparisons.",
        f"- Delivery ID linkage is unavailable for {orphan} of {raw_refunds} raw refund rows "
        f"and {diagnostic_orphan} of {diagnostic_refunds} diagnostic refund rows. "
        f"Stripping a terminal `-R` yields {candidate_links} diagnostic matches with consistent identity. "
        f"Absolute refund GMV is INR {raw_refund_gmv} raw and INR {diagnostic_refund_gmv} after diagnostic deduplication.",
        f"- Under the candidate suffix linkage, cumulative refunds exceed the original GMV for "
        f"{raw_excess_refunds} IDs in raw data and {diagnostic_excess_refunds} after diagnostic deduplication.",
        f"- Orders include {utc} UTC timestamps and {ist} local IST timestamps. "
        f"{city_changes} order rows use a known city variant. Of {prelaunch} pre-launch night "
        f"records and {disabled} night records at night-disabled stores, {prelaunch_refunds} and "
        f"{disabled_refunds} respectively are refund records.",
        f"- Missing customer references affect {missing_test_customers} test and {missing_non_test_customers} "
        f"non-test rows. Discounts exceed GMV on {discount_test} test and {discount_non_test} non-test rows.",
        f"- Among diagnostic post-launch night deliveries dated on or after assignment, "
        f"{free_positive} of {free_eligible} free-delivery rows have a positive fee, and "
        f"{control_zero} of {control_eligible} control rows have a zero fee.",
        "## Issue register",
        "Percentages use the applicable denominator from the SQL results. Duplicate excess, test, "
        "city, and timing counts can overlap. The rows below should not be added together.",
    ]

    issues = [
        issue("Duplicates", "city and IST equivalent rows across sources", "orders",
              "Excess records with identical transaction fields after mapping city and IST time.",
              "Confirm the source precedence and retain lineage for any future merge.", "excess rows"),
        issue("Cities", "order city needs standardization", ALL_STATUSES,
              "The raw city spelling differs from the proposed canonical spelling.",
              "Map recognized aliases and preserve the source spelling."),
        issue("Timestamps", "UTC changes night/day", ALL_STATUSES,
              "The UTC clock and its IST counterpart fall in different night/day windows.",
              "Classify night/day using converted IST time."),
        issue("Timestamps", "pre-launch night records in IST", ALL_STATUSES,
              "The record timestamp falls in the night window before launch. Check event type in the status breakdown.",
              "Keep event type, launch cutoff, and time-of-day classification separate."),
        issue("Status", "test records", ALL_STATUSES,
              "Orders flagged for testing can overlap with duplicates or other audit flags.",
              "Exclude tests from business measures using the parsed flag."),
        issue("Refunds", "no delivered order ID match", "REFUNDED",
              "No DELIVERED row shares the exact nonblank order ID.",
              "Confirm the supported suffix convention or obtain the upstream refund-to-order mapping."),
        issue("References", "missing customer reference", ALL_STATUSES,
              "The referenced customer ID is absent from the customer table.",
              "Handle test records explicitly and investigate any remaining missing customer keys."),
        issue("Business rules", "discount exceeds non-refund GMV", ALL_STATUSES,
              "Discount exceeds the recorded GMV on a non-refund row.",
              "Verify promo accounting and amounts against the transaction source."),
        issue("Business rules", "post-launch night at non-night-enabled store", ALL_STATUSES,
              "A post-launch night record points to a store with night delivery disabled in the snapshot.",
              "Separate refund timestamps from delivery eligibility checks and confirm historical eligibility."),
    ]
    parts.append(markdown_table(["Issue or review flag", "Affected rows", "Percentage", "Explanation", "Proposed fix"], issues))
    parts.extend([
        "## Detailed findings",
        "- **Time.** A trailing Z denotes UTC. A zone-free local timestamp in the observed format is "
        "interpreted as IST. Night is [00:00, 04:00) IST and launch is 2026-09-28 00:00:00 IST. "
        "Conversion-change percentages below use all raw rows in the displayed status segment.",
        "- **Duplicates.** Diagnostic equivalence retains status, identity, amounts, promo, timing "
        "fields and test flag. It compares canonical city and IST order time and allows app and "
        "legacy POS rows to match when their encodings agree with their source. Diagnostic counts "
        "keep one representative per group. Exact and repeated-key results show groups, rows in "
        "groups, and excess rows separately. Group percentages are against all groups at that grain. "
        "Differing-field checks include raw and normalized values.",
        "- **Lifecycle.** Cancelled rows, negative refunds and blank delivered minutes on cancelled "
        "or refunded records are expected by status. An empty promo code can denote no promo. "
        "A delivery and a refund with the same ID and consistent identity are a candidate lifecycle "
        "pair. The suffix test compares the candidate delivery key and checks customer, store, rider, "
        "and normalized city. Cumulative refund checks sum negative GMV only. An over-refund "
        "count with no comparable deliveries has a zero denominator.",
        "- **References.** City mismatch checks require both cities to map. Reported city mismatch "
        "percentages use all raw rows in the segment. Missing references and unavailable comparisons "
        "are separate counts. Key joins use exact IDs.",
        "- **Experiment.** Fee checks cover post-launch night DELIVERED rows with a false test flag. "
        "The assignment field has date precision, so same-day rows count as date-eligible. "
        "Exact fee distributions include zero fees and report raw and diagnostic counts. "
        "Zero fees in control would merit a policy review for promos or operational waivers. "
        "The CSV includes denominators and zero-count checks.",
    ])
    for section in SECTIONS:
        rows = [(r.metric, r.scope, r.segment, r.unit, r.display_value,
                 f"{r.denominator:,}" if r.denominator is not None else "—", r.display_percentage)
                for r in results if r.section == section]
        parts.extend([
            f"### {section}",
            markdown_table(["Check", "Scope", "Segment", "Unit", "Value", "Denominator", "Percent"], rows),
        ])

    parts.extend([
        "## Representative examples",
        markdown_table(["Issue", "Order ID", "Observed detail"], examples),
        "## Recommended cleaning sequence",
        "1. Preserve raw IDs, source timestamps, and source provenance. Parse validation fields and quarantine unsupported values.\n"
        "2. Map known city aliases and convert valid timestamps to IST before classifying night or launch.\n"
        "3. Review source precedence and same-status repeats. Preserve distinct delivery and refund lifecycle events.\n"
        "4. Validate dimension references, signup chronology, and store eligibility. Identify test and cancelled rows for exclusion from delivery measures.\n"
        "5. Resolve refund linkage and verify assignment exposure and fee exceptions before calculating business metrics.",
        "## Unresolved ambiguities",
        "- The business definitions describe linkage by order ID. Confirm the inferred terminal `-R` convention before using it in cleaning or reporting.\n"
        "- The dataset provides store eligibility and customer city snapshots. Historical changes, delivery geography, and guest checkout are undocumented.\n"
        "- Assignment dates lack time-of-day and the dataset gives no detailed exemption, promo stacking, or treatment exposure rules.\n"
        "- The source documentation gives no exhaustive promo-code vocabulary or precedence rule for cross-source records. The audit lists observed codes and retains both perspectives on duplication.",
    ])
    return "\n\n".join(parts) + "\n"


def main() -> None:
    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        execute_sql_script(connection, AUDIT_SQL)
        results = [Result(*row) for row in connection.execute("""
            SELECT *, CASE WHEN denominator > 0
                THEN round(100 * try_cast(value AS DOUBLE) / denominator, 4)::DECIMAL(16, 4)
                END AS percentage
            FROM audit_results ORDER BY section, metric, scope, segment, unit
        """).fetchall()]
        examples = connection.execute("""
            SELECT issue, reference, detail FROM audit_examples ORDER BY issue, reference, detail
        """).fetchall()

    report = render_report(results, examples)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "data_quality_audit.md").write_text(report, encoding="utf-8")
    with (REPORTS / "data_quality_summary.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(Result._fields)
        writer.writerows(results)
    print(f"Wrote {len(results):,} audit metrics and {len(examples):,} examples to {REPORTS}")


if __name__ == "__main__":
    main()
