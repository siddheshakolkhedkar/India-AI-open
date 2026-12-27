"""Grounded 'Ask the Data' backend for Zippto Night Owl."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
import os
import re
import time
from typing import Callable

import pandas as pd
import streamlit as st

from dashboard.components import indian, percent_value, percentage, pvalue, rupee
from dashboard.metrics import Filters

try:
    from google import genai
except ImportError:
    genai = None

DEFAULT_MODEL = "gemini-helium"
MAX_QUESTION_CHARS = 400
MAX_REQUESTS_PER_SESSION = 20
MIN_SECONDS_BETWEEN_REQUESTS = 1.2
API_TIMEOUT_SECONDS = 3.0
API_BUDGET_SECONDS = 5.0
MAX_API_ATTEMPTS = 2
RETRYABLE_STATUS_CODES = {500, 502, 503, 504}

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
NIGHT = r"\b(night(?:time)?|midnight|overnight|00:00)\b"
DAY = r"\b(day(?:time)?|04:00)\b"
COMPARISON = r"\b(vs\.?|versus|compar\w*|better|worse|outperform\w*|higher|lower|difference|outweigh\w*)\b"
RECOMMENDATION = r"\b(should|recommend\w*|worth\s+(?:keeping|continuing)|keep|continue|expand|stop|discontinue|shut\s+down)\b"
RANKING = r"\b(cit(?:y|ies)|rank\w*|lowest|highest|worst|best)\b"
FREE_DELIVERY = r"\b(free[- ]delivery|waiver)\b"
EXPERIMENT = r"\b(experiment|intent to treat|lift|novelty|balance|smd|p[- ]?value|treatment effect)\b"
FORECAST = r"\b(forecast\w*|predict\w*|projection|projected|wape|holdout|shortfall)\b"
BREAK_EVEN = r"\bbreak[- ]?even\b"
TRIAL_SCOPE = "Fixed scope · Full eight-week post-launch experiment · All cities · Intent to treat"

MONEY = partial(rupee, decimals=2)
METRICS = {
    "repeat_rate": (r"\b(repeat rate|customer retention)\b", "repeat rate", percentage),
    "repeat_customers": (r"\brepeat customers?\b", "repeat customers", indian),
    "distinct_customers": (r"\b(distinct|unique|how many) customers?\b", "distinct customers", indian),
    "net_gmv": (r"\bnet gmv\b", "net GMV", MONEY),
    "gmv": (r"\bgmv\b", "GMV", MONEY),
    "aov": (r"\b(aov|average (?:order|basket) value)\b", "average order value", MONEY),
    "on_time_rate": (r"\b(on[- ]time|punctual\w*|late deliveries)\b", "on-time delivery rate", percentage),
    "refund_rate": (r"\brefund rate\b", "refund rate", percentage),
    "refund_amount": (r"\brefunds?\b", "refunds", MONEY),
    "total_fixed_store_cost": (r"\b(fixed (?:store )?costs?|overnight store costs?)\b", "fixed store costs", MONEY),
    "variable_contribution_per_order": (r"\bvariable (?:contribution|margin|cm) per (?:order|delivery)\b",
                                         "variable contribution per order", MONEY),
    "variable_cm": (r"\bvariable (?:contribution|margin|cm)\b", "variable contribution", MONEY),
    "contribution_per_order": (r"\b(?:contribution(?: margin)?|margin|profit|cm) per (?:order|delivery)\b|\bcm/order\b",
                                "contribution per order", MONEY),
    "final_contribution": (r"\b(contribution|margins?|profit\w*|loss\w*)\b", "final contribution", MONEY),
    "net_revenue": (r"\b(?:net )?revenue\b", "net revenue", MONEY),
    "delivered_orders": (r"\b(orders?|deliveries|volume)\b", "delivered orders", indian),
}
CUSTOMER_KEYS = {"repeat_rate", "repeat_customers", "distinct_customers"}

SYSTEM_INSTRUCTION = (
    "Interpret the supplied validated Zippto results in one or two qualitative sentences. "
    "The dashboard displays the validated answer and scope separately. Avoid numbers, "
    "new factual claims and causal interpretations beyond the supplied evidence."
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
    has_night = bool(re.search(NIGHT, lower))
    has_day = bool(re.search(DAY, lower))
    if has_night and not has_day:
        time_bands = ("Night",)
    elif has_day and not has_night:
        time_bands = ("Day",)
    else:
        time_bands = None

    # Experiment group
    has_free = bool(re.search(FREE_DELIVERY + r"|\btreatment\b", lower))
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
        w_start, w_end = sorted((w1, w2))
        weeks = tuple(range(w_start, w_end + 1)) if first_week <= w_start <= w_end <= last_week else ()
        week_label = f"Weeks {w_start}–{w_end}"
    elif single_week:
        w = int(single_week.group(1))
        weeks = (w,) if first_week <= w <= last_week else ()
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

    return Filters(cities=cities, weeks=weeks, time_bands=time_bands, experiment_groups=exp_groups), week_label


def _scope(filters: Filters, period: str) -> str:
    city_label = ", ".join(filters.cities) if filters.cities else "All cities"
    band_label = filters.time_bands[0] if filters.time_bands else "All IST hours"
    group_label = (
        "Free delivery" if filters.experiment_groups == ("free_delivery",)
        else ("Control" if filters.experiment_groups == ("control",) else "All groups")
    )
    return f"{period} · {city_label} · {band_label} · {group_label}"


def _format_grounded(result: GroundedResult) -> str:
    return f"{result.answer}\n\n**Scope:** {result.scope}"


def _question_key(question: str) -> str:
    return " ".join(question.casefold().split()).rstrip("?!.,")


SUGGESTED_KEYS = frozenset(map(_question_key, SUGGESTED_QUESTIONS))


def _interpretation_focus(question: str) -> str | None:
    key = _question_key(question)
    if key in SUGGESTED_KEYS:
        return None
    if re.search(r"\b(interpret\w*|trade[- ]offs?|implications?|how (?:can|could) (?:we|zippto))\b", key):
        return "Explain the decision trade-offs and what the evidence leaves uncertain."
    if re.search(r"\b(what (?:does|do) .+ mean|how .+ (?:affect|explain)|why .+ and what)\b", key):
        return "Explain what the validated findings imply and where the evidence is limited."
    return None


@st.cache_resource(scope="session", max_entries=1, show_spinner=False, on_release=lambda client: client.close())
def _gemini_client(api_key: str):
    return genai.Client(api_key=api_key, http_options={
        "timeout": int(API_TIMEOUT_SECONDS * 1000),
        "retry_options": {"attempts": 1},
    })


def _gemini_interpretation(client, model: str, prompt: str) -> str:
    state = st.session_state
    deadline = time.monotonic() + API_BUDGET_SECONDS
    for attempt in range(MAX_API_ATTEMPTS):
        count = state.get("chat_api_requests", 0)
        if count >= MAX_REQUESTS_PER_SESSION:
            break
        now = time.monotonic()
        delay = max(0.0, MIN_SECONDS_BETWEEN_REQUESTS - (now - state.get("chat_last_request_ts", float("-inf"))))
        if now + delay >= deadline:
            break
        if delay:
            time.sleep(delay)
        now = time.monotonic()
        timeout = min(API_TIMEOUT_SECONDS, deadline - now)
        if timeout <= 0:
            break
        state["chat_last_request_ts"] = now
        state["chat_api_requests"] = count + 1
        try:
            result = client.interactions.create(
                model=model, input=prompt, system_instruction=SYSTEM_INSTRUCTION, store=False,
                timeout=timeout, automatic_continuation=False,
            )
        except Exception as error:
            status = getattr(error, "status_code", None) or getattr(error, "code", None)
            if attempt == MAX_API_ATTEMPTS - 1 or status not in RETRYABLE_STATUS_CODES:
                break
        else:
            text = (result.output_text or "").strip()
            if time.monotonic() <= deadline and getattr(result, "status", "completed") == "completed":
                return text if not any(char.isnumeric() for char in text) else ""
            break
    return ""


def _metric_keys(question: str) -> list[str]:
    # Consume compound metric names before matching their component words.
    keys = []
    for key, (pattern, _, _) in METRICS.items():
        question, matches = re.subn(pattern, " ", question)
        if matches:
            keys.append(key)
    return keys


def _no_comparison(scope: str) -> GroundedResult:
    return GroundedResult("Both sides need a reported value for a fair comparison.", scope, {}, supported=False)


def _compare(sides, key: str, scope: str, *, service_context=False) -> GroundedResult:
    (left, left_metrics), (right, right_metrics) = sides
    a, b = left_metrics[key], right_metrics[key]
    if key in CUSTOMER_KEYS and (pd.isna(a) or pd.isna(b)):
        return GroundedResult("This customer comparison is unavailable for the selected weeks. "
                              "Choose aligned four-week blocks for both sides.", scope, {}, supported=False)
    if pd.isna(a) or pd.isna(b) or not left_metrics["delivered_orders"] or not right_metrics["delivered_orders"]:
        return _no_comparison(scope)
    _, label, fmt = METRICS[key]
    if a == b:
        conclusion = f"{left} and {right} recorded the same {label}."
    else:
        leader, other = (left, right) if a > b else (right, left)
        qualifier = "higher"
        if key in {"refund_rate", "refund_amount"}:
            leader, other = other, leader
            qualifier = "lower"
        if key in {"contribution_per_order", "final_contribution"}:
            conclusion = f"{leader} delivery performs better financially." if service_context else f"{leader} has the stronger contribution."
        elif key == "delivered_orders":
            conclusion = f"{leader} recorded more deliveries than {other}."
        else:
            conclusion = f"{leader} has a {qualifier} {label} than {other}."
    figures = {f"{left} {label}": fmt(a), f"{right} {label}": fmt(b)}
    unit = " per order" if key == "contribution_per_order" else ""
    detail = f"{left} recorded **{fmt(a)}**{unit} versus **{fmt(b)}**{unit} for {right}."
    if service_context:
        rates = (left_metrics["on_time_rate"], right_metrics["on_time_rate"])
        if all(not pd.isna(rate) for rate in rates) and rates[0] != rates[1]:
            faster = left if rates[0] > rates[1] else right
            detail += f" {faster} was more often on time ({percentage(rates[0])} night vs {percentage(rates[1])} daytime)."
            figures.update({f"{left} on-time rate": percentage(rates[0]), f"{right} on-time rate": percentage(rates[1])})
    return GroundedResult(f"**{conclusion}** {detail}", scope, figures)


def _period_comparison(question: str, operations: pd.DataFrame, filters: Filters):
    parts = re.split(r"\b(?:vs\.?|versus|compared (?:to|with))\s+", question, maxsplit=1)
    if len(parts) == 1:
        parts = re.split(r"\band\s+", question, maxsplit=1)
    period_pattern = r"\b(?:weeks?\s*\d|pre[- ]?launch|post[- ]?launch|before launch|after launch)"
    if len(parts) != 2 or not all(re.search(period_pattern, part) for part in parts):
        return ()
    return tuple((label, replace(filters, weeks=period_filters.weeks))
                 for period_filters, label in (_parse_filters(part, operations) for part in parts))


def _night_decision(metrics: dict, scope: str, *, recommendation: bool = False) -> GroundedResult:
    if not metrics["delivered_orders"]:
        return GroundedResult("No night deliveries match that selection.", scope, {}, supported=False)
    total = metrics["final_contribution"]
    if recommendation:
        if total < 0:
            conclusion = "Keep midnight delivery as a targeted pilot and pause expansion."
        else:
            conclusion = "Continuing midnight delivery in this scope is reasonable."
        caveat = " The fee experiment alone cannot show what would happen if Zippto closed night service."
    elif total < 0 and metrics["variable_cm"] > 0:
        conclusion = "Night delivery loses money because variable contribution falls short of fixed store costs."
        caveat = ""
    elif total < 0:
        conclusion = "Night delivery loses money in this selection."
        caveat = ""
    else:
        conclusion = "Night delivery covers its recorded costs in this selection."
        caveat = ""
    figures = {
        "Variable contribution": MONEY(metrics["variable_cm"]),
        "Fixed store costs": MONEY(metrics["total_fixed_store_cost"]),
        "Final contribution per order": MONEY(metrics["contribution_per_order"]),
    }
    return GroundedResult(
        f"**{conclusion}** Night orders generated {figures['Variable contribution']} in variable contribution against "
        f"{figures['Fixed store costs']} in fixed store costs, leaving **{figures['Final contribution per order']} per order**."
        f"{caveat}", scope, figures,
    )


def _city_answer(question, filters, period, key, data, summarize, *, full_post_launch):
    candidates = filters.cities or CITIES
    rows = [(city, summarize(replace(filters, cities=(city,)), key in CUSTOMER_KEYS)) for city in candidates]
    if key in CUSTOMER_KEYS and any(pd.isna(metrics[key]) for _, metrics in rows):
        return GroundedResult("This customer comparison is unavailable for the selected weeks. "
                              "Choose aligned four-week blocks.", _scope(filters, period), {}, supported=False)
    rows = [(city, metrics) for city, metrics in rows if metrics["delivered_orders"] and not pd.isna(metrics[key])]
    scope = _scope(filters, period)
    if len(rows) < 2:
        return _no_comparison(scope)
    if len(rows) == 2 and re.search(COMPARISON, question) and not re.search(r"\b(worst|best|lowest|highest|rank\w*)\b", question):
        return _compare(rows, key, scope)

    _, label, fmt = METRICS[key]
    high = bool(re.search(r"\b(highest|best|top|most)\b", question))
    if key in {"refund_rate", "refund_amount"} and re.search(r"\b(best|worst)\b", question):
        high = not high
    rows.sort(key=lambda pair: pair[1][key], reverse=high)
    city, metrics = rows[0]
    next_city, next_metrics = rows[1]
    figures = {city: fmt(metrics[key]), next_city: fmt(next_metrics[key])}
    bound = "highest" if high else "lowest"
    if metrics[key] == next_metrics[key]:
        leaders = [name for name, values in rows if values[key] == metrics[key]]
        joined = " and ".join(leaders) if len(leaders) == 2 else ", ".join(leaders[:-1]) + f", and {leaders[-1]}"
        return GroundedResult(f"**{joined} tie for the {bound} {label}** at **{figures[city]}**.", scope, figures)
    if re.search(r"\brank\w*\b", question):
        figures = {name: fmt(values[key]) for name, values in rows}
        ranking = "; ".join(f"{name} {value}" for name, value in figures.items())
        return GroundedResult(f"**{city} has the {bound} {label}.** {ranking}.", scope, figures)
    detail = f"It recorded **{figures[city]}**, versus **{figures[next_city]}** for {next_city}."
    if (re.search(r"\bwhy\b", question) and key in {"contribution_per_order", "final_contribution"}
            and filters.time_bands == ("Night",)):
        if full_post_launch and filters.experiment_groups is None:
            break_even = data("break_even.parquet")
            row = break_even.loc[break_even.scope.eq("City") & break_even.city.eq(city)].iloc[0]
            actual, needed = indian(row.current_orders_per_store_night, 2), indian(row.break_even_orders_per_store_night, 2)
            detail += f" It averaged **{actual} orders per store-night**, against **{needed}** needed to cover store costs."
            figures.update({"Orders per store-night": actual, "Break-even orders per store-night": needed})
        else:
            detail += f" Its variable contribution was {MONEY(metrics['variable_cm'])} against {MONEY(metrics['total_fixed_store_cost'])} in fixed store costs."
    return GroundedResult(f"**{city} has the {bound} {label}.** {detail}", scope, figures)


def _experiment_answer(question, data) -> GroundedResult:
    if re.search(r"\b(balance|randomi[sz]ation|smd)\b", question):
        balance = data("randomization_balance.csv")
        row = balance.loc[balance.section.eq("allocation")].iloc[0]
        p = pvalue(row.p_value)
        return GroundedResult(
            f"**The allocation check found no clear departure from the planned 50:50 split.** "
            f"Free delivery had **{indian(row.treatment_n)}** assigned users and control had "
            f"**{indian(row.control_n)}** (p = {p}).",
            TRIAL_SCOPE, {"Free delivery assigned users": indian(row.treatment_n),
                          "Control assigned users": indian(row.control_n), "Allocation p-value": p},
        )
    effects = data("treatment_effects.csv")
    effects = effects.loc[effects.family.isin(("primary", "secondary"))].set_index("outcome_id")
    orders, cm = effects.loc["night_orders"], effects.loc["night_variable_cm"]
    if re.search(r"\b(novelty|decay|fade|wear off)\b", question):
        novelty = data("novelty_tests.csv")
        row = novelty.loc[novelty.test.eq("late_minus_early") & novelty.outcome_id.eq("night_orders")].iloc[0]
        early, late = indian(row.early_effect, 4), indian(row.late_effect, 4)
        conclusion = "The order lift faded during the trial." if row.late_effect < row.early_effect else "The order lift held up during the trial."
        return GroundedResult(f"**{conclusion}** The lift was **{early}** orders per assigned user per week in weeks 1–2 "
                              f"and **{late}** in weeks 7–8.", TRIAL_SCOPE, {"Early lift": early, "Late lift": late})
    if re.search(r"\b(day(?:time)?|all[- ]hours|total variable)\b", question):
        money = bool(re.search(r"\b(contribution|margin|cm|profit\w*)\b", question))
        total = bool(re.search(r"\b(all[- ]hours|total variable)\b", question))
        row = effects.loc["total_variable_cm" if total else "day_variable_cm" if money else "day_orders"]
        fmt = MONEY if money or total else partial(indian, decimals=3)
        uncertain = row.ci_low <= 0 <= row.ci_high
        label = "all-hours variable contribution" if total else "daytime variable contribution" if money else "daytime orders"
        direction = "increased" if row.effect > 0 else "reduced"
        conclusion = f"The trial found no clear effect on {label}." if uncertain else f"Free delivery {direction} {label}."
        interval = f"{fmt(row.ci_low)} to {fmt(row.ci_high)}"
        return GroundedResult(
            f"**{conclusion}** The estimated difference was **{fmt(row.effect)} per assigned user** (95% CI {interval}).",
            TRIAL_SCOPE, {"Estimated effect": fmt(row.effect), "95% CI": interval},
        )
    lift, delta = percent_value(orders.relative_lift_pct, 2), MONEY(abs(cm.effect))
    direction = "increased" if orders.effect >= 0 else "reduced"
    margin_direction = "increased" if cm.effect >= 0 else "reduced"
    conclusion = ("Free delivery increased night orders at the expense of variable contribution."
                  if orders.effect > 0 > cm.effect else f"Free delivery {direction} night orders and {margin_direction} variable contribution.")
    if re.search(r"\b(profit\w*|contribution|cm|margin)\b", question):
        a, b = MONEY(cm.treatment), MONEY(cm.control)
        return GroundedResult(
            f"**Free delivery {margin_direction} night variable contribution.** Per assigned user, it was "
            f"**{a} with free delivery** versus **{b} in control**, a difference of **{MONEY(cm.effect)}**.",
            TRIAL_SCOPE, {"Free delivery contribution per user": a, "Control contribution per user": b,
                          "Night variable contribution effect per user": MONEY(cm.effect)},
        )
    return GroundedResult(
        f"**{conclusion}** Night orders per assigned user {direction} by **{lift.lstrip('-−')}** "
        f"({indian(orders.treatment, 3)} with free delivery vs {indian(orders.control, 3)} in control), "
        f"and night variable contribution {'fell' if cm.effect < 0 else 'rose'} by **{delta} per assigned user**.",
        TRIAL_SCOPE, {"Night order lift": lift, "Night variable contribution effect per user": MONEY(cm.effect)},
    )


def _habit_answer(data) -> GroundedResult:
    engagement = data("novelty_tests.csv")
    row = engagement.loc[engagement.test.eq("engagement_summary") & engagement.scope.eq("overall")
                         & engagement.outcome_id.eq("at_least_two_weeks")].iloc[0]
    share = percentage(row.night_customer_share)
    return GroundedResult(
        "**Customers returned during the trial, but a lasting habit remains unproven.** "
        f"**{indian(row['count'])} of {indian(row.night_customers)} night customers ({share})** ordered in at least "
        "two different weeks. The data do not show whether repeat use continued after the offer.",
        "Fixed scope · Night customers in the eight-week post-launch trial · All cities and groups",
        {"Night customers": indian(row.night_customers), "Active in multiple weeks": indian(row["count"]),
         "Multiweek share of night customers": share},
    )


def _forecast_answer(question, filters, data) -> GroundedResult:
    if not re.search(FORECAST, question) and re.search(BREAK_EVEN, question):
        model = data("break_even.parquet")
        city = filters.cities[0] if filters.cities and len(filters.cities) == 1 else None
        mask = model.scope.eq("City") & model.city.eq(city) if city else model.scope.eq("Overall")
        row = model.loc[mask].iloc[0]
        observed, needed = indian(row.current_orders_per_store_night, 2), indian(row.break_even_orders_per_store_night, 2)
        relation = "below" if row.current_orders_per_store_night < row.break_even_orders_per_store_night else "at or above"
        return GroundedResult(f"**Observed night demand is {relation} break-even.** It averaged **{observed} orders per "
                              f"store-night**, versus **{needed}** required to cover store costs.",
                              f"Fixed scope · Post-launch nights · {city or 'All cities'}",
                              {"Observed orders per store-night": observed, "Required orders per store-night": needed})
    scope = "Fixed scope · Four forecast weeks · All cities and groups · Night (IST)"
    if re.search(r"\b(model|wape|holdout|accuracy)\b", question):
        scores = data("forecast_model_comparison.csv")
        winner = scores.loc[scores.selected].iloc[0]
        wape = percent_value(winner.selection_wape_pct, 2)
        return GroundedResult(f"**{winner.label} was the preferred forecast model.** Its selection WAPE was **{wape}**.",
                              scope, {"Selection WAPE": wape})
    weekly = data("weekly_forecast.csv")
    if re.search(r"\b(contribution|profit\w*|loss\w*|margin)\b", question) and not re.search(BREAK_EVEN, question):
        projected = weekly.projected_final_contribution_inr.sum()
        verdict = "is projected to lose money" if projected < 0 else "is projected to cover its costs"
        return GroundedResult(f"**Night delivery {verdict}.** The four-week forecast puts final contribution at "
                              f"**{MONEY(projected)}** at the current cost and offer mix.", scope,
                              {"Forecast final contribution": MONEY(projected)})
    orders, gap = weekly.forecast_orders.sum(), weekly.order_gap_to_break_even.sum()
    needed = weekly.break_even_orders.sum()
    conclusion = "Night demand is forecast to fall short of break-even." if gap > 0 else "Forecast night demand reaches break-even."
    return GroundedResult(f"**{conclusion}** The four-week forecast is **{indian(orders, 1)} orders** versus "
                          f"**{indian(needed, 1)}** needed at the current cost and offer mix.",
                          scope, {"Forecast orders": indian(orders, 1), "Break-even orders": indian(needed, 1)})


def answer_question_deterministic(
    question: str,
    data: Callable[[str], pd.DataFrame],
    summarize: Callable[[Filters, bool], dict],
) -> GroundedResult:
    """Make a scoped, conclusion-first answer from the reviewed aggregate exports."""
    lower = question.casefold()
    if re.search(r"\b(store[_ ]ids?|customer[_ ]ids?|phones?|emails?|addresses?|passwords?|sql injection|drop table)\b|select\s+\*", lower):
        return GroundedResult("I can answer aggregate questions. Individual records and arbitrary SQL are outside the public data boundary.",
                              "Public aggregate boundary", {}, supported=False)
    if re.search(r"\b(habits?|habitual|lasting retention|long[- ]term retention)\b", lower):
        return _habit_answer(data)
    if re.search(r"\b(cannibali\w*|daytime behavio[u]?r)\b", lower):
        df = data("daytime_behaviour.csv")
        row = df.loc[df.section.eq("baseline_adjusted") & df.metric.eq("day_orders")].iloc[0]
        gap, ci = indian(row.estimate, 3), f"{indian(row.ci_low, 3)} to {indian(row.ci_high, 3)}"
        return GroundedResult(
            f"**Daytime cannibalization is inconclusive.** The adjusted change was **{gap} daytime orders per customer** "
            f"(95% CI {ci}). Adopters were self-selected.",
            "Fixed scope · All assigned customers and cities · Eight weeks before and after launch",
            {"Adjusted day order gap": gap, "95% CI": ci},
        )

    keys = _metric_keys(lower)
    has_night, has_day = bool(re.search(NIGHT, lower)), bool(re.search(DAY, lower))
    recommendation = bool(re.search(RECOMMENDATION, lower)) and has_night and not has_day
    comparison = bool(re.search(COMPARISON, lower))
    compare_arms = comparison and bool(re.search(FREE_DELIVERY + r"|\btreatment\b", lower)) and "control" in lower
    observed_arm_comparison = compare_arms and keys and not re.search(
        r"\b(effect|lift|impact|per (?:assigned )?(?:user|customer))\b", lower
    )
    if re.search(EXPERIMENT, lower) or (re.search(FREE_DELIVERY, lower) and (
        not keys or re.search(r"\b(did|work|pay off|effect|impact|increase|reduce|worth|recommend\w*|trade[- ]offs?|control)\b", lower)
    ) and not observed_arm_comparison):
        return _experiment_answer(lower, data)

    operations = data("operations.parquet")
    filters, period = _parse_filters(lower, operations)
    scope = _scope(filters, period)
    if re.search(FORECAST + "|" + BREAK_EVEN, lower) and not recommendation:
        return _forecast_answer(lower, filters, data)
    if not filters.weeks:
        return GroundedResult("That week selection falls outside the published dataset.", scope, {}, supported=False)
    if recommendation:
        night = replace(filters, time_bands=("Night",))
        return _night_decision(summarize(night, False), _scope(night, period), recommendation=True)

    city_ranking = bool(re.search(RANKING, lower)) and (
        not filters.cities or len(filters.cities) >= 2
    ) and bool(re.search(r"\b(cit(?:y|ies)|rank\w*)\b", lower) or filters.cities)
    if not (has_day and has_night) and (city_ranking or (comparison and filters.cities and len(filters.cities) >= 2)):
        profitability = not keys or keys[0] in {"contribution_per_order", "final_contribution"}
        key = keys[0] if keys else "contribution_per_order"
        if profitability:
            key = "final_contribution" if re.search(r"\btotal\b", lower) else "contribution_per_order"
        if profitability and not has_day:
            filters = replace(filters, time_bands=("Night",))
        post_weeks = tuple(sorted(operations.loc[operations.is_post_launch, "week_number"].unique()))
        return _city_answer(lower, filters, period, key, data, summarize, full_post_launch=filters.weeks == post_weeks)

    periods = _period_comparison(lower, operations, filters) if comparison or re.search(r"\bbefore\b.+\bafter\b", lower) else ()
    if periods:
        key = keys[0] if keys else "contribution_per_order"
        sides = [(label, summarize(side, key in CUSTOMER_KEYS)) for label, side in periods]
        return _compare(sides, key, _scope(filters, " vs ".join(label for label, _ in periods)))
    if compare_arms:
        key = keys[0] if keys else "delivered_orders"
        sides = [(label, summarize(replace(filters, experiment_groups=(group,)), key in CUSTOMER_KEYS))
                 for label, group in (("Free delivery", "free_delivery"), ("Control", "control"))]
        return _compare(sides, key, scope)
    if (has_night and has_day) or ((has_night or has_day) and comparison):
        both = replace(filters, time_bands=None)
        general = not keys or (keys == ["delivered_orders"] and not re.search(r"\b(orders?|how many|volume|more|fewer)\b", lower))
        key = "contribution_per_order" if general else keys[0]
        sides = [(band, summarize(replace(both, time_bands=(band,)), key in CUSTOMER_KEYS)) for band in ("Night", "Day")]
        return _compare(sides, key, _scope(both, period), service_context=general)
    if (keys and keys[0] in CUSTOMER_KEYS) or (not keys and re.search(r"\b(retention|cohorts?|repeat|customers?)\b", lower)):
        metrics = summarize(filters, True)
        if metrics["distinct_customers"] is None:
            return GroundedResult("Exact customer counts are unavailable for these weeks. Choose four-week blocks starting "
                                  "at week 1, 5, 9, or 13 and ending at week 4, 8, 12, or 16.",
                                  scope, {}, supported=False)
        if not metrics["distinct_customers"]:
            return GroundedResult("No customers match that selection.", scope, {}, supported=False)
        repeat, total, rate = (indian(metrics["repeat_customers"]), indian(metrics["distinct_customers"]),
                               percentage(metrics["repeat_rate"]))
        answer = f"**{rate} of customers ordered at least twice.** That's {repeat} of {total} customers."
        if keys and keys[0] == "distinct_customers":
            answer = f"**{total} distinct customers** placed at least one order in this selection."
        elif keys and keys[0] == "repeat_customers":
            answer = f"**{repeat} customers** placed at least two orders in this selection."
        return GroundedResult(answer, scope, {"Repeat rate": rate, "Repeat customers": repeat, "Distinct customers": total})
    if has_night and re.search(r"\b(why|cover costs|losing money)\b", lower) and (
        not keys or set(keys) <= {"final_contribution", "contribution_per_order", "delivered_orders"}
    ):
        night = replace(filters, time_bands=("Night",))
        return _night_decision(summarize(night, False), _scope(night, period))
    if keys or (has_night or has_day) and re.search(r"\b(delivery|business|performance|doing)\b", lower):
        metrics = summarize(filters, False)
        if not metrics["delivered_orders"]:
            return GroundedResult("No deliveries match that selection.", scope, {}, supported=False)
        keys = keys or ["contribution_per_order"]
        figures = {METRICS[key][1]: METRICS[key][2](metrics[key]) for key in keys[:2]}
        label, value = next(iter(figures.items()))
        if label == "delivered orders":
            answer = f"**{value} deliveries** match that selection."
        elif label == "contribution per order":
            answer = f"Each delivered order contributed **{value}** on average."
        else:
            answer = f"{label[0].upper()}{label[1:]} was **{value}**."
        if len(figures) > 1:
            other, number = list(figures.items())[1]
            answer += f" {other[0].upper()}{other[1:]} was **{number}**."
        return GroundedResult(answer, scope, figures)
    return GroundedResult("I can answer questions about Zippto’s deliveries, contribution, experiment, retention, and forecast.",
                          "Supported topics", {}, supported=False)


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

    grounded = answer_question_deterministic(cleaned, data, summarize)
    fallback = _format_grounded(grounded)
    focus = _interpretation_focus(cleaned)
    if not grounded.supported or not focus or genai is None:
        return fallback, "Validated Data"

    api_key = _secret_or_env("GEMINI_API_KEY")
    if not api_key:
        return fallback, "Validated Data"
    count = st.session_state.get("chat_api_requests", 0)
    if count >= MAX_REQUESTS_PER_SESSION:
        return fallback, "Validated Data"
    last_ts = st.session_state.get("chat_last_request_ts", float("-inf"))
    if time.monotonic() - last_ts < MIN_SECONDS_BETWEEN_REQUESTS:
        return fallback, "Validated Data"

    model = _secret_or_env("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL
    # Send only trusted aggregate context and a fixed interpretation instruction.
    figures = "\n".join(f"- {key}: {value}" for key, value in grounded.figures.items())
    prompt = f"{focus}\n\nAnalysis scope: {grounded.scope}\nValidated figures:\n{figures}\n\n{grounded.answer}"
    with st.spinner("Ask Zippto is analyzing…"):
        try:
            text = _gemini_interpretation(_gemini_client(api_key), model, prompt)
        except Exception:
            return fallback, "Validated Data"
    if text:
        return f"{grounded.answer}\n\n{text}\n\n**Scope:** {grounded.scope}", "Gemini + Validated Data"
    return fallback, "Validated Data"
