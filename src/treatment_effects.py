"""Estimate customer-level intention-to-treat effects and write aggregate reports."""

from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

if __package__:
    from .business_questions import execute_answers, load_queries, markdown_table
    from .experiment import ALPHA, GROUPS
    from .pipeline import DATABASE_PATH, PROJECT_ROOT
else:
    from business_questions import execute_answers, load_queries, markdown_table
    from experiment import ALPHA, GROUPS
    from pipeline import DATABASE_PATH, PROJECT_ROOT


SEED = 62026
REPLICATES = 5_000
BATCH = 64
COVARIATES = ("pre_order_count", "pre_gmv", "pre_active_flag", "customer_tenure_days_at_launch", "city")


@dataclass(frozen=True)
class Outcome:
    key: str
    label: str
    unit: str
    numerator: str
    method: str = "mean"
    denominator: str | None = None
    margin: bool = False


PRIMARY = (
    Outcome("night_orders", "Night orders per assigned user", "orders/user", "night_order_count"),
    Outcome("night_variable_cm", "Night variable CM per assigned user", "INR/user", "night_variable_cm", margin=True),
)
SECONDARY = (
    Outcome("conversion", "Night conversion", "pp", "night_conversion_flag", "binary"),
    Outcome("repeat", "Night repeat incidence among all assigned users", "pp", "night_repeat_flag", "binary"),
    Outcome("converter_frequency", "Night orders per converting customer", "orders/converter",
            "night_order_count", "ratio", "night_conversion_flag"),
    Outcome("aov", "Night average order value", "INR/order", "night_gmv", "ratio", "night_order_count"),
    Outcome("night_gmv", "Night GMV per assigned user", "INR/user", "night_gmv"),
    Outcome("night_revenue", "Night net revenue per assigned user", "INR/user", "night_net_revenue"),
    Outcome("night_fees", "Night delivery fee revenue per assigned user", "INR/user", "night_delivery_fees"),
    Outcome("night_variable_per_order", "Night variable CM per order", "INR/order",
            "night_variable_cm", "ratio", "night_order_count", margin=True),
    Outcome("night_allocated_per_order", "Night allocated final CM per order", "INR/order",
            "night_allocated_final_cm", "ratio", "night_order_count", margin=True),
    Outcome("night_allocated_per_user", "Night allocated final CM per assigned user", "INR/user",
            "night_allocated_final_cm", margin=True),
    Outcome("day_orders", "Post-launch daytime orders per assigned user", "orders/user", "post_day_order_count"),
    Outcome("day_variable_cm", "Post-launch daytime variable CM per assigned user", "INR/user",
            "post_day_variable_cm", margin=True),
    Outcome("total_orders", "Post-launch total orders per assigned user", "orders/user", "post_total_order_count"),
    Outcome("total_variable_cm", "Post-launch total variable CM per assigned user", "INR/user",
            "post_total_variable_cm", margin=True),
)
FINANCIAL_COMPONENTS = (
    Outcome("merchandise_margin", "Night merchandise margin", "INR/user", "night_merchandise_margin"),
    Outcome("delivery_fee_revenue", "Night delivery fee revenue", "INR/user", "night_delivery_fees"),
    Outcome("rider_cost", "Night rider cost", "INR/user", "night_rider_cost"),
    Outcome("packaging_cost", "Night packaging cost", "INR/user", "night_packaging_cost"),
    *[outcome for outcome in PRIMARY + SECONDARY
      if outcome.key in {"night_variable_cm", "day_variable_cm", "total_variable_cm"}],
)


def bootstrap_means(arm: pd.DataFrame, fields: list[str], rng: np.random.Generator) -> dict[str, np.ndarray]:
    values = arm[fields].to_numpy(dtype=float)
    n = len(values)
    draws = np.empty((REPLICATES, len(fields)))
    probabilities = np.full(n, 1 / n)
    for start in range(0, REPLICATES, BATCH):
        stop = min(start + BATCH, REPLICATES)
        # Multinomial frequencies are equivalent to drawing n whole customers with replacement.
        weights = rng.multinomial(n, probabilities, size=stop - start)
        draws[start:stop] = (weights.astype(float) @ values) / n
    return dict(zip(fields, draws.T))


def divide(numerator, denominator):
    return np.divide(
        numerator, denominator, out=np.full_like(numerator, np.nan, dtype=float), where=denominator > 0
    )


def percentile_interval(samples: np.ndarray) -> tuple[float, float, int]:
    valid = samples[np.isfinite(samples)]
    if len(valid) == 0:
        return np.nan, np.nan, 0
    low, high = np.quantile(valid, [ALPHA / 2, 1 - ALPHA / 2])
    return low, high, len(valid)


def relative_lift(treatment, control, margin=False):
    if control <= 0 or (margin and treatment <= 0):
        return np.nan
    return 100 * (treatment - control) / control


def estimate(outcome: Outcome, arms: list[pd.DataFrame], draws: list[dict]) -> dict:
    t, c = (arm[outcome.numerator].to_numpy(dtype=float) for arm in arms)
    nt, nc = len(t), len(c)
    mt, mc = t.mean(), c.mean()
    st, sc = t.std(ddof=1), c.std(ddof=1)
    multiplier = 100 if outcome.method == "binary" else 1
    bt, bc = (sample[outcome.numerator] for sample in draws)
    if outcome.method == "ratio":
        dt, dc = (arm[outcome.denominator].to_numpy(dtype=float) for arm in arms)
        mt, mc = (mt / dt.mean() if dt.sum() else np.nan, mc / dc.mean() if dc.sum() else np.nan)
        bt, bc = (divide(numer, sample[outcome.denominator]) for numer, sample in zip((bt, bc), draws))
        # Each observation is a customer influence value, with paired numerator and denominator.
        st, sc = (
            ((y - ratio * x) / x.mean()).std(ddof=1) if x.sum() else np.nan
            for y, x, ratio in ((t, dt, mt), (c, dc, mc))
        )
        se = np.sqrt(st**2 / nt + sc**2 / nc)
        z = (mt - mc) / se if se > 0 else np.nan
        p = 2 * stats.norm.sf(abs(z)) if np.isfinite(z) else np.nan
        method = "Customer influence-function z-test / percentile cluster bootstrap"
        st, sc = np.nan, np.nan
    elif outcome.method == "binary":
        counts, sizes = [int(t.sum()), int(c.sum())], [nt, nc]
        _, p = proportions_ztest(counts, sizes) if 0 < sum(counts) < nt + nc else (0, 1)
        low, high = confint_proportions_2indep(counts[0], nt, counts[1], nc, method="newcomb", alpha=ALPHA)
        se = np.sqrt(mt * (1 - mt) / nt + mc * (1 - mc) / nc)
        method = "Two-proportion z-test / Newcombe"
    else:
        well = stats.ttest_ind(t, c, equal_var=False)
        low, high = well.confidence_interval(confidence_level=1 - ALPHA)
        se = np.sqrt(st**2 / nt + sc**2 / nc)
        p = well.pvalue
        method = "Welch t-test / Welch t interval"

    boot_low, boot_high, boot_valid = percentile_interval((bt - bc) * multiplier)
    if outcome.method == "ratio":
        low, high = boot_low, boot_high

    lift = relative_lift(mt, mc, outcome.margin)
    lift_low, lift_high, lift_valid = np.nan, np.nan, 0
    if np.isfinite(lift):
        bootstrap_lift = 100 * divide(bt - bc, bc)
        if outcome.margin:
            bootstrap_lift = np.where(bt > 0, bootstrap_lift, np.nan)
        lift_low, lift_high, lift_valid = percentile_interval(bootstrap_lift)

    return dict(
        outcome_id=outcome.key, outcome=outcome.label, unit=outcome.unit, method=method,
        treatment_n=nt, control_n=nc, treatment=mt * multiplier, control=mc * multiplier,
        treatment_sd=st * multiplier, control_sd=sc * multiplier,
        effect=(mt - mc) * multiplier, relative_lift_pct=lift, standard_error=se * multiplier,
        ci_low=low * multiplier, ci_high=high * multiplier,
        bootstrap_ci_low=boot_low, bootstrap_ci_high=boot_high, bootstrap_valid_replicates=boot_valid,
        lift_bootstrap_ci_low_pct=lift_low, lift_bootstrap_ci_high_pct=lift_high,
        lift_bootstrap_valid_replicates=lift_valid, p_value=p,
    )


def sensitivity_models(users: pd.DataFrame, outcomes: dict) -> list[dict]:
    numeric_names = list(COVARIATES[:-1])
    baseline = users[numeric_names].astype(float)
    city = pd.get_dummies(users[COVARIATES[-1]], prefix="city", drop_first=True, dtype=float)
    baseline = pd.concat([baseline, city], axis=1)
    centered = baseline - baseline.mean()
    treatment = users["treatment_indicator"].astype(float)
    interactions = centered.mul(treatment, axis=0).add_prefix("treatment_x_")
    design = sm.add_constant(pd.concat([treatment.rename("treatment"), centered, interactions], axis=1))
    expected = {"const", "treatment", *numeric_names,
                *("city_" + name for name in sorted(users["city"].unique())[1:])}
    expected |= {"treatment_x_" + name for name in expected - {"const", "treatment"}}
    if set(design.columns) != expected:
        raise ValueError("Adjusted model contains unexpected covariates")

    records = []
    for outcome in PRIMARY + tuple(o for o in SECONDARY if o.key in {"conversion", "total_variable_cm"}):
        unadjusted = outcomes[outcome.key]
        scale = 100 if outcome.method == "binary" else 1
        model = sm.OLS(users[outcome.numerator].astype(float), design, missing="raise").fit(cov_type="HC3", use_t=False)
        if model.nobs != len(users):
            raise ValueError("Adjusted model dropped assigned customers")
        adjusted = model.params["treatment"] * scale
        low, high = model.conf_int(alpha=ALPHA).loc["treatment"] * scale
        p = model.pvalues["treatment"]
        records.append(dict(
            outcome_id=outcome.key, outcome=outcome.label, unit=outcome.unit, n=int(model.nobs),
            unadjusted_effect=unadjusted["effect"], unadjusted_ci_low=unadjusted["ci_low"],
            unadjusted_ci_high=unadjusted["ci_high"], unadjusted_p_value=unadjusted["p_value"],
            adjusted_effect=adjusted, adjusted_ci_low=low, adjusted_ci_high=high, adjusted_p_value=p,
            effect_change=adjusted - unadjusted["effect"],
            same_direction_and_nominal_decision=(
                np.sign(adjusted) == np.sign(unadjusted["effect"]) and (p < ALPHA) == (unadjusted["p_value"] < ALPHA)
            ),
            model="HC3 LPM with centered interactions" if scale == 100 else "HC3 OLS with centered interactions",
        ))
    return records

def verify_estimates(connection, users, outcomes, finance, sensitivity) -> list[str]:
    checks = []

    def verify(label, condition):
        if not condition:
            raise ValueError(f"Treatment-effect validation failed: {label}")
        checks.append(label)

    assignments = connection.execute("""
        SELECT customer_id, experiment_group FROM clean.experiment_assignment ORDER BY customer_id
    """).fetchall()
    verify("All assignments appear exactly once, including zero-order users",
           users["customer_id"].is_unique
           and list(users[["customer_id", "experiment_group"]].itertuples(index=False, name=None)) == assignments
           and set(users["experiment_group"]) == set(GROUPS)
           and (users["treatment_indicator"] == users["experiment_group"].eq(GROUPS[0])).all())

    q12 = execute_answers(connection, {12: load_queries()[12]})[12]
    primary = outcomes["night_orders"]
    verify("Night order numerator, population, exact rate and lift reconcile to official Q12",
           all(values["night_orders"] == users.loc[users.experiment_group == group, "night_order_count"].sum()
               and values["assigned_users"] == primary[f"{role}_n"]
               and values["night_orders"] / values["assigned_users"] == primary[role]
               and values["orders_per_assigned_user"] == primary[role]
               for role, group, values in zip(("treatment", "control"), GROUPS, q12))
           and np.isclose(q12[0]["lift_pct"], primary["relative_lift_pct"], atol=1e-12, rtol=0))

    cursor = connection.execute("""
        SELECT a.experiment_group, count(DISTINCT o.customer_id) FILTER (WHERE o.is_night) AS converters,
            count(*) FILTER (WHERE o.is_night) AS night_orders, sum(gmv) FILTER (WHERE o.is_night) AS night_gmv,
            sum(merchandise_margin) FILTER (WHERE o.is_night) AS night_merchandise_margin,
            sum(delivery_fee) FILTER (WHERE o.is_night) AS night_delivery_fees,
            sum(net_revenue) FILTER (WHERE o.is_night) AS night_net_revenue,
            sum(rider_cost) FILTER (WHERE o.is_night) AS night_rider_cost,
            sum(packaging_cost) FILTER (WHERE o.is_night) AS night_packaging_cost,
            sum(variable_cm) FILTER (WHERE o.is_night) AS night_variable_cm,
            sum(allocated_store_cost) FILTER (WHERE o.is_night) AS night_allocated_store_cost,
            sum(contribution_margin) FILTER (WHERE o.is_night) AS night_allocated_final_cm,
            sum(variable_cm) FILTER (WHERE NOT o.is_night) AS post_day_variable_cm,
            sum(variable_cm) AS post_total_variable_cm
        FROM analytics.order_economics o JOIN clean.experiment_assignment a USING (customer_id)
        WHERE is_post_launch GROUP BY a.experiment_group
    """)
    sql_columns = [column[0] for column in cursor.description[1:]]
    sql = {row[0]: dict(zip(sql_columns, row[1:])) for row in cursor.fetchall()}
    repeat_counts = dict(connection.execute("""
        SELECT a.experiment_group, count(*)
        FROM (
            SELECT customer_id FROM clean.orders WHERE is_post_launch AND is_night
            GROUP BY customer_id HAVING count(*) >= 2
        ) repeats JOIN clean.experiment_assignment a USING (customer_id)
        GROUP BY a.experiment_group
    """).fetchall())

    for role, group in zip(("treatment", "control"), GROUPS):
        arm = users.loc[users.experiment_group == group]
        values = sql[group]
        verify(f"{group} conversion and repeat reconcile to the underlying delivery counts",
               int(arm.night_conversion_flag.sum()) == values["converters"]
               and int(arm.night_repeat_flag.sum()) == repeat_counts.get(group, 0))
        verify(f"{group} ratio estimates match direct SQL sums",
               all(np.isclose(outcomes[key][role], float(expected), rtol=1e-12)
                   for key, expected in (
                       ("aov", values["night_gmv"] / values["night_orders"]),
                       ("converter_frequency", values["night_orders"] / values["converters"]),
                       ("night_variable_per_order", values["night_variable_cm"] / values["night_orders"]),
                       ("night_allocated_per_order", values["night_allocated_final_cm"] / values["night_orders"]),
                   )))
        verify(f"{group} financial totals reconcile to independent Phase 4 order aggregation",
               all(np.isclose(arm[field].sum(), float(value), rtol=1e-12, atol=1e-7)
                   for field, value in values.items() if field in arm.columns))

    effects = {row["outcome_id"]: row["effect"] for row in finance}
    verify("Incremental financial components reconcile at customer, arm and rollout scales",
           np.isclose(effects["night_variable_cm"],
                      effects["merchandise_margin"] + effects["delivery_fee_revenue"]
                      - effects["rider_cost"] - effects["packaging_cost"], atol=1e-10)
           and np.isclose(effects["total_variable_cm"],
                          effects["night_variable_cm"] + effects["day_variable_cm"], atol=1e-10)
           and all(np.isclose(row[f"{prefix}_{field}"], row[field] * population)
                   for row in finance for field in ("effect", "ci_low", "ci_high")
                   for prefix, population in (("observed_treatment", row["treatment_n"]),
                                               ("hypothetical_rollout", len(users)))))
    conversion, frequency = outcomes["conversion"], outcomes["converter_frequency"]
    verify("Converter frequency and conversion multiply to the assigned-user order rates",
           all(np.isclose(conversion[role] / 100 * frequency[role], primary[role], rtol=1e-12)
               for role in ("treatment", "control")))

    result_rows = [*outcomes.values(), *finance]
    verify("All reported confidence intervals have finite ordered bounds",
           all(np.isfinite(row["ci_low"]) and row["ci_low"] <= row["ci_high"] < np.inf
               and np.isfinite(row["bootstrap_ci_low"]) and row["bootstrap_ci_low"] <= row["bootstrap_ci_high"] < np.inf
               and (not np.isfinite(row["relative_lift_pct"])
                    or row["lift_bootstrap_ci_low_pct"] <= row["lift_bootstrap_ci_high_pct"] < np.inf)
               for row in result_rows)
           and all(np.isfinite(row["adjusted_ci_low"]) and row["adjusted_ci_low"] <= row["adjusted_ci_high"] < np.inf
                   for row in sensitivity))
    verify("All reported p-values are within zero and one",
           all(0 <= row["p_value"] <= 1 for row in result_rows)
           and all(0 <= row["adjusted_p_value"] <= 1 for row in sensitivity))

    # Independently check sorted families against the cumulative Holm and BH formulas.
    for family, specs in (("Holm", PRIMARY), ("Benjamini-Hochberg", SECONDARY)):
        ranked = sorted((outcomes[o.key] for o in specs), key=lambda row: row["p_value"])
        raw_p = np.array([row["p_value"] for row in ranked])
        m = len(raw_p)
        expected = (
            np.maximum.accumulate(raw_p * np.arange(m, 0, -1)) if family == "Holm"
            else np.minimum.accumulate((raw_p * m / np.arange(1, m + 1))[::-1])[::-1]
        )
        verify(f"{family} p-values match independent adjustment",
               np.allclose([row["multiplicity_p_value"] for row in ranked], np.minimum(expected, 1),
                           rtol=1e-12, atol=0))
    verify("All sensitivity fits include every assigned customer and use only allowlisted baseline covariates",
           all(row["n"] == len(users) for row in sensitivity))
    return checks


def analyze(users: pd.DataFrame):
    arms = [users.loc[users.experiment_group == group] for group in GROUPS]
    specs = PRIMARY + SECONDARY + FINANCIAL_COMPONENTS
    fields = sorted({field for outcome in specs for field in (outcome.numerator, outcome.denominator) if field})
    if any(len(arm) < 2 for arm in arms) or not np.isfinite(users[fields].to_numpy(dtype=float)).all():
        raise ValueError("Incomplete outcome data or insufficient customers")
    seeds = np.random.SeedSequence(SEED).spawn(len(arms))
    draws = [bootstrap_means(arm, fields, np.random.default_rng(seed)) for arm, seed in zip(arms, seeds)]

    outcomes = {}
    for family, family_specs, adjustment in (("primary", PRIMARY, "holm"), ("secondary", SECONDARY, "fdr_bh")):
        rows = [estimate(outcome, arms, draws) for outcome in family_specs]
        pvalues = np.array([row["p_value"] for row in rows])
        if not np.isfinite(pvalues).all():
            raise ValueError(f"Undefined {family} p-value")
        corrected = multipletests(pvalues, alpha=ALPHA, method=adjustment)[1]
        for row, p in zip(rows, corrected):
            row.update(family=family, multiplicity_method=adjustment, multiplicity_p_value=p)
            outcomes[row["outcome_id"]] = row

    finance = []
    for outcome in FINANCIAL_COMPONENTS:
        row = estimate(outcome, arms, draws)
        row["family"] = "financial_decomposition"
        for prefix, population in (("observed_treatment", len(arms[0])), ("hypothetical_rollout", len(users))):
            row[f"{prefix}_population"] = population
            for key in ("effect", "ci_low", "ci_high"):
                row[f"{prefix}_{key}"] = row[key] * population
        finance.append(row)
    return outcomes, finance, sensitivity_models(users, outcomes)


def render_report(outcomes, finance, sensitivity, checks) -> str:
    def fmt(value, places=3):
        if value is None or not np.isfinite(value):
            return "—"
        return f"{value:,.{places}f}"

    def p(value):
        if value == 0:
            return "<1e-300"
        return f"{value:.4g}" if np.isfinite(value) else "—"

    def interval(low, high, places=3):
        return f"[{fmt(low, places)}, {fmt(high, places)}]" if np.isfinite(low) and np.isfinite(high) else "—"

    def fmt_lift(row):
        lift = row["relative_lift_pct"]
        return f"{lift:+.3f}%" if np.isfinite(lift) else "—"

    orders, cm = (outcomes[outcome.key] for outcome in PRIMARY)
    primary_rows, secondary_rows = ([row for row in outcomes.values() if row["family"] == family]
                                    for family in ("primary", "secondary"))
    conversion, frequency = outcomes["conversion"], outcomes["converter_frequency"]
    conversion_component = conversion["effect"] / 100 * (frequency["treatment"] + frequency["control"]) / 2
    frequency_component = frequency["effect"] * (conversion["treatment"] + conversion["control"]) / 200
    total = finance[-1]
    stable_models = sum(r["same_direction_and_nominal_decision"] for r in sensitivity)
    return "\n\n".join([
        "# Zippto Night Owl treatment effects",
        "## Executive summary",
        f"Assignment to free delivery changed night orders by **{fmt(orders['effect'], 6)} per assigned user** "
        f"({fmt_lift(orders)}). Night variable contribution changed by **INR {fmt(cm['effect'], 2)} per assigned user** "
        f"({fmt_lift(cm)}). Holm-adjusted p-values were {p(orders['multiplicity_p_value'])} and "
        f"{p(cm['multiplicity_p_value'])}, respectively.",
        f"Across night and daytime deliveries, variable contribution changed by INR {fmt(total['effect'], 2)} "
        f"per assigned user (95% CI {interval(total['ci_low'], total['ci_high'], 2)}).",
        "## Estimands and methods",
        f"Intention-to-treat compares `free_delivery` ({orders['treatment_n']:,} customers) with "
        f"`control` ({orders['control_n']:,} customers). The customer is the independent randomization unit. "
        "Every assigned customer contributes, including those with zero night orders. All contrasts are treatment minus control. "
        "Tests are two sided at α = 0.05. This analysis plan was chosen after initial descriptive results were observed.",
        "Welch's t-test and t interval are used for customer-level means. Binary outcomes use a two-proportion z-test "
        "and Newcombe intervals, with levels in percent and differences in percentage points. Ratio outcomes pool the "
        "customer numerators and denominators within each arm. Their p-values use the customer-level influence-function "
        "normal approximation, and their intervals use the bootstrap. The two primary p-values use Holm; the 14 exploratory "
        "secondary p-values use Benjamini–Hochberg. Confidence intervals are pointwise.",
        f"The percentile bootstrap uses {REPLICATES:,} replicates, seed {SEED}, and batches of {BATCH}. Each arm is resampled "
        "independently at its original customer count. A customer's outcome fields remain paired. Each replicate recalculates "
        "ratios from its own sums. Undefined ratios from zero denominators are excluded. Relative lift is omitted when the "
        "control mean is nonpositive or a margin crosses zero. Valid replicate counts are in the CSV.",
        "## Primary outcomes",
        markdown_table(["Outcome", "Unit", "Treatment n", "Treatment mean (SD)", "Control n", "Control mean (SD)",
                        "Effect", "SE", "Welch 95% CI", "Bootstrap 95% CI", "Lift", "Lift bootstrap 95% CI (%)",
                        "Raw p", "Holm p"], [
            (r["outcome"], r["unit"], f"{r['treatment_n']:,}", f"{fmt(r['treatment'], 6)} ({fmt(r['treatment_sd'])})",
             f"{r['control_n']:,}", f"{fmt(r['control'], 6)} ({fmt(r['control_sd'])})", fmt(r["effect"], 6),
             fmt(r["standard_error"], 6), interval(r["ci_low"], r["ci_high"], 6),
             interval(r["bootstrap_ci_low"], r["bootstrap_ci_high"], 6), fmt_lift(r),
             interval(r["lift_bootstrap_ci_low_pct"], r["lift_bootstrap_ci_high_pct"]),
             p(r["p_value"]), p(r["multiplicity_p_value"])) for r in primary_rows
        ]),
        "## Exploratory secondary outcomes",
        markdown_table(["Outcome", "Effect unit", "Treatment", "Control", "Effect", "95% CI", "Lift", "Raw p", "BH p"], [
            (r["outcome"], r["unit"], fmt(r["treatment"]), fmt(r["control"]), fmt(r["effect"]),
             interval(r["ci_low"], r["ci_high"]), fmt_lift(r), p(r["p_value"]), p(r["multiplicity_p_value"]))
            for r in secondary_rows
        ]),
        "## Conversion and frequency",
        f"Night orders per assigned user equal the conversion rate multiplied by orders per converter. A symmetric "
        f"decomposition attributes {fmt(conversion_component, 6)} orders per user to the conversion gap and "
        f"{fmt(frequency_component, 6)} to the frequency gap. These add to {fmt(orders['effect'], 6)}.",
        "Conversion is measured over everyone assigned. Converter frequency conditions on a post-treatment event, "
        "so the groups may contain different kinds of customers. AOV is total night GMV divided by total night orders. "
        "Assignment may change which baskets are observed. The comparison describes the arms' order mixes. "
        "Individual basket-size changes would require a different estimand.",
        "## Financial impact decomposition",
        "Night variable contribution equals merchandise margin plus delivery fees less rider and packaging costs. "
        "Total variable contribution adds daytime variable contribution. Cost rows are expense changes, so increases "
        "are subtracted in the reconciliation.",
        markdown_table(["Component", "Treatment INR/user", "Control INR/user", "Effect INR/user", "95% CI INR/user",
                        "Observed treatment INR (95% CI)", "Hypothetical rollout INR (95% CI)"], [
            (r["outcome"], fmt(r["treatment"], 2), fmt(r["control"], 2), fmt(r["effect"], 2),
             interval(r["ci_low"], r["ci_high"], 2),
             f"{fmt(r['observed_treatment_effect'], 2)} {interval(r['observed_treatment_ci_low'], r['observed_treatment_ci_high'], 2)}",
             f"{fmt(r['hypothetical_rollout_effect'], 2)} {interval(r['hypothetical_rollout_ci_low'], r['hypothetical_rollout_ci_high'], 2)}")
            for r in finance
        ]),
        "The observed treatment-population estimate scales the difference and interval by the treatment count. "
        "The rollout scales both by the full assignment count versus universal control. This extrapolation assumes "
        "stable effects, no capacity changes, no interference, and unchanged fixed operating costs. Official allocated "
        "contribution assigns shared occupied-night fixed costs to deliveries; incremental variable contribution leaves "
        "the fixed schedule unchanged. Idle store-night charges remain outside arm allocations.",
        "## Covariate-adjusted sensitivity",
        "Regression uses HC3 standard errors and treatment interacted with centered pre-launch order count, GMV, "
        "prior activity, tenure, and city indicators. The treatment coefficient averages the fitted contrast at the "
        "pooled baseline means. The conversion model is a linear probability model, interpreted in percentage points. "
        "No post-treatment covariates enter the model. The table compares nominal p-values.",
        markdown_table(["Outcome", "Unit", "Unadjusted effect (95% CI)", "Unadjusted p",
                        "Adjusted effect (95% CI)", "Adjusted p", "Same direction and nominal decision"], [
            (r["outcome"], r["unit"],
             f"{fmt(r['unadjusted_effect'])} {interval(r['unadjusted_ci_low'], r['unadjusted_ci_high'])}",
             p(r["unadjusted_p_value"]),
             f"{fmt(r['adjusted_effect'])} {interval(r['adjusted_ci_low'], r['adjusted_ci_high'])}",
             p(r["adjusted_p_value"]), "Yes" if r["same_direction_and_nominal_decision"] else "No")
            for r in sensitivity
        ]),
        f"Adjustment preserved the direction and nominal significance decision in {stable_models} of "
        f"{len(sensitivity)} models. The sensitivity CSV includes the exact change in each estimate.",
        "## Practical interpretation and limitations",
        f"The night order change corresponds to {fmt(100 * orders['effect'], 2)} orders per 100 assigned customers. "
        f"The corresponding night variable contribution change is INR {fmt(100 * cm['effect'], 2)} per 100 assigned "
        "customers. Statistical significance describes sampling uncertainty. Fee revenue, incremental volumes and "
        "capacity determine whether the change is commercially worthwhile.",
        "The experiment measures assignment to free delivery within the existing midnight operation. "
        "The launch decision, longer-run behavior, capacity effects and customer exposure without an order are outside "
        "the observed comparisons. Multiple exploratory outcomes and the post-descriptive analysis plan limit confirmatory claims.",
        "## Validation",
        markdown_table(["Check", "Result"], [(label, "PASS") for label in checks]),
        "Aggregate CSV outputs retain unrounded values. A dash denotes an undefined or inapplicable value. "
        "A CSV p-value of zero reflects floating-point underflow and is displayed as <1e-300 here.",
    ]) + "\n"


def main() -> None:
    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        users = connection.execute("""
            SELECT *, night_net_revenue - night_delivery_fees AS night_merchandise_margin
            FROM analytics.experiment_users ORDER BY customer_id
        """).fetchdf()
        outcomes, finance, sensitivity = analyze(users)
        checks = verify_estimates(connection, users, outcomes, finance, sensitivity)

    reports = PROJECT_ROOT / "reports"
    report = render_report(outcomes, finance, sensitivity, checks)
    (reports / "treatment_effects.md").write_text(report, encoding="utf-8")
    pd.DataFrame([*outcomes.values(), *finance]).to_csv(
        reports / "treatment_effects.csv", index=False, lineterminator="\n"
    )
    pd.DataFrame(sensitivity).to_csv(reports / "experiment_sensitivity.csv", index=False, lineterminator="\n")
    print(f"Wrote {len(outcomes)} treatment outcomes with {len(checks)} passing validation checks.")


if __name__ == "__main__":
    main()
