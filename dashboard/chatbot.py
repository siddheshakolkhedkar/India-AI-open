"""Grounded 'Ask the Data' backend for Zippto Night Owl."""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import time
from typing import Callable

import pandas as pd
import streamlit as st

from dashboard.components import compact_rupee, indian, percent_value, percentage, pvalue, rupee
from dashboard.metrics import Filters
from dashboard.public_data import CUSTOMER_BOUNDARIES

try:
    from google import genai
except ImportError:
    genai = None

DEFAULT_MODEL = "gemini-helium"
MAX_QUESTION_CHARS = 400
MAX_REQUESTS_PER_SESSION = 20
MIN_SECONDS_BETWEEN_REQUESTS = 1.2

CITIES = ("Bengaluru", "Mumbai", "Gurugram", "Hyderabad")
CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bom": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

SUGGESTED_QUESTIONS = [
    "Why is night delivery unprofitable?",
    "Did the free delivery experiment pay off?",
    "Which city has the lowest night contribution?",
    "Will forecasted night demand reach break-even?",
]

SYSTEM_INSTRUCTION = (
    "You are Ask Zippto, an analytical assistant for the Zippto Night Owl dashboard. "
    "Answer concisely in 2–4 sentences using ONLY the validated figures and analysis scope provided. "
    "Never invent, estimate, or alter any number. Always state the analysis scope."
)


@dataclass(frozen=True)
class GroundedResult:
    answer: str
    scope: str
    figures: dict[str, str]
    supported: bool = True


def _secret_or_env(name: str, default: str = "") -> str:
    val = os.environ.get(name, "")
    if val:
        return val.strip()
    try:
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return default


def _parse_filters(text: str, operations: pd.DataFrame) -> tuple[Filters, str]:
    lower = text.lower()
    first_week = int(operations.week_number.min())
    last_week = int(operations.week_number.max())
    launch_week = int(operations.loc[operations.is_post_launch, "week_number"].min())

    matched_cities = tuple(dict.fromkeys(
        canonical for alias, canonical in CITY_ALIASES.items()
        if re.search(rf"\b{re.escape(alias)}\b", lower)
    ))
    cities = matched_cities or None

    # Time band
    has_night = bool(re.search(r"\b(night|midnight|overnight|00:00|04:00)\b", lower))
    has_day = bool(re.search(r"\b(day|daytime)\b", lower))
    if has_night and not has_day:
        time_bands = ("Night",)
    elif has_day and not has_night:
        time_bands = ("Day",)
    else:
        time_bands = None

    # Experiment group
    has_free = bool(re.search(r"\b(free delivery|waiver|treatment)\b", lower))
    has_ctrl = bool(re.search(r"\bcontrol\b", lower))
    if has_free and not has_ctrl:
        exp_groups = ("free_delivery",)
    elif has_ctrl and not has_free:
        exp_groups = ("control",)
    else:
        exp_groups = None

    # Week range
    week_match = re.search(r"\bweeks?\s*(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\b", lower)
    single_week = re.search(r"\bweek\s*(\d{1,2})\b", lower)
    if week_match:
        w1, w2 = int(week_match.group(1)), int(week_match.group(2))
        w_start, w_end = max(first_week, min(w1, w2)), min(last_week, max(w1, w2))
        weeks = tuple(range(w_start, w_end + 1))
        week_label = f"Weeks {w_start}–{w_end}"
    elif single_week:
        w = max(first_week, min(last_week, int(single_week.group(1))))
        weeks = (w,)
        week_label = f"Week {w}"
    elif re.search(r"\b(pre[- ]?launch|before launch)\b", lower):
        weeks = tuple(range(first_week, launch_week))
        week_label = f"Pre-launch (Weeks {first_week}–{launch_week - 1})"
    elif re.search(r"\b(all 16|full dataset|overall dataset|all weeks|entire dataset)\b", lower):
        weeks = tuple(range(first_week, last_week + 1))
        week_label = f"All {last_week} weeks (Weeks {first_week}–{last_week})"
    else:
        weeks = tuple(range(launch_week, last_week + 1))
        week_label = f"Post-launch (Weeks {launch_week}–{last_week})"

    city_label = ", ".join(cities) if cities else "All cities"
    band_label = time_bands[0] if time_bands else "All IST hours"
    group_label = (
        "Free delivery" if exp_groups == ("free_delivery",)
        else ("Control" if exp_groups == ("control",) else "All groups")
    )
    scope = f"{week_label} · {city_label} · {band_label} · {group_label}"
    filters = Filters(cities=cities, weeks=weeks, time_bands=time_bands, experiment_groups=exp_groups)
    return filters, scope


def _format_grounded(result: GroundedResult) -> str:
    return f"{result.answer}\n\n**Scope:** {result.scope}"


def answer_question_deterministic(
    question: str,
    data: Callable[[str], pd.DataFrame],
    summarize: Callable[[Filters, bool], dict],
) -> GroundedResult:
    """Resolve supported analytical questions strictly from validated exports and metrics."""
    q = question.strip()
    lower = q.lower()

    # Guard against unsupported PII / raw SQL / off-topic requests
    if re.search(r"\b(store_id|store id|customer_id|customer id|phone|email|address|password|sql injection|drop table)\b|select\s+\*", lower):
        return GroundedResult(
            answer=(
                "I cannot access store-level identifiers, individual customer records, or execute arbitrary SQL. "
                "I can answer questions on aggregate orders, GMV, unit economics, cities, the free-delivery "
                "experiment, retention cohorts, and four-week demand forecasts."
            ),
            scope="Public aggregate boundary",
            figures={},
            supported=False,
        )

    operations = data("operations.parquet")
    filters, scope = _parse_filters(q, operations)

    # 1. Demand Forecast & Break-Even
    if re.search(r"\b(forecast(?:ed|ing)?|predict(?:ed|ion)?|projection|projected|wape|holdout|shortfall|break[- ]?even)\b", lower):
        weekly = data("weekly_forecast.csv").sort_values("forecast_week")
        scores = data("forecast_model_comparison.csv").sort_values(["selection_rank", "horizon_days"])
        overall_be = data("break_even.parquet").loc[lambda r: r.scope.eq("Overall")].iloc[0]

        if re.search(r"\bbreak[- ]?even\b", lower) and not re.search(r"\b(forecast(?:ed|ing)?|predict(?:ed|ion)?|projection|projected|wape)\b", lower):
            be_model = data("break_even.parquet")
            if filters.cities and len(filters.cities) == 1:
                city = filters.cities[0]
                row = be_model.loc[be_model["scope"].eq("City") & be_model["city"].eq(city)].iloc[0]
                be_scope = f"Fixed scope · Post-launch nights · {city}"
            else:
                row = overall_be
                be_scope = "Fixed scope · Post-launch nights · All cities"
            return GroundedResult(
                answer=(
                    f"Observed demand is **{indian(row.current_orders_per_store_night, 2)}** orders per enabled "
                    f"store-night versus a break-even requirement of **{indian(row.break_even_orders_per_store_night, 2)}** "
                    f"orders/store-night, requiring **+{percent_value(row.demand_growth_pct_required, 2)}** demand growth."
                ),
                scope=be_scope,
                figures={
                    "Observed orders/store-night": indian(row.current_orders_per_store_night, 2),
                    "Break-even orders/store-night": indian(row.break_even_orders_per_store_night, 2),
                    "Demand growth required": f"+{percent_value(row.demand_growth_pct_required, 2)}",
                },
            )

        orders = weekly.forecast_orders.sum()
        contrib = weekly.projected_final_contribution_inr.sum()
        gap = weekly.order_gap_to_break_even.sum()
        store_nights = weekly.enabled_store_nights.sum()
        rate = orders / store_nights
        be_rate = weekly.break_even_orders.sum() / store_nights
        winner = scores.loc[scores.selected].iloc[0]
        return GroundedResult(
            answer=(
                f"Four-week projected night demand is **{indian(orders, 1)}** orders (**{indian(rate, 2)}** per "
                f"store-night) against a **{indian(be_rate, 2)}** break-even threshold, leaving a shortfall of "
                f"**{indian(abs(gap), 1)}** orders and projected final contribution of **{rupee(contrib, 2)}**. "
                f"**{winner.label}** had the lowest selection WAPE (**{winner.selection_wape_pct:.2f}%**)."
            ),
            scope="Fixed scope · 4 forecast weeks · All cities & groups · Night (IST)",
            figures={
                "Projected orders": indian(orders, 1),
                "Projected final contribution": rupee(contrib, 2),
                "Order shortfall to break-even": indian(abs(gap), 1),
                "Orders / store-night": indian(rate, 2),
                "Break-even / store-night": indian(be_rate, 2),
                "Selected model WAPE": f"{winner.selection_wape_pct:.2f}% ({winner.label})",
            },
        )

    # 2. Free Delivery Experiment & Novelty
    if re.search(r"\b(experiment|free delivery|waiver|treatment|control|lift|novelty|balance|smd|p[- ]?value)\b", lower):
        effects = data("treatment_effects.csv")
        primary = effects.loc[effects.family.eq("primary")].set_index("outcome_id")
        orders_eff = primary.loc["night_orders"]
        cm_eff = primary.loc["night_variable_cm"]
        novelty = data("novelty_tests.csv")
        decay = novelty.loc[novelty["test"].eq("late_minus_early") & novelty["outcome_id"].eq("night_orders")].iloc[0]
        return GroundedResult(
            answer=(
                f"Free delivery lifted night orders per assigned user by **+{percent_value(orders_eff.relative_lift_pct, 2)}** "
                f"({indian(orders_eff.treatment, 4)} vs {indian(orders_eff.control, 4)} in control, Holm p={pvalue(orders_eff.multiplicity_p_value)}), "
                f"but reduced night variable contribution by **{rupee(abs(cm_eff.effect), 2)}** per user "
                f"(95% CI {rupee(cm_eff.ci_low, 2)} to {rupee(cm_eff.ci_high, 2)}). "
                f"The weekly order effect decayed by **{indian(decay.effect, 4)}** from weeks 1–2 to weeks 7–8."
            ),
            scope="Fixed scope · Full 8-week post-launch experiment · Intent to treat (42,000 assigned users)",
            figures={
                "Night order lift": f"+{percent_value(orders_eff.relative_lift_pct, 2)}",
                "Night variable CM effect": rupee(cm_eff.effect, 2),
                "95% CI (CM effect)": f"{rupee(cm_eff.ci_low, 2)} to {rupee(cm_eff.ci_high, 2)}",
                "Late minus early order effect": indian(decay.effect, 4),
            },
        )

    # 3. Retention, Cohorts & Daytime Cannibalization
    if re.search(r"\b(retention|cohort|repeat|cannibal|daytime behaviour|daytime behavior|customers?)\b", lower):
        if re.search(r"\b(cannibal|daytime behaviour|daytime behavior)\b", lower):
            day_df = data("daytime_behaviour.csv")
            adj = day_df.loc[day_df.section.eq("baseline_adjusted") & day_df.metric.eq("day_orders")].iloc[0]
            return GroundedResult(
                answer=(
                    f"Evidence of daytime cannibalization is inconclusive: the baseline-adjusted difference in daytime "
                    f"order changes between night adopters and non-adopters was **{indian(adj.estimate, 3)}** orders "
                    f"per customer (95% CI {indian(adj.ci_low, 3)} to {indian(adj.ci_high, 3)})."
                ),
                scope="Fixed scope · All assigned customers & cities · 8 weeks pre/post launch",
                figures={
                    "Adjusted day orders gap": indian(adj.estimate, 3),
                    "95% CI": f"{indian(adj.ci_low, 3)} to {indian(adj.ci_high, 3)}",
                },
            )

        m = summarize(filters, True)
        if m["distinct_customers"] is None:
            return GroundedResult(
                answer=(
                    f"Exact customer counts and repeat rate are unavailable for {scope} because public customer "
                    f"counts are only released on aligned 4-week block boundaries (start week 1, 5, 9, or 13; "
                    f"end week 4, 8, 12, or 16)."
                ),
                scope=scope,
                figures={"Delivered orders": indian(m["delivered_orders"])},
            )
        return GroundedResult(
            answer=(
                f"In this selection, there were **{indian(m['distinct_customers'])}** distinct customers, "
                f"with **{indian(m['repeat_customers'])}** repeat customers (2+ deliveries), giving a repeat "
                f"rate of **{percentage(m['repeat_rate'])}**."
            ),
            scope=scope,
            figures={
                "Distinct customers": indian(m["distinct_customers"]),
                "Repeat customers": indian(m["repeat_customers"]),
                "Repeat rate": percentage(m["repeat_rate"]),
            },
        )

    # 4. City Comparison / Ranking
    if re.search(r"\b(cities|city|rank|ranking|lowest|highest|worst|best|compare)\b", lower) and not filters.cities:
        city_rows = []
        for city in CITIES:
            cm_filters = Filters(
                cities=(city,),
                weeks=filters.weeks,
                time_bands=filters.time_bands,
                experiment_groups=filters.experiment_groups,
            )
            cm_rows = summarize(cm_filters, False)
            city_rows.append((city, cm_rows))
        by_cm_order = sorted(city_rows, key=lambda r: r[1]["contribution_per_order"])
        by_net_gmv = sorted(city_rows, key=lambda r: r[1]["net_gmv"], reverse=True)
        lowest_city, lowest_m = by_cm_order[0]
        top_city, top_m = by_net_gmv[0]
        summary_list = "; ".join(
            f"{c}: {rupee(m['contribution_per_order'], 2)}/order (Net GMV {compact_rupee(m['net_gmv'])})"
            for c, m in by_cm_order
        )
        return GroundedResult(
            answer=(
                f"**{lowest_city}** has the lowest contribution per order at **{rupee(lowest_m['contribution_per_order'], 2)}** "
                f"(total {rupee(lowest_m['final_contribution'], 2)}), while **{top_city}** leads in Net GMV at "
                f"**{rupee(top_m['net_gmv'], 2)}**. Breakdown: {summary_list}."
            ),
            scope=scope,
            figures={c: f"{rupee(m['contribution_per_order'], 2)} / order" for c, m in by_cm_order},
        )

    # 5. General / Profitability / Orders / GMV / On-time / Refunds
    if re.search(
        r"\b(orders?|deliver(?:y|ies)|gmv|revenue|profit(?:ability|able)?|unprofitable|contributions?|margins?|costs?|aov|on[- ]?time|punctual|refunds?|night|day|bengaluru|bangalore|mumbai|gurugram|gurgaon|hyderabad|zippto)\b",
        lower,
    ):
        m = summarize(filters, False)
        # Special helpful comparison when asking why night delivery is unprofitable
        if re.search(r"\b(why|unprofitable|lose|loss|cover costs)\b", lower) and filters.time_bands in (None, ("Night",)):
            night_m = summarize(
                Filters(cities=filters.cities, weeks=filters.weeks, time_bands=("Night",), experiment_groups=filters.experiment_groups),
                False,
            )
            day_m = summarize(
                Filters(cities=filters.cities, weeks=filters.weeks, time_bands=("Day",), experiment_groups=filters.experiment_groups),
                False,
            )
            return GroundedResult(
                answer=(
                    f"Night delivery generated **{rupee(night_m['variable_cm'], 2)}** in variable contribution across "
                    f"**{indian(night_m['delivered_orders'])}** orders, which did not cover **{rupee(night_m['total_fixed_store_cost'], 2)}** "
                    f"in overnight fixed store costs — resulting in **{rupee(night_m['final_contribution'], 2)}** "
                    f"total contribution (**{rupee(night_m['contribution_per_order'], 2)}** per order, vs **{rupee(day_m['contribution_per_order'], 2)}** in daytime)."
                ),
                scope=scope,
                figures={
                    "Night orders": indian(night_m["delivered_orders"]),
                    "Night variable CM": rupee(night_m["variable_cm"], 2),
                    "Night fixed store cost": rupee(night_m["total_fixed_store_cost"], 2),
                    "Night final contribution": rupee(night_m["final_contribution"], 2),
                    "Night CM / order": rupee(night_m["contribution_per_order"], 2),
                    "Day CM / order": rupee(day_m["contribution_per_order"], 2),
                },
            )

        return GroundedResult(
            answer=(
                f"Selected metrics: **{indian(m['delivered_orders'])}** delivered orders, "
                f"**{rupee(m['gmv'], 2)}** GMV (Net GMV **{rupee(m['net_gmv'], 2)}**, AOV **{rupee(m['aov'], 2)}**), "
                f"**{rupee(m['final_contribution'], 2)}** final contribution (**{rupee(m['contribution_per_order'], 2)}** per order), "
                f"and **{percentage(m['on_time_rate'])}** on-time delivery."
            ),
            scope=scope,
            figures={
                "Delivered orders": indian(m["delivered_orders"]),
                "GMV": rupee(m["gmv"], 2),
                "Net GMV": rupee(m["net_gmv"], 2),
                "AOV": rupee(m["aov"], 2),
                "Final contribution": rupee(m["final_contribution"], 2),
                "CM / order": rupee(m["contribution_per_order"], 2),
                "On-time rate": percentage(m["on_time_rate"]),
            },
        )

    # Fallback for unsupported / out-of-scope questions
    return GroundedResult(
        answer=(
            "I can only answer questions grounded in Zippto Night Owl's validated aggregate datasets. "
            "Try asking about **orders**, **GMV**, **night vs day profitability**, **city rankings**, "
            "**the free delivery experiment**, **customer retention**, or **demand forecasting**."
        ),
        scope="Supported topics",
        figures={},
        supported=False,
    )


def ask_zippto(
    question: str,
    data: Callable[[str], pd.DataFrame],
    summarize: Callable[[Filters, bool], dict],
) -> tuple[str, str]:
    """Answer a user question using deterministic data retrieval + optional Gemini synthesis.

    Returns (reply_markdown, mode_label).
    """
    cleaned = question.strip()
    if not cleaned:
        return "Please enter a question about Zippto Night Owl's orders, economics, experiment, retention, or forecast.", "Validation"
    if len(cleaned) > MAX_QUESTION_CHARS:
        return f"Please keep questions under {MAX_QUESTION_CHARS} characters.", "Validation"

    # Per-session quota & rate-limit protection
    now = time.monotonic()
    count = st.session_state.get("chat_api_requests", 0)
    last_ts = st.session_state.get("chat_last_request_ts", 0.0)
    if now - last_ts < MIN_SECONDS_BETWEEN_REQUESTS:
        return "Please wait a moment before sending another question.", "Rate limit"

    grounded = answer_question_deterministic(cleaned, data, summarize)
    if not grounded.supported:
        return _format_grounded(grounded), "Validated Data"

    api_key = _secret_or_env("GEMINI_API_KEY")
    model = _secret_or_env("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL

    if not api_key or genai is None or count >= MAX_REQUESTS_PER_SESSION:
        mode = "Quota fallback" if count >= MAX_REQUESTS_PER_SESSION else "Validated Data"
        return _format_grounded(grounded), mode

    try:
        st.session_state["chat_last_request_ts"] = now
        st.session_state["chat_api_requests"] = count + 1
        client = genai.Client(api_key=api_key)
        facts_block = "\n".join(f"- {k}: {v}" for k, v in grounded.figures.items())
        prompt = (
            f"User question: {cleaned}\n\n"
            f"Analysis scope: {grounded.scope}\n"
            f"Validated figures:\n{facts_block}\n\n"
            f"Deterministic summary: {grounded.answer}\n\n"
            "Write a clear, concise answer citing the exact validated figures and scope."
        )
        interaction = client.interactions.create(
            model=model,
            input=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            store=False,
        )
        text = (interaction.output_text or "").strip()
        if text:
            return f"{text}\n\n**Scope:** {grounded.scope}", f"Gemini ({model})"
    except Exception:
        # Graceful fallback to deterministic grounded answer on any API failure
        pass

    return _format_grounded(grounded), "Validated Data (Fallback)"
