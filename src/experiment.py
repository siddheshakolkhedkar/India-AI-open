"""Validate experiment preparation and report randomization diagnostics."""

import csv
from datetime import date
from pathlib import Path

import duckdb


LAUNCH = date(2026, 9, 28)
POST_WEEKS = 8
CONTROL = "control"
TREATMENT = "free_delivery"
GROUPS = (TREATMENT, CONTROL)
ALPHA = 0.05
SMD_THRESHOLD = 0.10

NUMERIC_FEATURES = (
    ("Tenure at launch (days)", "customer_tenure_days_at_launch"),
    ("Pre-launch orders per assigned user", "pre_order_count"),
    ("Pre-launch GMV per assigned user (INR)", "pre_gmv"),
    ("Pre-launch net GMV per assigned user (INR)", "pre_net_gmv"),
    ("Pre-launch active weeks", "pre_active_weeks"),
)


def validate_experiment(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, int]]:
    checks = connection.execute("""
        WITH bounds AS (
            SELECT ?::DATE AS launch, ?::INTEGER AS weeks
        ), weekly AS (
            SELECT customer_id, count(*) AS rows, count(DISTINCT post_launch_week) AS distinct_weeks,
                sum(night_order_count) AS night_order_count, sum(night_gmv) AS night_gmv,
                sum(night_delivery_fees) AS night_delivery_fees, sum(night_variable_cm) AS night_variable_cm,
                sum(night_allocated_final_cm) AS night_allocated_final_cm,
                sum(day_order_count) AS day_order_count, sum(day_gmv) AS day_gmv,
                sum(day_variable_cm) AS day_variable_cm
            FROM analytics.experiment_user_weeks GROUP BY customer_id
        ), order_counts AS (
            SELECT customer_id, count(*) FILTER (WHERE created_at_ist >= launch) AS post_orders,
                count(*) FILTER (WHERE created_at_ist >= launch AND hour(created_at_ist) < 4) AS night_orders
            FROM clean.orders CROSS JOIN bounds GROUP BY customer_id
        ), late_refunds AS (
            SELECT original_order_id, sum(refund_amount) AS amount
            FROM clean.refunds CROSS JOIN bounds WHERE created_at_ist >= launch GROUP BY original_order_id
        ), baseline AS (
            SELECT o.customer_id, count(*) AS orders, sum(gmv) AS gmv,
                sum(net_gmv + coalesce(r.amount, 0)) AS net_gmv,
                count(DISTINCT date_trunc('week', created_at_ist)) AS active_weeks,
                (launch - max(created_at_ist::DATE)) AS days_since_last_order
            FROM clean.orders o LEFT JOIN late_refunds r ON o.order_id = r.original_order_id
            CROSS JOIN bounds WHERE created_at_ist < launch GROUP BY o.customer_id, launch
        ), assignment_diff AS (
            (SELECT customer_id, experiment_group, try_cast(assigned_at AS DATE) FROM raw.experiment_assignment
             EXCEPT ALL SELECT * FROM clean.experiment_assignment)
            UNION ALL
            (SELECT * FROM clean.experiment_assignment
             EXCEPT ALL SELECT customer_id, experiment_group, try_cast(assigned_at AS DATE) FROM raw.experiment_assignment)
        ), user_totals AS (
            SELECT sum(night_order_count) AS night_orders, sum(night_gmv) AS night_gmv,
                sum(night_net_gmv) AS night_net_gmv, sum(night_discount) AS night_discount,
                sum(night_delivery_fees) AS night_fees, sum(night_net_revenue) AS night_revenue,
                sum(night_rider_cost) AS night_rider, sum(night_packaging_cost) AS night_packaging,
                sum(night_variable_cm) AS night_variable, sum(night_allocated_store_cost) AS night_allocated,
                sum(night_allocated_final_cm) AS night_final, sum(post_day_order_count) AS day_orders,
                sum(post_day_gmv) AS day_gmv, sum(post_day_net_gmv) AS day_net_gmv,
                sum(post_day_variable_cm) AS day_variable
            FROM analytics.experiment_users
        )
        SELECT 'Raw and cleaned assignments match' AS check_name, count(*) AS violations FROM assignment_diff
        UNION ALL
        SELECT 'Unique nonblank assignment keys', count(*) - count(DISTINCT nullif(trim(customer_id), ''))
        FROM clean.experiment_assignment
        UNION ALL
        SELECT 'No customer assigned to both groups', count(*) FROM (
            SELECT customer_id FROM clean.experiment_assignment GROUP BY customer_id
            HAVING count(DISTINCT experiment_group) > 1
        )
        UNION ALL
        SELECT 'Both groups present and all assignments use a valid group', 2 -
            count(DISTINCT experiment_group) FILTER (WHERE experiment_group IN ('control', 'free_delivery'))
            + count(*) FILTER (WHERE experiment_group IS NULL OR experiment_group NOT IN ('control', 'free_delivery'))
        FROM clean.experiment_assignment
        UNION ALL
        SELECT 'All assignment dates equal launch date', count(*)
        FROM clean.experiment_assignment CROSS JOIN bounds WHERE assigned_at IS DISTINCT FROM launch
        UNION ALL
        SELECT 'Complete customer coverage and signup no later than assignment', count(*)
        FROM clean.experiment_assignment a FULL JOIN clean.customers d USING (customer_id)
        WHERE a.customer_id IS NULL OR d.customer_id IS NULL OR d.city IS NULL
            OR d.signup_date IS NULL OR d.signup_date > a.assigned_at
        UNION ALL
        SELECT 'User rows are unique', count(*) - count(DISTINCT customer_id) FROM analytics.experiment_users
        UNION ALL
        SELECT 'Users match assignments and customer attributes, with valid treatment indicators', count(*)
        FROM analytics.experiment_users u FULL JOIN clean.experiment_assignment a USING (customer_id)
        LEFT JOIN clean.customers d ON d.customer_id = a.customer_id CROSS JOIN bounds
        WHERE u.customer_id IS NULL OR a.customer_id IS NULL
            OR u.assigned_at IS DISTINCT FROM a.assigned_at OR u.experiment_group IS DISTINCT FROM a.experiment_group
            OR u.city IS DISTINCT FROM d.city OR u.signup_date IS DISTINCT FROM d.signup_date
            OR u.customer_tenure_days_at_launch IS DISTINCT FROM (launch - d.signup_date)
            OR u.treatment_indicator IS NULL OR u.treatment_indicator IS DISTINCT FROM (a.experiment_group = 'free_delivery')::INTEGER
        UNION ALL
        SELECT 'Every user has exactly eight distinct weeks with no extra users', count(*)
        FROM analytics.experiment_users u FULL JOIN weekly w USING (customer_id) CROSS JOIN bounds
        WHERE u.customer_id IS NULL OR w.rows IS DISTINCT FROM weeks OR w.distinct_weeks IS DISTINCT FROM weeks
        UNION ALL
        SELECT 'Weekly dates, assignment groups and conversion flags align', count(*)
        FROM analytics.experiment_user_weeks w JOIN analytics.experiment_users u USING (customer_id) CROSS JOIN bounds
        WHERE w.post_launch_week IS NULL OR w.post_launch_week NOT BETWEEN 1 AND weeks
            OR w.week_start IS DISTINCT FROM launch + (7 * (w.post_launch_week - 1))::INTEGER
            OR w.experiment_group IS DISTINCT FROM u.experiment_group
            OR w.night_conversion_flag IS DISTINCT FROM (w.night_order_count > 0)
        UNION ALL
        SELECT 'Full baseline reconciles using only pre-launch orders and refunds, with undefined metrics NULL', count(*)
        FROM analytics.experiment_users u LEFT JOIN baseline b USING (customer_id)
        WHERE u.pre_order_count IS DISTINCT FROM coalesce(b.orders, 0)
            OR u.pre_active_flag IS DISTINCT FROM (b.customer_id IS NOT NULL)
            OR u.pre_gmv IS DISTINCT FROM coalesce(b.gmv, 0) OR u.pre_net_gmv IS DISTINCT FROM coalesce(b.net_gmv, 0)
            OR u.pre_active_weeks IS DISTINCT FROM coalesce(b.active_weeks, 0)
            OR u.pre_days_since_last_order IS DISTINCT FROM b.days_since_last_order
            OR u.pre_aov IS DISTINCT FROM (b.gmv / nullif(b.orders, 0))
        UNION ALL
        SELECT 'Customer-level post-launch counts reconcile to clean orders and preserve zero-order users', count(*)
        FROM analytics.experiment_users u FULL JOIN order_counts o USING (customer_id)
        WHERE u.customer_id IS NULL OR u.night_order_count IS DISTINCT FROM coalesce(o.night_orders, 0)
            OR u.post_total_order_count IS DISTINCT FROM coalesce(o.post_orders, 0)
            OR u.post_day_order_count IS DISTINCT FROM coalesce(o.post_orders - o.night_orders, 0)
            OR u.night_conversion_flag IS DISTINCT FROM (u.night_order_count > 0)
            OR u.night_repeat_flag IS DISTINCT FROM (u.night_order_count >= 2)
        UNION ALL
        SELECT 'Weekly counts and financial metrics reconcile at customer level', count(*)
        FROM analytics.experiment_users u JOIN weekly w USING (customer_id)
        WHERE (w.night_order_count, w.night_gmv, w.night_delivery_fees, w.night_variable_cm, w.night_allocated_final_cm,
                w.day_order_count, w.day_gmv, w.day_variable_cm) IS DISTINCT FROM
              (u.night_order_count, u.night_gmv, u.night_delivery_fees, u.night_variable_cm, u.night_allocated_final_cm,
                u.post_day_order_count, u.post_day_gmv, u.post_day_variable_cm)
        UNION ALL
        SELECT 'All Phase 4 order IDs remain unique with one row per clean delivery',
            count(*) - count(DISTINCT order_id) + abs(count(*) - (SELECT count(*) FROM clean.orders))
        FROM analytics.order_economics
        UNION ALL
        SELECT 'Night financials reconcile to Phase 4, with idle fixed cost kept outside the arms', count(*)
        FROM user_totals u CROSS JOIN analytics.post_launch_time_band n
        WHERE n.time_band = 'Night' AND (
            (u.night_orders, u.night_gmv, u.night_net_gmv, u.night_discount, u.night_fees, u.night_revenue,
                u.night_rider, u.night_packaging, u.night_variable, u.night_allocated, u.night_final) IS DISTINCT FROM
            (n.delivered_orders, n.total_gmv, n.total_net_gmv, n.total_discount, n.total_delivery_fee, n.total_net_revenue,
                n.total_rider_cost, n.total_packaging_cost, n.total_variable_cm, n.total_allocated_store_cost,
                n.total_contribution_margin + n.total_unallocated_store_cost))
        UNION ALL
        SELECT 'Day financials reconcile to Phase 4', count(*)
        FROM user_totals u CROSS JOIN analytics.post_launch_time_band d
        WHERE d.time_band = 'Day' AND
            (u.day_orders, u.day_gmv, u.day_net_gmv, u.day_variable) IS DISTINCT FROM
            (d.delivered_orders, d.total_gmv, d.total_net_gmv, d.total_variable_cm)
        UNION ALL
        SELECT 'Post-launch totals reconcile across night and day for every user', count(*)
        FROM analytics.experiment_users
        WHERE post_total_order_count IS DISTINCT FROM night_order_count + post_day_order_count
            OR post_total_gmv IS DISTINCT FROM night_gmv + post_day_gmv
            OR post_total_variable_cm IS DISTINCT FROM night_variable_cm + post_day_variable_cm
        ORDER BY check_name
    """, [LAUNCH, POST_WEEKS]).fetchall()
    failures = [f"{name} ({count:,})" for name, count in checks if count]
    if failures:
        raise ValueError("Experiment validation failed: " + ", ".join(failures))
    return checks


def prepare_experiment(connection: duckdb.DuckDBPyConnection, sql_path: Path) -> list[tuple[str, int]]:
    connection.execute(sql_path.read_text(encoding="utf-8"))
    return validate_experiment(connection)

def balance_diagnostics(baseline):
    from math import sqrt

    import pandas as pd
    from scipy import stats
    from statsmodels.stats.proportion import proportions_ztest

    arms = [baseline.loc[baseline["experiment_group"] == group] for group in GROUPS]
    n1, n0 = (len(arm) for arm in arms)
    srm = stats.chisquare([n1, n0], f_exp=[(n1 + n0) / 2] * 2)
    records = [
        dict(section="allocation", metric="50:50 allocation", treatment_n=n1, control_n=n0,
             treatment_count=n1, control_count=n0, treatment_mean=n1 / (n1 + n0),
             control_mean=n0 / (n1 + n0), treatment_expected=(n1 + n0) / 2, control_expected=(n1 + n0) / 2,
             statistic=srm.statistic, df=1, p_value=srm.pvalue, test="Pearson goodness of fit")
    ]

    for label, field in NUMERIC_FEATURES:
        t, c = (arm[field].astype(float).dropna() for arm in arms)
        if min(len(t), len(c)) < 2:
            raise ValueError(f"Insufficient observations for baseline metric {field}")
        v1, v0 = t.var(ddof=1), c.var(ddof=1)
        pooled_sd = sqrt(((len(t) - 1) * v1 + (len(c) - 1) * v0) / (len(t) + len(c) - 2))
        difference = t.mean() - c.mean()
        test = stats.ttest_ind(t, c, equal_var=False) if pooled_sd else None
        records.append(dict(
            section="numeric", metric=label, treatment_n=len(t), control_n=len(c),
            treatment_mean=t.mean(), control_mean=c.mean(), treatment_sd=sqrt(v1), control_sd=sqrt(v0),
            difference=difference, absolute_difference=abs(difference),
            smd=difference / pooled_sd if pooled_sd else (0 if difference == 0 else None),
            statistic=test.statistic if test else None, df=test.df if test else None,
            p_value=test.pvalue if test else None, test="Welch t-test",
        ))

    def binary(label, section, count1, count0):
        p1, p0 = count1 / n1, count0 / n0
        delta = p1 - p0
        pooled_sd = sqrt((p1 * (1 - p1) + p0 * (1 - p0)) / 2)
        return dict(section=section, metric=label, treatment_n=n1, control_n=n0, treatment_count=count1,
                    control_count=count0, treatment_mean=p1, control_mean=p0, difference=delta,
                    absolute_difference=abs(delta), smd=delta / pooled_sd if pooled_sd else (0 if delta == 0 else None))

    active = binary("Pre-launch active customer", "binary", *(int(arm["pre_active_flag"].sum()) for arm in arms))
    if 0 < active["treatment_count"] + active["control_count"] < n1 + n0:
        z, p_value = proportions_ztest([active["treatment_count"], active["control_count"]], [n1, n0])
        active.update(statistic=z, p_value=p_value)
    active["test"] = "Two-proportion z-test"
    records.append(active)

    city_counts = pd.crosstab(baseline["experiment_group"], baseline["city"]).loc[list(GROUPS)]
    city_test = stats.chi2_contingency(city_counts, correction=False)
    cramers_v = sqrt(city_test.statistic / ((n1 + n0) * (min(city_counts.shape) - 1)))
    records.append(dict(section="city_distribution", metric="Overall city distribution",
                        treatment_n=n1, control_n=n0, statistic=city_test.statistic, df=city_test.dof,
                        p_value=city_test.pvalue, cramers_v=cramers_v, test="Pearson independence"))
    for city in sorted(city_counts.columns):
        records.append(binary(city, "city", int(city_counts.loc[TREATMENT, city]), int(city_counts.loc[CONTROL, city])))
    return pd.DataFrame.from_records(records)


def experiment_population(connection):
    return connection.execute("""
        SELECT experiment_group, count(*) AS assigned_users,
            count(*) FILTER (WHERE night_order_count = 0) AS no_night_orders,
            sum(night_order_count) AS night_orders,
            count(*) FILTER (WHERE post_total_order_count = 0) AS no_post_orders,
            count(*) FILTER (WHERE pre_order_count = 0 AND post_total_order_count = 0) AS no_orders,
            min(assigned_at) AS first_assignment, max(assigned_at) AS last_assignment,
            min(signup_date) AS first_signup, max(signup_date) AS last_signup
        FROM analytics.experiment_users GROUP BY experiment_group ORDER BY experiment_group DESC
    """).fetchall()


def fee_compliance(connection):
    return connection.execute("""
        WITH fees AS (
            SELECT u.experiment_group, o.customer_id, o.delivery_fee,
                coalesce(CASE u.experiment_group WHEN 'free_delivery' THEN o.delivery_fee = 0
                    WHEN 'control' THEN o.delivery_fee > 0 END, false) AS expected_fee
            FROM clean.orders o JOIN analytics.experiment_users u USING (customer_id)
            WHERE o.is_post_launch AND o.is_night
        )
        SELECT experiment_group, delivery_fee, grouping(delivery_fee) = 1 AS group_total,
            count(*) AS deliveries, count(DISTINCT customer_id) AS customers,
            count(*) FILTER (WHERE expected_fee) AS compliant_deliveries,
            count(*) FILTER (WHERE NOT expected_fee) AS unexpected_deliveries,
            count(DISTINCT customer_id) FILTER (WHERE NOT expected_fee) AS affected_customers
        FROM fees GROUP BY GROUPING SETS ((experiment_group), (experiment_group, delivery_fee))
        ORDER BY experiment_group DESC, grouping(delivery_fee) DESC, delivery_fee NULLS LAST
    """).fetchall()


def render_report(balance, population, fees, checks, dimensions, late_refunds) -> str:
    from pandas import isna

    def fmt(value, places=3):
        return "—" if isna(value) else f"{value:,.{places}f}"

    def pct(value):
        return "—" if isna(value) else f"{100 * value:.3f}%"

    def significance(value):
        return "—" if isna(value) else f"{value:.6g}"

    def table(headers, rows):
        def line(values):
            return "| " + " | ".join(map(str, values)) + " |"
        return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])

    srm = balance.loc[balance.section == "allocation"].iloc[0]
    city_test = balance.loc[balance.section == "city_distribution"].iloc[0]
    numeric = balance.loc[balance.section == "numeric"]
    active = balance.loc[balance.section == "binary"].iloc[0]
    cities = balance.loc[balance.section == "city"]
    effect_sizes = balance.loc[balance.section.isin(["numeric", "binary", "city"]), "smd"]
    max_smd = effect_sizes.abs().max()
    srm_assessment = ("Evidence of sample ratio mismatch at α = 0.05." if srm.p_value < ALPHA else
                      "No evidence of sample ratio mismatch at α = 0.05.")
    if srm.p_value >= ALPHA and effect_sizes.notna().all() and max_smd < SMD_THRESHOLD:
        assessment = "The observed allocation and baseline diagnostics support proceeding with intention-to-treat analysis of all assigned customers."
    else:
        assessment = "Review the flagged allocation or balance diagnostics before interpreting an intention-to-treat analysis."
    user_rows, user_columns, week_rows, week_columns = dimensions
    return "\n\n".join([
        "# Zippto Night Owl randomization checks",
        "## Design and population",
        "Customers are the randomization unit. Free delivery is the assigned treatment for post-launch night orders. "
        "The intended split is 50:50. The analysis starts from all assignments and left joins customer attributes, "
        "prior orders and subsequent order aggregates. Zero-order users and weeks remain eligible.",
        f"`analytics.experiment_users` contains **{user_rows:,} rows × {user_columns} columns**. "
        f"`analytics.experiment_user_weeks` contains **{week_rows:,} rows × {week_columns} columns**, with eight weeks per assigned user.",
        "## Assignment integrity",
        table(["Group", "Assigned users", "Assignment dates", "Signup date range", "No night orders",
               "No post-launch orders", "No orders in either period"], [
            (g, f"{n:,}", str(first) if first == last else f"{first} to {last}", f"{signup0} to {signup1}",
             f"{zero_night:,}", f"{zero_post:,}", f"{zero_all:,}")
            for g, n, zero_night, _, zero_post, zero_all, first, last, signup0, signup1 in population
        ]),
        "The checks reconcile raw and cleaned assignments, verify one group and one launch-date assignment per customer, "
        "confirm full customer coverage, and check that signup precedes or coincides with assignment.",
        "## Sample ratio mismatch",
        table(["Group", "Observed", "Expected", "Allocation"], [
            (TREATMENT, fmt(srm.treatment_count, 0), fmt(srm.treatment_expected, 0), pct(srm.treatment_mean)),
            (CONTROL, fmt(srm.control_count, 0), fmt(srm.control_expected, 0), pct(srm.control_mean)),
        ]),
        f"Pearson χ² = {fmt(srm.statistic, 6)}, df = {fmt(srm.df, 0)}, p = {significance(srm.p_value)}. "
        f"{srm_assessment} The assignment mechanism itself remains unverified.",
        "## Pre-treatment balance",
        "The baseline uses deliveries strictly before 28 September 2026 at 00:00 IST. Pre-launch net GMV subtracts refunds "
        f"processed before launch. This excludes {late_refunds[0]:,} later refund events worth INR {late_refunds[1]:,.2f} "
        "on pre-launch deliveries. AOV and recency stay undefined for users with no prior orders.",
        "Differences are treatment minus control. Numerical SMDs use the pooled sample standard deviation. "
        "Binary and city SMDs use the square root of the mean within-arm Bernoulli variance. Absolute SMD below 0.10 is a conventional "
        "diagnostic for practical balance. With several comparisons, individual unadjusted p-values are descriptive and should be read with the effect sizes.",
        table(["Metric", "Treatment n", "Treatment mean", "Treatment SD", "Control n", "Control mean",
               "Control SD", "Mean difference", "SMD", "Welch p"], [
            (r.metric, fmt(r.treatment_n, 0), fmt(r.treatment_mean), fmt(r.treatment_sd), fmt(r.control_n, 0),
             fmt(r.control_mean), fmt(r.control_sd), fmt(r.difference), fmt(r.smd, 4), significance(r.p_value))
            for r in numeric.itertuples()
        ]),
        table(["Binary metric", "Treatment active / assigned", "Treatment %", "Control active / assigned",
               "Control %", "Absolute difference (pp)", "SMD", "Two-proportion p"], [
            (active.metric, f"{fmt(active.treatment_count, 0)} / {fmt(active.treatment_n, 0)}", pct(active.treatment_mean),
             f"{fmt(active.control_count, 0)} / {fmt(active.control_n, 0)}", pct(active.control_mean),
             fmt(100 * active.absolute_difference), fmt(active.smd, 4), significance(active.p_value)),
        ]),
        "## City balance",
        f"Pearson χ² = {fmt(city_test.statistic, 6)}, df = {fmt(city_test.df, 0)}, "
        f"p = {significance(city_test.p_value)}, Cramér’s V = {fmt(city_test.cramers_v, 6)}.",
        table(["City", "Treatment n", "Treatment %", "Control n", "Control %", "Difference (pp)", "SMD"], [
            (r.metric, fmt(r.treatment_count, 0), pct(r.treatment_mean), fmt(r.control_count, 0),
             pct(r.control_mean), fmt(100 * r.difference), fmt(r.smd, 4)) for r in cities.itertuples()
        ]),
        "## Observed post-launch night fee compliance",
        "The compliance check uses zero fee for free delivery and a positive fee for control. The supplied materials "
        "do not specify an exhaustive control waiver policy. Exact observed fees are shown below. Affected customers "
        "are distinct within each row. Users without orders have no observed fee.",
        table(["Group", "Fee (INR)", "Deliveries", "Customers", "Compliant deliveries", "Unexpected deliveries",
               "Customers with unexpected fees"], [
            (group, "All observed fees" if total else ("Missing" if fee is None else fmt(fee, 2)),
             f"{orders:,}", f"{customers:,}",
             f"{compliant:,}", f"{unexpected:,}", f"{affected:,}")
            for group, fee, total, orders, customers, compliant, unexpected, affected in fees
        ]),
        "## Validation",
        table(["Check", "Violations", "Result"], [
            (name, violations, "PASS") for name, violations in checks
        ]),
        "## Assessment and limitations",
        f"{assessment} The largest absolute baseline SMD was {fmt(max_smd, 4)}.",
        "The dataset contains assignment and completed-delivery records. It does not record whether customers without "
        "orders saw the offer. The user-level contribution measures preserve both variable margin and occupied-night "
        "allocations. Any idle store-night costs remain outside arm allocations. Baseline checks cover measured "
        "customer attributes and available pre-launch history.",
    ]) + "\n"


def main() -> None:
    if __package__:
        from .business_questions import execute_answers, load_queries
        from .pipeline import DATABASE_PATH, PROJECT_ROOT
    else:
        from business_questions import execute_answers, load_queries
        from pipeline import DATABASE_PATH, PROJECT_ROOT

    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        checks = validate_experiment(connection)
        population = experiment_population(connection)
        expected = execute_answers(connection, {12: load_queries()[12]})[12]
        observed = {group: (users, night_orders) for group, users, _, night_orders, *_ in population}
        if observed != {r["experiment_group"]: (r["assigned_users"], r["night_orders"]) for r in expected}:
            raise ValueError("Experiment group counts or night orders differ from official Q12")
        checks.append(("Arm assignment and night order totals reconcile to official Q12", 0))

        baseline = connection.execute("""
            SELECT experiment_group, city, customer_tenure_days_at_launch, pre_order_count,
                pre_gmv, pre_net_gmv, pre_active_flag, pre_active_weeks
            FROM analytics.experiment_users ORDER BY customer_id
        """).fetchdf()
        fees = fee_compliance(connection)
        user_rows = sum(row[1] for row in population)
        user_columns = len(connection.execute("SELECT * FROM analytics.experiment_users LIMIT 0").description)
        week_columns = len(connection.execute("SELECT * FROM analytics.experiment_user_weeks LIMIT 0").description)
        week_rows, = connection.execute("SELECT count(*) FROM analytics.experiment_user_weeks").fetchone()
        late_refunds = connection.execute("""
            SELECT count(*), coalesce(sum(r.refund_amount), 0)
            FROM clean.refunds r JOIN clean.orders o ON o.order_id = r.original_order_id
            WHERE o.created_at_ist < ?::DATE AND r.created_at_ist >= ?::DATE
        """, [LAUNCH, LAUNCH]).fetchone()

    balance = balance_diagnostics(baseline)
    reports = PROJECT_ROOT / "reports"
    report = render_report(balance, population, fees, checks,
                           (user_rows, user_columns, week_rows, week_columns), late_refunds)
    (reports / "randomization_checks.md").write_text(report, encoding="utf-8")
    balance.to_csv(reports / "randomization_balance.csv", index=False,
                   float_format="%.15g", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    print(f"Validated {len(checks)} experiment checks and wrote randomization reports.")


if __name__ == "__main__":
    main()
