"""Analyze weekly treatment effects and descriptive retention in the assigned population."""

import csv

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

if __package__:
    from .business_questions import markdown_table
    from .experiment import ALPHA, GROUPS, POST_WEEKS, validate_experiment
    from .pipeline import DATABASE_PATH, PROJECT_ROOT
    from .treatment_effects import relative_lift
else:
    from business_questions import markdown_table
    from experiment import ALPHA, GROUPS, POST_WEEKS, validate_experiment
    from pipeline import DATABASE_PATH, PROJECT_ROOT
    from treatment_effects import relative_lift


OUTCOMES = (
    ("night_orders", "Night orders", "night_order_count", "orders/user/week", 1),
    ("conversion", "Night conversion", "night_conversion_flag", "pp", 100),
    ("variable_cm", "Night variable CM", "night_variable_cm", "INR/user/week", 1),
)
WEEKLY_FIELDS = [
    "night_order_count", "night_conversion_flag", "night_gmv", "night_variable_cm",
    "night_allocated_final_cm", "day_order_count", "day_gmv", "day_variable_cm",
]
EARLY = slice(0, 2)
LATE = slice(6, 8)


def welch(treatment, control, scale=1):
    test = stats.ttest_ind(treatment, control, equal_var=False)
    interval = test.confidence_interval(confidence_level=1 - ALPHA)
    t, c = treatment.mean(), control.mean()
    return dict(treatment=t * scale, control=c * scale, effect=(t - c) * scale,
                ci_low=interval.low * scale, ci_high=interval.high * scale, p_value=test.pvalue)


def proportions(treatment, control):
    counts = [int(treatment.sum()), int(control.sum())]
    sizes = [len(treatment), len(control)]
    _, p = proportions_ztest(counts, sizes) if 0 < sum(counts) < sum(sizes) else (0, 1)
    low, high = confint_proportions_2indep(counts[0], sizes[0], counts[1], sizes[1], method="newcomb", alpha=ALPHA)
    t, c = treatment.mean(), control.mean()
    return dict(treatment=t * 100, control=c * 100, effect=(t - c) * 100,
                ci_low=low * 100, ci_high=high * 100, p_value=p)


def adjust(rows, method):
    p = multipletests([r["p_value"] for r in rows], alpha=ALPHA, method=method)[1]
    for row, value in zip(rows, p):
        row.update(adjustment=method, adjusted_p_value=value)


def load_panel(connection):
    users = connection.execute("""
        SELECT customer_id, experiment_group, night_order_count, night_active_weeks
        FROM analytics.experiment_users ORDER BY customer_id
    """).fetchdf()
    weekly = connection.execute("""
        SELECT customer_id, experiment_group, post_launch_week, week_start, night_order_count,
            night_conversion_flag, night_gmv, night_variable_cm, night_allocated_final_cm,
            day_order_count, day_gmv, day_variable_cm
        FROM analytics.experiment_user_weeks ORDER BY customer_id, post_launch_week
    """).fetchdf()
    n = len(users)
    if (len(weekly) != n * POST_WEEKS or not users.customer_id.is_unique
        or not np.array_equal(weekly.customer_id, np.repeat(users.customer_id.to_numpy(), POST_WEEKS))
        or not np.array_equal(weekly.experiment_group, np.repeat(users.experiment_group.to_numpy(), POST_WEEKS))
        or not np.array_equal(weekly.post_launch_week, np.tile(np.arange(1, POST_WEEKS + 1), n))):
        raise ValueError("Invalid customer-week panel or assignment population")
    dates = weekly.week_start.iloc[:POST_WEEKS].dt.date
    panel = {field: weekly[field].to_numpy(dtype=float).reshape(n, POST_WEEKS) for field in WEEKLY_FIELDS}
    if not all(np.isfinite(x).all() for x in panel.values()):
        raise ValueError("Nonfinite weekly metrics")
    groups = users.experiment_group.to_numpy()
    if set(groups) != set(GROUPS):
        raise ValueError("Both assignment arms are required")
    return users, dates, panel, groups


def weekly_results(panel, groups, dates):
    masks = [groups == group for group in GROUPS]
    rows = [dict(post_launch_week=week + 1, week_start=dates.iloc[week]) for week in range(POST_WEEKS)]
    for role, mask in zip(("treatment", "control"), masks):
        n = int(mask.sum())
        for week, row in enumerate(rows):
            sums = {field: panel[field][mask, week].sum() for field in WEEKLY_FIELDS}
            orders = int(sums["night_order_count"])
            values = dict(
                assigned_customers=n, night_customers=int(sums["night_conversion_flag"]),
                night_conversion_rate=sums["night_conversion_flag"] / n,
                night_orders=orders, night_orders_per_user=orders / n,
                night_gmv=sums["night_gmv"], night_aov=sums["night_gmv"] / orders if orders else np.nan,
                night_variable_cm_per_user=sums["night_variable_cm"] / n,
                night_allocated_cm_per_user=sums["night_allocated_final_cm"] / n,
                day_orders_per_user=sums["day_order_count"] / n,
                day_variable_cm_per_user=sums["day_variable_cm"] / n,
            )
            row.update({f"{role}_{field}": value for field, value in values.items()})
    for key, _, field, _, scale in OUTCOMES:
        effects = []
        for week in range(POST_WEEKS):
            t, c = (panel[field][mask, week] for mask in masks)
            result = proportions(t, c) if key == "conversion" else welch(t, c, scale)
            result["relative_lift_pct"] = relative_lift(result["treatment"], result["control"], key == "variable_cm")
            effects.append(result)
        adjust(effects, "fdr_bh")
        for row, effect in zip(rows, effects):
            row.update({f"{key}_{field}": value for field, value in effect.items()
                        if field not in {"treatment", "control"}})
    return rows


def novelty_tests(panel, groups):
    rows = []
    masks = [groups == group for group in GROUPS]
    for key, label, field, unit, scale in OUTCOMES:
        early, late = (panel[field][:, period].mean(axis=1) for period in (EARLY, LATE))
        change = late - early
        result = welch(*(change[mask] for mask in masks), scale=scale)
        row = dict(test="late_minus_early", outcome_id=key, outcome=label, unit=unit, **result)
        for name, values in (("early", early), ("late", late)):
            detail = welch(*(values[mask] for mask in masks), scale=scale)
            row.update({f"{name}_{field}": value for field, value in detail.items()})
        rows.append(row)
    adjust(rows, "holm")
    return rows


def clustered_regressions(panel, groups):
    n = len(groups)
    treatment = np.repeat(groups == GROUPS[0], POST_WEEKS).astype(float)
    week = np.tile(np.arange(POST_WEEKS), n)
    clusters = np.repeat(np.arange(n), POST_WEEKS)
    # Only week and treatment terms are materialized. No customer indicators are needed.
    fixed = np.column_stack([np.ones(len(week)), treatment, week[:, None] == np.arange(1, POST_WEEKS)])
    saturated = np.column_stack([fixed, fixed[:, 2:] * treatment[:, None]])
    trend = np.column_stack([fixed, treatment * week])
    restriction = np.eye(saturated.shape[1])[fixed.shape[1]:]
    fit_options = dict(cov_type="cluster",
                       cov_kwds=dict(groups=clusters, use_correction=True, df_correction=True), use_t=True)
    joint_rows, trend_rows = [], []
    for key, label, field, unit, scale in OUTCOMES:
        y = panel[field].ravel() * scale
        fit = sm.OLS(y, saturated).fit(**fit_options)
        linear = sm.OLS(y, trend).fit(**fit_options)
        for model in (fit, linear):
            if (model.cov_type != "cluster" or model.df_resid_inference != n - 1
                or not np.array_equal(model.cov_kwds["groups"], clusters)):
                raise ValueError("Regression does not use customer-clustered inference")
        joint = fit.f_test(restriction)
        joint_rows.append(dict(
            test="joint_week_interactions", outcome_id=key, outcome=label, unit=unit,
            statistic=float(joint.fvalue), df_num=int(joint.df_num), df_denom=int(joint.df_denom),
            p_value=float(joint.pvalue), clusters=n, observations=len(y),
        ))
        low, high = linear.conf_int(alpha=ALPHA)[-1]
        trend_rows.append(dict(
            test="linear_treatment_by_week", outcome_id=key, outcome=label, unit=unit + " per week of trend",
            effect=linear.params[-1], ci_low=low, ci_high=high, statistic=linear.tvalues[-1],
            p_value=linear.pvalues[-1], df_denom=n - 1, clusters=n, observations=len(y),
        ))
    adjust(joint_rows, "holm")
    adjust(trend_rows, "holm")
    return joint_rows, trend_rows


def retention_and_engagement(panel, groups):
    active = panel["night_conversion_flag"].astype(bool)
    weeks = active.sum(axis=1)
    first = np.where(weeks > 0, active.argmax(axis=1) + 1, 0)
    order_totals = panel["night_order_count"].sum(axis=1)
    metrics = {
        "exactly_one_week": weeks == 1,
        "at_least_two_weeks": weeks >= 2,
        "at_least_four_weeks": weeks >= 4,
        "both_early_and_late": active[:, EARLY].any(axis=1) & active[:, LATE].any(axis=1),
        "multiple_orders_one_week": (weeks == 1) & (order_totals >= 2),
        "repeat_customers": order_totals >= 2,
    }
    scopes = [(group, groups == group) for group in GROUPS]
    retention, engagement = [], []
    for group, mask in [("overall", np.ones(len(groups), dtype=bool)), *scopes]:
        for cohort in range(1, POST_WEEKS + 1):
            members = mask & (first == cohort)
            cohort_size = int(members.sum())
            for horizon in range(POST_WEEKS):
                target = cohort + horizon
                observable = target <= POST_WEEKS
                retained = int(active[members, target - 1].sum()) if observable else None
                eligible = cohort_size if observable else 0
                retention.append(dict(scope=group, cohort_week=cohort, horizon=horizon, target_week=target,
                                      cohort_size=cohort_size, observable=observable, eligible_customers=eligible,
                                      retained_customers=retained, retention_rate=retained / eligible if eligible else None))
        n = int(mask.sum())
        night_customers = int((mask & (weeks > 0)).sum())
        for metric, selected in [
            *((f"active_weeks_{k}", weeks == k) for k in range(POST_WEEKS + 1)), *metrics.items()
        ]:
            count = int((mask & selected).sum())
            engagement.append(dict(test="engagement_summary", scope=group, outcome_id=metric, count=count,
                                   assigned_users=n, night_customers=night_customers, assigned_share=count / n,
                                   night_customer_share=count / night_customers if night_customers and metric != "active_weeks_0" else None))
    effects = []
    for key in ("at_least_two_weeks", "at_least_four_weeks", "both_early_and_late"):
        effects.append(dict(test="sustained_engagement", outcome_id=key, unit="pp",
                            **proportions(*(metrics[key][mask] for _, mask in scopes))))
    adjust(effects, "holm")
    return retention, engagement, effects

def validate_results(connection, users, panel, groups, weekly, novelty, regressions, retention, tests):
    checks = []

    def check(label, condition):
        if not condition:
            raise ValueError(f"Novelty validation failed: {label}")
        checks.append(label)

    check("Eight unique weeks contain the complete assignment population with unique customer-week keys",
          len(weekly) == POST_WEEKS and len({r["week_start"] for r in weekly}) == POST_WEEKS
          and all(row[f"{role}_assigned_customers"] == int((groups == group).sum()) for row in weekly
                  for role, group in zip(("treatment", "control"), GROUPS)))
    check("Early and late periods use two disjoint weeks each",
          panel["night_order_count"][:, EARLY].shape[1] == panel["night_order_count"][:, LATE].shape[1] == 2
          and EARLY.stop <= LATE.start)
    active = panel["night_conversion_flag"]
    check("Active weeks are in range and match the experiment users table",
          np.array_equal(active, panel["night_order_count"] > 0)
          and np.all((active.sum(axis=1) >= 0) & (active.sum(axis=1) <= POST_WEEKS))
          and np.array_equal(active.sum(axis=1), users.night_active_weeks)
          and np.array_equal(panel["night_order_count"].sum(axis=1), users.night_order_count))

    financial_diff, = connection.execute("""
        WITH cohort_weeks AS (
            SELECT week_start, sum(night_order_count) AS night_orders, sum(night_gmv) AS night_gmv,
                sum(night_variable_cm) AS night_variable_cm, sum(night_allocated_final_cm) AS night_allocated_cm,
                sum(day_order_count) AS day_orders, sum(day_gmv) AS day_gmv,
                sum(day_variable_cm) AS day_variable_cm
            FROM analytics.experiment_user_weeks GROUP BY week_start
        ), phase4 AS (
            SELECT week_start,
                sum(delivered_orders) FILTER (WHERE time_band = 'Night') AS night_orders,
                sum(total_gmv) FILTER (WHERE time_band = 'Night') AS night_gmv,
                sum(total_variable_cm) FILTER (WHERE time_band = 'Night') AS night_variable_cm,
                sum(total_contribution_margin + total_unallocated_store_cost) FILTER (WHERE time_band = 'Night') AS night_allocated_cm,
                sum(delivered_orders) FILTER (WHERE time_band = 'Day') AS day_orders,
                sum(total_gmv) FILTER (WHERE time_band = 'Day') AS day_gmv,
                sum(total_variable_cm) FILTER (WHERE time_band = 'Day') AS day_variable_cm
            FROM analytics.weekly_time_band WHERE is_post_launch GROUP BY week_start
        )
        SELECT count(*) FROM (
            (SELECT * FROM cohort_weeks EXCEPT ALL SELECT * FROM phase4)
            UNION ALL
            (SELECT * FROM phase4 EXCEPT ALL SELECT * FROM cohort_weeks)
        )
    """).fetchone()
    check("Weekly orders, GMV and contribution reconcile exactly to Phase 4, excluding idle cost from allocated CM",
          financial_diff == 0)
    with (PROJECT_ROOT / "reports" / "treatment_effects.csv").open(encoding="utf-8", newline="") as stream:
        previous = {row["outcome_id"]: row for row in csv.DictReader(stream)
                    if row["family"] in {"primary", "secondary"}}
    prior_fields = dict(night_orders="night_order_count", night_gmv="night_gmv", night_variable_cm="night_variable_cm",
                        night_allocated_per_user="night_allocated_final_cm", day_orders="day_order_count",
                        day_variable_cm="day_variable_cm")
    check("Weekly arm totals reconcile to the Phase 6.2 per-assigned-user outcomes",
          all(np.isclose(panel[field][groups == group].sum(axis=1).mean(),
                         float(previous[key][role]), rtol=1e-12, atol=1e-12)
              for key, field in prior_fields.items() for role, group in zip(("treatment", "control"), GROUPS)))

    check("Cohort sizes reconcile to unique night customers overall and in each arm",
          all(sum(r["cohort_size"] for r in retention if r["scope"] == scope and r["horizon"] == 0)
              == int(np.count_nonzero(mask & active.any(axis=1)))
              for scope, mask in [("overall", np.ones(len(groups), dtype=bool)),
                                  *((group, groups == group) for group in GROUPS)]))
    check("Week 0 retention is 100% for each nonempty cohort",
          all(r["retention_rate"] == 1 for r in retention if r["horizon"] == 0 and r["eligible_customers"]))
    check("Unobservable retention is NULL and all observed rates and denominators are valid",
          all(r["observable"] == (r["cohort_week"] + r["horizon"] <= POST_WEEKS)
              and r["eligible_customers"] == (r["cohort_size"] if r["observable"] else 0)
              and (0 <= r["retention_rate"] == r["retained_customers"] / r["eligible_customers"] <= 1
                   if r["eligible_customers"] else r["retention_rate"] is None)
              and (r["observable"] or r["retained_customers"] is None) for r in retention))
    check("Regression inference clusters all eight records per assigned customer",
          all(r["clusters"] == len(users) and r["observations"] == len(users) * POST_WEEKS
              and r["df_denom"] == len(users) - 1 for r in regressions))
    check("Every adjusted p-value is valid and each reported interval has ordered bounds",
          all(0 <= r["p_value"] <= r["adjusted_p_value"] <= 1
              and ("ci_low" not in r or r["ci_low"] <= r["ci_high"]) for r in tests)
          and all(0 <= row[f"{key}_p_value"] <= row[f"{key}_adjusted_p_value"] <= 1
                  and row[f"{key}_ci_low"] <= row[f"{key}_ci_high"] for row in weekly for key, *_ in OUTCOMES))
    check("The late-minus-early contrast equals the change in treatment effects",
          all(np.isclose(row["effect"], row["late_effect"] - row["early_effect"], atol=1e-12) for row in novelty))
    return checks


ENGAGEMENT_LABELS = {
    "exactly_one_week": "Exactly one active night week",
    "at_least_two_weeks": "At least two active night weeks",
    "at_least_four_weeks": "At least four active night weeks",
    "both_early_and_late": "Active in both early and late periods",
    "multiple_orders_one_week": "Multiple orders in only one active week",
    "repeat_customers": "Two or more orders, any weeks",
}


def render_report(weekly, novelty, joint, trend, retention, engagement, sustained, checks):
    def number(value, places=3):
        return f"{value:,.{places}f}"

    def p(value):
        return f"{value:.4g}"

    def effect(row, places=4):
        return f"{row['effect']:+.{places}f} [{row['ci_low']:.{places}f}, {row['ci_high']:.{places}f}]"

    def week_effect(row, key, places=4):
        return effect({field: row[f"{key}_{field}"] for field in ("effect", "ci_low", "ci_high")}, places)

    def percent(value):
        return f"{100 * value:.2f}%" if value is not None else "—"

    order, conversion, cm = novelty
    overall_orders = sum(w["night_orders_effect"] for w in weekly)
    total_lift = 100 * overall_orders / sum(w["control_night_orders_per_user"] for w in weekly)
    early_share = sum(w["night_orders_effect"] for w in weekly[:2]) / overall_orders
    night_customers = next(r["night_customers"] for r in engagement if r["scope"] == "overall")
    indexed = {(r["scope"], r["outcome_id"]): r for r in engagement}
    repeat = indexed["overall", "repeat_customers"]["count"]
    single_repeat = indexed["overall", "multiple_orders_one_week"]["count"]
    late_demand = (
        "The late order interval includes zero, so the remaining incremental demand is uncertain."
        if order["late_ci_low"] <= 0 <= order["late_ci_high"]
        else "The late order interval excludes zero."
    )
    decay = (
        "The Holm-adjusted early-to-late contrast supports a decline in the order effect."
        if order["effect"] < 0 and order["adjusted_p_value"] < ALPHA
        else "The Holm-adjusted early-to-late contrast leaves order-effect decay uncertain."
    )
    trend_summary = " ".join(
        f"The {r['outcome'].lower()} treatment effect "
        + ("decreased on the fitted linear trend." if r["effect"] < 0 else "increased on the fitted linear trend.")
        if r["adjusted_p_value"] < ALPHA
        else f"The fitted trend for {r['outcome'].lower()} remains uncertain."
        for r in trend
    )
    sections = [
        "# Zippto Night Owl novelty and retention",
        "## Findings",
        f"Across eight weeks the night-order lift was **{total_lift:.3f}%**. Weeks 1–2 accounted for "
        f"**{percent(early_share)}** of the net incremental orders per assigned customer. {decay} {late_demand}",
        f"The night variable contribution effect was INR {number(cm['early_effect'], 3)} per assigned user-week early "
        f"and INR {number(cm['late_effect'], 3)} late. {sum(w['variable_cm_effect'] < 0 for w in weekly)} of "
        f"{POST_WEEKS} weekly point estimates were negative.",
        "The panel includes all assigned customers every week. Contrasts are free delivery minus control. "
        "Night is 00:00 to 04:00 IST. Conversion effects are in percentage points. Intervals are pointwise "
        "95% intervals. Weekly analyses are exploratory; p-values use Benjamini–Hochberg within each outcome's "
        "eight comparisons.",
        "## Weekly treatment effects",
        markdown_table(["Week", "Starts", "Night orders T / C", "Order effect [95% CI]", "Order lift",
                        "Order BH p", "Conversion pp [95% CI]", "Conversion BH p",
                        "Variable CM INR/user [95% CI]", "CM BH p"], [
            (w["post_launch_week"], w["week_start"], f"{w['treatment_night_orders']:,} / {w['control_night_orders']:,}",
             week_effect(w, "night_orders", 5), f"{w['night_orders_relative_lift_pct']:+.2f}%",
             p(w["night_orders_adjusted_p_value"]), week_effect(w, "conversion", 3), p(w["conversion_adjusted_p_value"]),
             week_effect(w, "variable_cm", 3), p(w["variable_cm_adjusted_p_value"])) for w in weekly
        ]),
        "The weekly CSV includes assigned and active customers, conversion rates, night GMV and ratio-of-sums AOV, "
        "variable and allocated night contribution, and daytime orders and variable contribution for both arms.",
        "## Early versus late",
        "Each customer's two weekly observations are averaged within each period. The late-minus-early change is "
        "then compared across assigned arms with a Welch test. This keeps each customer's observations together. "
        "Holm adjusts the three change tests. Period effects and their intervals describe the two windows separately.",
        markdown_table(["Outcome", "Unit", "Early T / C", "Early effect [95% CI]", "Late T / C",
                        "Late effect [95% CI]", "Change in effect [95% CI]", "Raw p", "Holm p"], [
            (r["outcome"], r["unit"], f"{number(r['early_treatment'], 4)} / {number(r['early_control'], 4)}",
             effect({k: r[f"early_{k}"] for k in ("effect", "ci_low", "ci_high")}),
             f"{number(r['late_treatment'], 4)} / {number(r['late_control'], 4)}",
             effect({k: r[f"late_{k}"] for k in ("effect", "ci_low", "ci_high")}),
             effect(r), p(r["p_value"]), p(r["adjusted_p_value"])) for r in novelty
        ]),
        "## Treatment-by-week regressions",
        f"OLS uses treatment, categorical week effects, and treatment-by-week interactions with "
        f"{joint[0]['clusters']:,} customer clusters. Week 1 is the reference. The supplementary linear "
        "interaction retains the categorical week main effects. Each set of three p-values uses Holm.",
        markdown_table(["Outcome", "Joint F", "df", "Joint p / Holm p", "Linear trend [95% CI] per week",
                        "Trend p / Holm p"], [
            (a["outcome"], number(a["statistic"]), f"{a['df_num']}, {a['df_denom']:,}",
             f"{p(a['p_value'])} / {p(a['adjusted_p_value'])}", effect(b),
             f"{p(b['p_value'])} / {p(b['adjusted_p_value'])}") for a, b in zip(joint, trend)
        ]),
        trend_summary,
        "## Retention cohorts",
        "Cohorts start in each customer's first observed night-order week. A cell is the share of that cohort "
        "with at least one order in the indicated later week. The eligible denominator for every observed cell "
        "is the cohort size; dashes mark horizons outside observation. Cohort comparisons are descriptive "
        "because customers enter them after assignment.",
    ]
    for scope in ("overall", *GROUPS):
        rows = []
        for week in range(1, POST_WEEKS + 1):
            cells = [r for r in retention if r["scope"] == scope and r["cohort_week"] == week]
            rows.append((week, f"{cells[0]['cohort_size']:,}", *(percent(r["retention_rate"]) for r in cells)))
        sections.extend([f"### {scope}", markdown_table(
            ["First week", "Cohort size", *(f"+{i}" for i in range(POST_WEEKS))], rows)])
    sections.extend([
        "## Sustained engagement",
        markdown_table(["Active night weeks", "Overall", "Free delivery", "Control"], [
            (k, *(f"{indexed[group, f'active_weeks_{k}']['count']:,}" for group in ("overall", *GROUPS)))
            for k in range(POST_WEEKS + 1)
        ]),
        markdown_table(["Metric", "Overall", "Free delivery", "Control"], [
            (label, *(f"{indexed[group, key]['count']:,}" for group in ("overall", *GROUPS)))
            for key, label in ENGAGEMENT_LABELS.items()
        ]),
        f"Of {night_customers:,} night customers, {repeat:,} placed multiple orders. "
        f"Of those repeat customers, {repeat - single_repeat:,} returned in at least two distinct weeks "
        f"and {single_repeat:,} ({percent(single_repeat / repeat)}) confined all their night orders to one week.",
        "The following intention-to-treat comparisons use everyone assigned. Binary effects have Newcombe intervals "
        "and two-proportion tests, with Holm adjustment across these three comparisons.",
        markdown_table(["Metric", "Treatment %", "Control %", "Effect pp [95% CI]", "Raw p", "Holm p"], [
            (ENGAGEMENT_LABELS[r["outcome_id"]], number(r["treatment"]), number(r["control"]), effect(r, 3),
             p(r["p_value"]), p(r["adjusted_p_value"])) for r in sustained
        ]),
        "## Interpretation and follow-up",
        "Changes in the treatment effect are tested directly through the early-to-late contrast and the "
        "clustered regressions. The weekly levels and the selected first-order cohorts provide descriptive context.",
        "The fee offer remained active during all eight weeks. Longer-run habit formation and retention after "
        "withdrawal remain unobserved. A follow-up could randomize continued versus withdrawn fee waivers among "
        "previously eligible users, predefine follow-up windows, and measure both engagement and contribution "
        "after the offer ends.",
        "## Validation",
        markdown_table(["Check", "Result"], [(label, "PASS") for label in checks]),
    ])
    return "\n\n".join(sections) + "\n"


def main():
    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        prior_checks = validate_experiment(connection)
        users, dates, panel, groups = load_panel(connection)
        weekly = weekly_results(panel, groups, dates)
        novelty = novelty_tests(panel, groups)
        joint, trend = clustered_regressions(panel, groups)
        retention, engagement, sustained = retention_and_engagement(panel, groups)
        tests = [*novelty, *joint, *trend, *sustained]
        checks = validate_results(connection, users, panel, groups, weekly, novelty, joint + trend, retention, tests)
        checks.insert(0, f"All {len(prior_checks)} Phase 6.1 dataset checks still pass")

    reports = PROJECT_ROOT / "reports"
    report = render_report(weekly, novelty, joint, trend, retention, engagement, sustained, checks)
    (reports / "novelty_analysis.md").write_text(report, encoding="utf-8")
    for filename, records in (
        ("weekly_experiment.csv", weekly),
        ("retention_cohorts.csv", retention),
        ("novelty_tests.csv", [*tests, *engagement]),
    ):
        pd.DataFrame.from_records(records).to_csv(reports / filename, index=False, lineterminator="\n")
    print(f"Wrote novelty, weekly and retention outputs with {len(checks)} passing validation checks.")


if __name__ == "__main__":
    main()
