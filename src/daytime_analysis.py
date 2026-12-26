"""Summarize daytime behaviour for the complete experiment assignment population."""

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from src.business_questions import markdown_table
from src.novelty_analysis import welch
from src.pipeline import DATABASE_PATH, PROJECT_ROOT


REPORTS = PROJECT_ROOT / "reports"
METRICS = {
    "day_orders": ("Day orders", "orders/customer", 1),
    "day_gmv": ("Day GMV", "INR/customer", 1),
    "day_variable_cm": ("Day variable contribution", "INR/customer", 1),
    "day_active": ("Day-active customers", "%", 100),
    "total_orders": ("Total orders", "orders/customer", 1),
}
COHORTS = ("Night adopters", "Non-adopters")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def row(section, metric, group, unit, estimate, ci_low=None, ci_high=None, **extra):
    return dict(section=section, metric=metric, group=group, unit=unit,
                estimate=estimate, ci_low=ci_low, ci_high=ci_high, **extra)


def contrast(section, metric, unit, adopter, other, group="Adopters minus non-adopters"):
    result = welch(adopter, other)
    return row(section, metric, group, unit, result["effect"], result["ci_low"], result["ci_high"],
               n=len(adopter), comparison_n=len(other))


def adoption_comparison(users):
    baseline = users[["pre_active_flag", "pre_active_weeks", "pre_order_count",
                      "pre_gmv", "customer_tenure_days_at_launch"]].astype(float)
    factors = pd.get_dummies(users[["city", "experiment_group"]], drop_first=True, dtype=float)
    design = sm.add_constant(pd.concat([users.night_adopter.astype(float), baseline, factors], axis=1))
    require(np.isfinite(design).all().all() and np.linalg.matrix_rank(design) == design.shape[1],
            "Missing or collinear adjustment covariates")
    adopters = users.night_adopter
    output = []
    for field, (_, unit, scale) in METRICS.items():
        pre, post = (users[f"{period}_{field}"].astype(float) * scale for period in ("pre", "post"))
        change = post - pre
        change_unit = "pp" if field == "day_active" else unit
        for group, mask in zip(COHORTS, (adopters, ~adopters), strict=True):
            values = change[mask]
            ci = stats.ttest_1samp(values, 0).confidence_interval()
            output.append(row("within_cohort", field, group, change_unit, values.mean(), ci.low, ci.high,
                              n=int(mask.sum()), pre_mean=pre[mask].mean(), post_mean=post[mask].mean(),
                              level_unit=unit))
        output.append(contrast("difference_in_changes", field, change_unit, change[adopters], change[~adopters]))
        fit = sm.OLS(change, design, missing="raise").fit(cov_type="HC3", use_t=True)
        require(fit.nobs == len(users), "Baseline adjustment dropped assigned customers")
        low, high = fit.conf_int().loc["night_adopter"]
        output.append(row("baseline_adjusted", field, "Adopters minus non-adopters", change_unit,
                          fit.params["night_adopter"], low, high, n=len(users)))
    return output


def weekly_comparison(users, weekly):
    weekly_rows = []
    for week in weekly.itertuples(index=False):
        group = COHORTS[0] if week.night_adopter else COHORTS[1]
        weekly_rows.append(row("weekly_trend", "day_orders", group,
                               "orders/customer/week", week.orders_per_customer, n=week.customers,
                               phase="post" if week.is_post_launch else "pre", week_number=week.week_number,
                               week_start=week.week_start.date().isoformat(), total=week.day_orders))
    adopter = users.night_adopter
    slopes = users.pre_day_slope
    unit = "orders/customer/week per elapsed week"
    pretrend = []
    for group, values in zip(COHORTS, (slopes[adopter], slopes[~adopter]), strict=True):
        ci = stats.ttest_1samp(values, 0).confidence_interval()
        pretrend.append(row("pretrend", "day_orders", group, unit, values.mean(), ci.low, ci.high, n=len(values)))
    pretrend.append(contrast("pretrend", "day_orders", unit, slopes[adopter], slopes[~adopter]))
    return weekly_rows, pretrend


def randomized_comparison(users):
    prior = pd.read_csv(REPORTS / "treatment_effects.csv")
    prior = prior.loc[prior.family.isin(("primary", "secondary"))].set_index("outcome_id")
    treatment = users.experiment_group.eq("free_delivery")
    require(set(users.experiment_group) == {"free_delivery", "control"}, "Unexpected experiment assignment")
    output = []
    for field, unit in (("night_orders", "orders/customer"), ("day_orders", "orders/customer"),
                        ("total_orders", "orders/customer"), ("day_variable_cm", "INR/customer"),
                        ("total_variable_cm", "INR/customer")):
        values = users[f"post_{field}"].astype(float)
        result = welch(values[treatment], values[~treatment])
        source = "Bonus exploratory contrast"
        if field != "total_orders":
            published = prior.loc[field]
            fields = ("effect", "ci_low", "ci_high", "treatment", "control")
            require(np.allclose([result[k] for k in fields], published[list(fields)].astype(float),
                                rtol=1e-12, atol=1e-9), f"Randomized {field} disagrees with the existing result")
            require(int(treatment.sum()) == published.treatment_n and int((~treatment).sum()) == published.control_n,
                    f"Randomized {field} denominators disagree")
            result = published
            source = "Existing intent-to-treat estimate"
        output.append(row("randomized_itt", field, "Free delivery minus control", unit, result["effect"],
                          result["ci_low"], result["ci_high"], n=int(treatment.sum()),
                          comparison_n=int((~treatment).sum()), treatment_mean=result["treatment"],
                          control_mean=result["control"], method=source))
    return output


def validate(connection, users, weekly):
    checks = []

    def check(ok, message):
        require(ok, f"Validation failed: {message}")
        checks.append(message)

    check(connection.execute("""
        SELECT count(*) = count(DISTINCT c.customer_id) AND
            count(*) = (SELECT count(*) FROM clean.experiment_assignment) AND
            count(*) FILTER (WHERE a.customer_id IS NULL OR c.experiment_group IS DISTINCT FROM a.experiment_group) = 0
        FROM daytime_customers c LEFT JOIN clean.experiment_assignment a USING (customer_id)
    """).fetchone()[0],
          "Every assigned customer appears once in their assigned arm.")
    check(connection.execute("""
        SELECT count(*) = (SELECT count(*) FROM clean.orders)
            AND count(*) FILTER (WHERE variable_cm IS NULL) = 0
        FROM daytime_order_facts
    """).fetchone()[0], "Clean delivery count and complete Phase 4 variable-cost join reconcile.")
    check(connection.execute("""
        SELECT count(*) = 0 FROM daytime_customers c JOIN analytics.experiment_users u USING (customer_id)
        WHERE (c.pre_total_orders, c.post_total_orders, c.post_night_orders, c.night_adopter,
               c.post_day_orders, c.post_day_gmv, c.post_day_variable_cm) IS DISTINCT FROM
              (u.pre_order_count, u.post_total_order_count, u.night_order_count, u.night_conversion_flag,
               u.post_day_order_count, u.post_day_gmv, u.post_day_variable_cm)
    """).fetchone()[0], "Customer-level delivery totals, adoption, post-day GMV and variable contribution match Phase 6.")
    check(connection.execute("""
        WITH grouped AS (
            SELECT is_post_launch, week_start, sum(day_orders) AS orders, sum(day_gmv) AS gmv,
                   sum(day_variable_cm) AS cm, sum(total_orders) AS total_orders
            FROM daytime_customer_weeks JOIN
                (SELECT DISTINCT week_number, week_start FROM daytime_order_facts) USING (week_number)
            GROUP BY is_post_launch, week_start
        ), phase4 AS (
            SELECT is_post_launch, week_start, sum(delivered_orders) FILTER (WHERE time_band = 'Day') AS orders,
                   sum(total_gmv) FILTER (WHERE time_band = 'Day') AS gmv,
                   sum(total_variable_cm) FILTER (WHERE time_band = 'Day') AS cm,
                   sum(delivered_orders) AS total_orders
            FROM analytics.economics_summary WHERE grain = 'week' GROUP BY is_post_launch, week_start
        )
        SELECT count(*) = 0 FROM grouped g FULL JOIN phase4 p USING (is_post_launch, week_start)
        WHERE g.week_start IS NULL OR p.week_start IS NULL
            OR (g.orders, g.gmv, g.cm, g.total_orders) IS DISTINCT FROM (p.orders, p.gmv, p.cm, p.total_orders)
    """).fetchone()[0], "All 16 weeks reconcile to Phase 4 day orders, GMV, variable contribution and total orders.")
    check(connection.execute("""
        SELECT list(DISTINCT week_number ORDER BY week_number) = list_value(1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16)
            AND count(*) FILTER (WHERE is_post_launch <> (week_number >= 9)
                OR week_start <> DATE '2026-08-03' + (week_number - 1)::INTEGER * 7) = 0
        FROM daytime_order_facts
    """).fetchone()[0], "Weeks 1–8 and 9–16 match the official before/after IST calendar.")
    for flag, group in users.groupby("night_adopter"):
        label = COHORTS[0] if flag else COHORTS[1]
        records = weekly.loc[weekly.night_adopter.eq(flag)].sort_values("week_number")
        pre = records.loc[~records.is_post_launch]
        post = records.loc[records.is_post_launch]
        check(len(pre) == len(post) == 8 and records.customers.eq(len(group)).all()
              and pre.day_orders.sum() == group.pre_day_orders.sum()
              and post.day_orders.sum() == group.post_day_orders.sum()
              and np.isclose(np.polyfit(pre.week_number, pre.orders_per_customer, 1)[0], group.pre_day_slope.mean()),
              f"{label} weekly counts, denominators and pre-launch slope reconcile independently.")
    return checks


def estimate_text(record, decimals=3):
    return (f"{record['estimate']:+,.{decimals}f} "
            f"[{record['ci_low']:+,.{decimals}f}, {record['ci_high']:+,.{decimals}f}]")


def render_report(observational, pretrend, randomized, zero_both, checks):
    cohorts = {r["group"]: r["n"] for r in observational if
               r["section"] == "within_cohort" and r["metric"] == "day_orders"}
    indexed = {(r["section"], r["metric"], r["group"]): r for r in observational}
    randomized_by_metric = {r["metric"]: r for r in randomized}
    contrast_group = "Adopters minus non-adopters"
    day = indexed["difference_in_changes", "day_orders", contrast_group]
    adjusted = indexed["baseline_adjusted", "day_orders", contrast_group]
    total = randomized_by_metric["total_orders"]
    randomized_day = randomized_by_metric["day_orders"]
    randomized_night = randomized_by_metric["night_orders"]
    pretrend_gap = pretrend[-1]
    slope_message = ("The estimated pre-launch slope difference was small and its interval included zero."
                     if pretrend_gap["ci_low"] <= 0 <= pretrend_gap["ci_high"] else
                     "The estimated pre-launch slope difference had a 95% interval that excluded zero.")
    ci_total_cm = estimate_text(randomized_by_metric["total_variable_cm"], decimals=2)
    # The evidence summary follows the interval signs, including if the analysis is rerun.
    volume = ("supports additional order demand from the fee waiver" if total["ci_low"] > 0
              else "does not resolve whether the fee waiver increased total order demand")
    shift = ("is consistent with some displacement of daytime orders" if randomized_day["ci_high"] < 0
             else "does not establish daytime cannibalization" if randomized_day["ci_low"] <= 0
             else "indicates daytime order growth under the fee waiver")
    rows = []
    for field, (label, unit, _) in METRICS.items():
        decimals = 2 if field in {"day_gmv", "day_variable_cm", "day_active"} else 3
        values = [indexed["within_cohort", field, group] for group in COHORTS]
        periods = [f"{v['pre_mean']:,.{decimals}f} → {v['post_mean']:,.{decimals}f}" for v in values]
        rows.append((f"{label} ({unit})", periods[0], estimate_text(values[0], decimals), periods[1],
                     estimate_text(values[1], decimals),
                     estimate_text(indexed["difference_in_changes", field, contrast_group], decimals),
                     estimate_text(indexed["baseline_adjusted", field, contrast_group], decimals)))
    return "\n".join([
        "# Daytime behaviour and cannibalization",
        "",
        f"Among {sum(cohorts.values()):,} assigned customers, {cohorts[COHORTS[0]]:,} had a post-launch night delivery "
        f"and {cohorts[COHORTS[1]]:,} did not. The analysis includes {zero_both:,} customers with zero "
        "deliveries in both periods.",
        "",
        f"The difference in daytime changes was {estimate_text(day)} orders per customer for adopters relative to "
        f"non-adopters (point estimate and 95% CI). After baseline adjustment, the difference was {estimate_text(adjusted)}. "
        "Adoption was self-selected and defined using post-launch behaviour.",
        "",
        f"The exploratory randomized total-order contrast {volume}. The daytime contrast {shift}. "
        "The experiment estimates the effect of offering free night delivery during the launch window. "
        "The effect of launching midnight delivery remains unidentified.",
        "",
        "## Before and after by adoption group",
        "",
        markdown_table(("Metric", "Adopters pre → post", "Change [95% CI]", "Non-adopters pre → post",
                        "Change [95% CI]", "Difference in changes [95% CI]", "Adjusted difference [95% CI]"), rows),
        "",
        "Each period covers eight IST weeks. Pre-launch spans 3 August through 27 September 2026. Post-launch spans "
        "28 September through 22 November 2026. Night means orders placed at or after 00:00 and before 04:00 IST, restricted "
        "to cleaned deliveries. Day GMV uses original GMV. Variable contribution uses Phase 4 merchandise margin plus "
        "delivery fees less rider and packaging costs. Day-active means at least one daytime delivery in the period. "
        "Every average uses the complete assigned cohort denominator. Changes in activity are percentage points.",
        "",
        "Within-cohort intervals use paired customer changes. Unadjusted contrasts use Welch intervals on those "
        "changes. The baseline sensitivity regresses customer changes on adoption, pre-launch activity and active "
        "weeks, order frequency, original GMV, city, tenure at launch, and assigned arm, using HC3 standard errors. "
        "Intervals are pointwise.",
        "",
        "## Weekly daytime order trends",
        "",
        "The CSV includes 16 weekly observations per cohort with the full cohort denominator. The pre-launch "
        "diagnostic fits a linear slope across weeks 1–8 for each customer, including zero-order weeks.",
        "",
        markdown_table(("Group", "Pre-launch slope [95% CI]", "Unit"),
                       [(r["group"], estimate_text(r, 5), r["unit"]) for r in pretrend]),
        "",
        f"{slope_message} This diagnostic covers linear change only. Baseline differences, seasonality, unmeasured preferences "
        "and selection on post-launch activity can all affect the adopter comparison. Higher post-launch total orders "
        "among adopters also partly reflect the night deliveries used to define the group.",
        "",
        "## Randomized fee-waiver comparison",
        "",
        markdown_table(("Metric", "Unit", "Free delivery", "Control", "Difference [95% CI]", "Source"),
                       [(r["metric"].replace("_", " ").capitalize(), r["unit"], f"{r['treatment_mean']:,.3f}",
                         f"{r['control_mean']:,.3f}", estimate_text(r), r["method"]) for r in randomized]),
        "",
        f"The waiver increased night orders by {estimate_text(randomized_night)} per assigned customer. "
        "The total-order interval is an exploratory Welch comparison on each customer's combined day and night "
        f"order count. The estimated change in total variable contribution was INR {ci_total_cm} per assigned customer.",
        "",
        "## Validation",
        "",
        *(f"- {check}" for check in checks),
        "",
    ])


def main():
    sql = PROJECT_ROOT / "sql/07_daytime_behaviour.sql"
    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        connection.execute(sql.read_text(encoding="utf-8"))
        users = connection.execute("""
            SELECT c.* EXCLUDE (customer_id), u.post_total_variable_cm
            FROM daytime_customers c JOIN analytics.experiment_users u USING (customer_id)
            ORDER BY c.customer_id
        """).df()
        weekly = connection.execute("SELECT * FROM daytime_weekly ORDER BY night_adopter DESC, week_number").df()
        checks = validate(connection, users, weekly)
    observational = adoption_comparison(users)
    weeks, pretrend = weekly_comparison(users, weekly)
    randomized = randomized_comparison(users)
    checks.extend(("The adjusted models retained all assigned customers.",
                   "Four randomized point estimates and confidence intervals match the existing results."))
    zero_both = int((users.pre_total_orders.eq(0) & users.post_total_orders.eq(0)).sum())
    report = render_report(observational, pretrend, randomized, zero_both, checks)
    frame = pd.DataFrame([*observational, *weeks, *pretrend, *randomized])
    for field in ("n", "comparison_n", "week_number", "total"):
        frame[field] = frame[field].astype("Int64")
    frame.to_csv(REPORTS / "daytime_behaviour.csv", index=False, lineterminator="\n")
    (REPORTS / "daytime_behaviour.md").write_text(report, encoding="utf-8")
    print(f"Generated daytime behaviour reports for {len(users):,} assigned customers.")
    for check in checks:
        print(f"PASS: {check}")


if __name__ == "__main__":
    main()
