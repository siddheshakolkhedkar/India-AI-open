"""Fixed-scope panels for the validated daytime and demand forecast exports."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.components import CYAN, INK, VIOLET, cards, chart, heading, indian, rupee, section_header, takeaway, tone


DAY_METRICS = {
    "day_orders": ("Day orders / customer", 3),
    "day_gmv": ("Day GMV / customer", 2),
    "day_variable_cm": ("Day variable contribution / customer", 2),
    "day_active": ("Day-active customers", 2),
    "total_orders": ("Total orders / customer", 3),
}
ADOPTION_GROUPS = {"Night adopters": CYAN, "Non-adopters": VIOLET}


def effect_text(row, metric):
    decimals = DAY_METRICS[metric][1]
    fmt = rupee if metric in {"day_gmv", "day_variable_cm"} else indian
    values = [fmt(row[field], decimals) for field in ("estimate", "ci_low", "ci_high")]
    return f"{values[0]} [{values[1]}, {values[2]}]" + (" pp" if metric == "day_active" else "")


def daytime_behaviour(data):
    results = data("daytime_behaviour.csv")
    trends = results.loc[results.section.eq("weekly_trend")].copy()
    levels = results.loc[results.section.eq("within_cohort")].set_index(["metric", "group"])
    effects = results.loc[results.section.isin(["difference_in_changes", "baseline_adjusted"])]
    effects = effects.set_index(["metric", "section"])
    day = effects.loc["day_orders"]
    ambiguous = (day.ci_low.le(0) & day.ci_high.ge(0)).all()
    section_header("Daytime Behaviour & Cannibalization",
                   "Fixed scope · all assigned customers and cities · eight weeks before and after launch")
    takeaway(
        ("Evidence of daytime cannibalization is inconclusive. " if ambiguous else
         "The adopter comparison describes an association. ")
        + f"The adjusted difference in daytime changes was {effect_text(day.loc['baseline_adjusted'], 'day_orders')} "
        "orders per customer (95% CI). Night adoption was self-selected.",
        scope="Adopters minus non-adopters",
    )
    with st.container(border=True):
        heading("Weekly daytime orders", "Orders per assigned customer within each adoption group")
        fig = go.Figure()
        for group, color in ADOPTION_GROUPS.items():
            series = trends.loc[trends.group.eq(group)].sort_values("week_number")
            fig.add_scatter(x=series.week_number, y=series.estimate, name=group, mode="lines+markers",
                            line=dict(color=color, width=3), marker=dict(size=6), customdata=series.week_start,
                            hovertemplate="%{customdata}<br>%{y:.3f} day orders / customer<extra>%{fullData.name}</extra>")
        first_post = trends.loc[trends.phase.eq("post"), "week_number"].min()
        fig.add_vline(x=first_post - .5, line_color="#94A3B8", line_dash="dot")
        fig.update_layout(showlegend=True)
        fig.update_xaxes(title_text="Dataset week · Night delivery starts at the dotted line", dtick=1)
        fig.update_yaxes(title_text="Day orders / customer", tickformat=".2f")
        chart(fig, key="daytime_trends", height=300)

    with st.container(border=True):
        heading("Before and after launch", "Eight-week averages within each adoption group")
        before_after, changes = [], []
        for metric, (label, decimals) in DAY_METRICS.items():
            fmt = rupee if metric in {"day_gmv", "day_variable_cm"} else indian
            suffix = "%" if metric == "day_active" else ""
            entry = {"Metric": label}
            for group in ADOPTION_GROUPS:
                values = levels.loc[metric, group]
                entry[group] = (f"{fmt(values.pre_mean, decimals)}{suffix} → "
                                f"{fmt(values.post_mean, decimals)}{suffix}")
            before_after.append(entry)
            changes.append({
                "Metric": label,
                "Unadjusted change gap [95% CI]": effect_text(effects.loc[metric, "difference_in_changes"], metric),
                "Baseline-adjusted gap [95% CI]": effect_text(effects.loc[metric, "baseline_adjusted"], metric),
            })
        st.dataframe(pd.DataFrame(before_after), hide_index=True, width="stretch")
        heading("Difference in changes", "Adopters minus non-adopters · Customer-level intervals")
        st.dataframe(pd.DataFrame(changes), hide_index=True, width="stretch")
        st.caption("Adjustment uses pre-launch activity, order frequency and GMV, plus city, tenure and assignment arm. "
                   "The adopter comparison cannot identify a causal effect of the launch.")
        randomized = results.loc[results.section.eq("randomized_itt")].set_index("metric")
        st.caption(f"Randomized fee waiver · Day orders {effect_text(randomized.loc['day_orders'], 'day_orders')} "
                   "per assigned customer. Day variable contribution "
                   f"{effect_text(randomized.loc['day_variable_cm'], 'day_variable_cm')} per assigned customer "
                   "(95% confidence intervals).")


def forecast_chart(daily):
    actual = daily.loc[daily.series.eq("actual")]
    forecast = daily.loc[daily.series.eq("forecast")]
    fig = go.Figure()
    for level, fill in ((95, "rgba(79,70,229,0.10)"), (80, "rgba(79,70,229,0.22)")):
        fig.add_scatter(x=forecast.date_ist, y=forecast[f"lower_{level}"], mode="lines",
                        line=dict(width=0), showlegend=False, hoverinfo="skip")
        fig.add_scatter(x=forecast.date_ist, y=forecast[f"upper_{level}"], mode="lines",
                        line=dict(width=0), fill="tonexty", fillcolor=fill, name=f"{level}% prediction interval",
                        hovertemplate=f"%{{x|%d %b}}<br>{level}% upper bound: %{{y:,.1f}}<extra></extra>")
    fig.add_scatter(x=actual.date_ist, y=actual.actual_orders, name="Historical", mode="lines",
                    line=dict(color=CYAN, width=2.5), hovertemplate="%{x|%d %b}<br>%{y:,} actual<extra></extra>")
    fig.add_scatter(x=forecast.date_ist, y=forecast.forecast_orders, name="Forecast", mode="lines",
                    line=dict(color=VIOLET, width=3, dash="dash"),
                    hovertemplate="%{x|%d %b}<br>%{y:,.1f} forecast<extra></extra>")
    fig.add_scatter(x=daily.date_ist, y=daily.break_even_orders, name="Break-even", mode="lines",
                    line=dict(color="#F59E0B", width=2.2, dash="dot"),
                    hovertemplate="%{x|%d %b}<br>%{y:,.1f} to break even<extra></extra>")
    fig.update_layout(showlegend=True)
    fig.update_xaxes(title_text="Delivery date (IST)", type="date", tickformat="%d %b")
    fig.update_yaxes(title_text="Night orders per day", rangemode="tozero")
    return fig


def demand_forecast(data):
    daily = data("daily_forecast.csv").sort_values("date_ist")
    weekly = data("weekly_forecast.csv").sort_values("forecast_week")
    scores = data("forecast_model_comparison.csv").sort_values(["selection_rank", "horizon_days"])
    orders = weekly.forecast_orders.sum()
    contribution = weekly.projected_final_contribution_inr.sum()
    gap = weekly.order_gap_to_break_even.sum()
    store_nights = weekly.enabled_store_nights.sum()
    orders_per_night = orders / store_nights
    break_even_rate = weekly.break_even_orders.sum() / store_nights
    fixed_per_night = weekly.fixed_store_expenses_inr.sum() / store_nights
    margin_per_order = fixed_per_night / break_even_rate
    winner = scores.loc[scores.selected].iloc[0]
    cards([
        ("Projected orders", indian(orders, 1), "Four forecast weeks", ""),
        ("Projected contribution", rupee(contribution, 2), "After fixed store expenses", tone(contribution)),
        ("Demand shortfall" if gap >= 0 else "Demand surplus", indian(abs(gap), 1),
         "Night deliveries relative to break-even", tone(-gap)),
        ("Orders / store-night", indian(orders_per_night, 2), "Across enabled store-nights", ""),
    ], feature_first=True)
    takeaway(f"{winner.label} had the lowest selection WAPE ({winner.selection_wape_pct:.2f}%). "
             f"Projected demand averages {indian(orders_per_night, 2)} orders per store-night, "
             f"against a break-even requirement of {indian(break_even_rate, 2)}.", scope="Fixed-scope forecast")
    section_header("Four-Week Demand Projection", "All cities and groups · IST night deliveries")
    with st.container(border=True):
        heading("Historical demand and forecast", "With 80% and 95% simulated prediction intervals")
        chart(forecast_chart(daily), key="demand_forecast", height=385)

    section_header("Weekly Financial Projections & Model Benchmark",
                   "Simulated weekly demand intervals and rolling WAPE accuracy comparison")
    with st.container(border=True):
        heading("Weekly forecast and financial projections", "Demand intervals come from simulated weekly totals.")
        rows = []
        for week in weekly.itertuples(index=False):
            rows.append({
                "Week starting (IST)": week.week_start_ist,
                "Orders": indian(week.forecast_orders, 1),
                "80% interval": f"{indian(week.lower_80)}–{indian(week.upper_80)}",
                "95% interval": f"{indian(week.lower_95)}–{indian(week.upper_95)}",
                "Orders / store-night": indian(week.orders_per_enabled_store_night, 2),
                "Variable contribution": rupee(week.expected_variable_contribution_inr, 2),
                "Fixed expenses": rupee(week.fixed_store_expenses_inr, 2),
                "Final contribution": rupee(week.projected_final_contribution_inr, 2),
            })
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Totals use full-precision forecasts. Rounded weekly display values can differ from the cards.")

    with st.container(border=True):
        heading("Model comparison", "WAPE measures absolute error relative to actual order volume. Lower is better.")
        fig = go.Figure()
        for (label, series), color in zip(scores.groupby("label", sort=False), (VIOLET, CYAN, "#F59E0B", "#94A3B8")):
            horizons = [f"{h} days" if h < 28 else "28-day holdout" for h in series.horizon_days]
            fig.add_bar(x=horizons, y=series.wape_pct, name=label, marker_color=color,
                        text=[f"{value:.2f}%" for value in series.wape_pct], textposition="outside",
                        textfont=dict(color=INK), cliponaxis=False,
                        hovertemplate="%{x}<br>WAPE: %{y:.2f}%<extra>%{fullData.name}</extra>")
        fig.update_layout(showlegend=True, barmode="group", uniformtext=dict(minsize=10, mode="hide"))
        fig.update_yaxes(title_text="WAPE", ticksuffix="%", range=[0, scores.wape_pct.max() * 1.22])
        chart(fig, key="forecast_model_comparison", height=305)
        st.caption("Selection averages 7- and 14-day WAPE. The 28-day holdout provides a separate horizon check.")
    st.caption(f"The projection holds the offer, enabled stores and costs constant, with {rupee(margin_per_order, 2)} "
               f"variable contribution per order and {rupee(fixed_per_night, 2)} fixed cost per store-night. "
               "Prediction bands reflect demand uncertainty over a short history. The interval levels can coincide "
               "where the bootstrap has few distinct paths.")
