
"""Dashboard page views. Each panel uses either a filtered cube or a published scope."""

from dataclasses import replace

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.components import (
    BAND_COLORS, CARD, CYAN, GREEN, RED, VIOLET, bars, cards, chart, heading,
    indian, midnight_summary, percentage, percent_value, pvalue, rupee, section_header, takeaway, tone, waterfall,
)
from dashboard.metrics import Filters

ARM_NAMES = {"overall": "Overall", "free_delivery": "Free delivery", "control": "Control"}
BANDS = ("Night", "Day")


def breakdown(values, filters, dimension, summarize):
    rows = []
    for value in values:
        result = summarize(replace(filters, **{dimension: (value,)}), False)
        rows.append((value, result))
    return rows


def store_table(rows, max_height=460, *, label="Store"):
    if not rows:
        st.info(f"No {label.lower()} rows match the current selection.")
        return
    ordered = sorted(rows, key=lambda row: row[1]["final_contribution"], reverse=True)
    table = pd.DataFrame([
        {label: store, "Orders": indian(m["delivered_orders"]), "GMV": rupee(m["gmv"]),
         "Fixed cost": rupee(m["total_fixed_store_cost"]), "Contribution": rupee(m["final_contribution"], 2),
         "CM / order": rupee(m["contribution_per_order"], 2)}
        for store, m in ordered
    ])
    st.dataframe(table, hide_index=True, width="stretch", height=min(max_height, 40 + len(table) * 35))


def selected_dimensions(selected, calendar, filters):
    cities = set(selected["city"])
    stores = set(selected.get("store_id", ()))
    # Keep qualifying idle stores visible even when there are no delivery cells.
    if filters.time_bands != ("Day",) and filters.post_launch is not False and (
        filters.hours is None or set(filters.hours).intersection(range(4))
    ):
        available = calendar[calendar["zero_order_flag"]]
        for col, choices in (("city", filters.cities), ("store_id", filters.stores), ("week_number", filters.weeks)):
            if choices is not None:
                available = available[available[col].isin(choices)]
        cities.update(available["city"])
        stores.update(available.get("store_id", ()))
    return sorted(cities), sorted(stores)


def empty_state(metrics):
    if not metrics["delivered_orders"]:
        st.info("No deliveries match these filters. Where applicable, scheduled idle-store costs are still included.")


def overview(selected, filters, metrics, summarize, calendar, weeks, data, *, public=False):
    fixed = summarize(Filters(post_launch=True, time_bands=("Night",)), False)
    overall = data("break_even.parquet").loc[lambda rows: rows.scope.eq("Overall")].iloc[0]
    customer_available = metrics["distinct_customers"] is not None
    midnight_summary([
        ("Night total contribution", rupee(fixed["final_contribution"], 2), "Including fixed store costs",
         tone(fixed["final_contribution"])),
        ("Night CM / order", rupee(fixed["contribution_per_order"], 2), "Per delivered night order",
         tone(fixed["contribution_per_order"])),
        ("Break-even demand growth", percent_value(overall.demand_growth_pct_required),
         "At observed variable margin and fixed costs", ""),
    ])
    cards([
        ("Orders", indian(metrics["delivered_orders"]), "Delivered orders", ""),
        ("GMV", rupee(metrics["gmv"]), "Original order value", ""),
        ("AOV", rupee(metrics["aov"], 2), "GMV per delivery", ""),
        ("CM / order", rupee(metrics["contribution_per_order"], 2), "After allocated and eligible idle costs",
         tone(metrics["contribution_per_order"])),
        ("Repeat rate", percentage(metrics["repeat_rate"]) if customer_available else "Unavailable",
         f'{indian(metrics["repeat_customers"])} repeat customers' if metrics["repeat_customers"] is not None
         else "Available on released customer ranges", ""),
        ("On-time", percentage(metrics["on_time_rate"]), "Within promised minutes", ""),
    ])
    empty_state(metrics)
    bands = filters.time_bands if filters.time_bands is not None else BANDS
    rows = breakdown(bands, filters, "time_bands", summarize)
    band_margins = {label: values["contribution_per_order"] for label, values in rows}
    if all(band_margins.get(band) is not None for band in BANDS):
        takeaway(f"Night accounted for {percentage(metrics['night_order_share'])} of deliveries and earned "
                 f"{rupee(band_margins['Night'], 2)} per order, versus {rupee(band_margins['Day'], 2)} in daytime.")
    elif metrics["delivered_orders"]:
        takeaway(f"The selected deliveries generated {rupee(metrics['final_contribution'], 2)} "
                 f"in contribution, or {rupee(metrics['contribution_per_order'], 2)} per order.")
    elif metrics["idle_store_cost"]:
        takeaway(f"Scheduled idle store costs were {rupee(metrics['idle_store_cost'], 2)} in this selection.")
    section_header("Demand & Profitability Trends", "Weekly order volume and night-vs-day contribution per order")
    left, right = st.columns([1.65, 1], gap="large")
    with left, st.container(border=True):
        heading("Weekly demand", "Delivered orders by dataset week and time band")
        demand = selected.groupby(["week_number", "time_band"])["delivered_orders"].sum()
        fig = go.Figure()
        for band in BANDS:
            if filters.time_bands is not None and band not in filters.time_bands:
                continue
            y = [int(demand.get((week, band), 0)) for week in weeks]
            fig.add_scatter(x=weeks, y=y, mode="lines+markers", name=band,
                            line=dict(color=BAND_COLORS[band], width=3), marker=dict(size=6),
                            customdata=[indian(v) for v in y],
                            hovertemplate="Week %{x}<br>%{customdata} orders<extra>%{fullData.name}</extra>")
        fig.update_layout(showlegend=True)
        fig.update_xaxes(tickmode="array", tickvals=weeks, ticktext=[f"W{w}" for w in weeks])
        chart(fig, key="overview_weekly")
    with right, st.container(border=True):
        heading("Night vs day profitability", "Final contribution per delivered order")
        values = [data["contribution_per_order"] for _, data in rows]
        chart(bars([band for band, _ in rows], values, money=True, direct=True),
              key="overview_bands", currency_values=values)
    cities, _ = selected_dimensions(selected, calendar, filters)
    section_header("Regional Performance", "City-level final contribution and weekly demand distribution")
    left, right = st.columns([1, 1.35], gap="large")
    with left, st.container(border=True):
        heading("City contribution", "Total final contribution for the selected period")
        rows = breakdown(cities, filters, "cities", summarize)
        rows.sort(key=lambda row: row[1]["final_contribution"], reverse=True)
        values = [data["final_contribution"] for _, data in rows]
        chart(bars([city for city, _ in rows], values, money=True, horizontal=True, direct=True),
              key="overview_cities", currency_values=values, horizontal=True)
    with right, st.container(border=True):
        if public:
            heading("Demand by city and week", "Public drill-down · IST time bands in the sidebar")
            demand = selected.groupby(["city", "week_number"])["delivered_orders"].sum().unstack()
            demand = demand.reindex(index=cities, columns=weeks, fill_value=0).fillna(0)
            x, y, tooltip = [f"W{w}" for w in weeks], cities, "%{y} · %{x}"
        else:
            heading("Hourly demand", "Order volume by week and IST hour")
            hours = list(range(24)) if filters.hours is None else list(filters.hours)
            demand = selected.groupby(["week_number", "order_hour"])["delivered_orders"].sum().unstack()
            demand = demand.reindex(index=weeks, columns=hours, fill_value=0).fillna(0)
            x, y, tooltip = [f"{h:02d}:00" for h in hours], [f"W{w}" for w in weeks], "%{y} · %{x} IST"
        fig = go.Figure(go.Heatmap(z=demand.to_numpy(), x=x,
                                   y=y, colorscale=[[0, "#F1F5F9"], [.5, "#818CF8"], [1, VIOLET]],
                                   hovertemplate=tooltip + "<br>%{z} orders<extra></extra>",
                                   colorbar=dict(thickness=12, title="Orders", tickfont=dict(size=12))))
        fig.update_xaxes(nticks=9)
        fig.update_yaxes(autorange="reversed")
        chart(fig, key="overview_hours")
    section_header("Detailed Drill-Down", "Inspect weekly or store-level totals for a selected city")
    with st.container(border=True):
        if public:
            heading("City to week drill-down", "Weekly totals within the selected IST band and experiment group.")
            if cities:
                city = st.selectbox("Drill-down city", cities, key="overview_drill_city")
                rows = breakdown(weeks, replace(filters, cities=(city,)), "weeks", summarize)
                store_table([(f"W{week}", m) for week, m in rows], label="Week")
            else:
                st.info("No cities match the current selection.")
            return
        heading("City to store drill-down", "Choose a city to inspect its store totals within the global filters.")
        if cities:
            city = st.selectbox("Drill-down city", cities, key="overview_drill_city")
            city_filter = replace(filters, cities=(city,))
            city_selected = selected.loc[selected["city"].eq(city)]
            _, available = selected_dimensions(city_selected, calendar, city_filter)
            store_table(breakdown(available, city_filter, "stores", summarize))
        else:
            st.info("No cities match the current selection.")


def economics(selected, filters, metrics, summarize, calendar, data, *, public=False):
    cards([
        ("Final contribution", rupee(metrics["final_contribution"], 2), "Variable CM less fixed costs",
         tone(metrics["final_contribution"])),
        ("Net revenue", rupee(metrics["net_revenue"], 2), "Posted Phase 4 revenue", ""),
        ("Variable CM", rupee(metrics["variable_cm"], 2), "Revenue less rider and packaging", tone(metrics["variable_cm"])),
        ("Fixed store cost", rupee(metrics["total_fixed_store_cost"], 2), "Allocated plus eligible idle costs", ""),
    ], feature_first=True)
    empty_state(metrics)
    if metrics["total_fixed_store_cost"]:
        takeaway(f"Fixed store costs of {rupee(metrics['total_fixed_store_cost'], 2)} left "
                 f"{rupee(metrics['final_contribution'], 2)} in final contribution.")
    elif metrics["delivered_orders"]:
        takeaway(f"Selected deliveries generated {rupee(metrics['variable_contribution_per_order'], 2)} "
                 "in variable contribution per order. The selection carries no fixed store cost.")
    if metrics["unassigned_idle_store_cost"]:
        st.caption(f"Unassigned idle costs in the wider store-night scope: {rupee(metrics['unassigned_idle_store_cost'], 2)}.")
    section_header("Revenue & Cost Structure", "Bridge from net revenue to final contribution")
    left, right = st.columns([1.28, 1], gap="large")
    with left, st.container(border=True):
        heading("Revenue to contribution", "Filtered INR · shared costs counted once")
        steps = (metrics["net_revenue"], -metrics["rider_cost"], -metrics["packaging_cost"],
                 -metrics["total_fixed_store_cost"])
        chart(waterfall(["Revenue", "Riders", "Packaging", "Fixed costs", "Final CM"], steps,
                        metrics["final_contribution"], first_absolute=True),
              key="econ_waterfall", currency_values=[metrics["final_contribution"], steps[0]])
    with right, st.container(border=True):
        heading("Cost breakdown", "Variable expenses and fixed store costs")
        values = [metrics[key] for key in ("rider_cost", "packaging_cost", "allocated_store_cost", "idle_store_cost")]
        chart(bars(["Riders", "Packaging", "Allocated fixed", "Idle fixed"], values, money=True,
                   horizontal=True, direct=True, colors=[CYAN, "#38BDF8", VIOLET, "#818CF8"]),
              key="econ_cost", currency_values=values, horizontal=True)
    cities, _ = selected_dimensions(selected, calendar, filters)
    section_header("City & Time-Band Breakdown", "Filtered contribution by city and IST time band")
    left, right = st.columns([1, 1], gap="large")
    with left, st.container(border=True):
        heading("City profitability", "Filtered final contribution by city")
        rows = breakdown(cities, filters, "cities", summarize)
        values = [m["final_contribution"] for _, m in rows]
        chart(bars([c for c, _ in rows], values, money=True, horizontal=True, direct=True), key="econ_city",
              currency_values=values, horizontal=True)
    with right, st.container(border=True):
        heading("Profitability by time band" if public else "Store profitability",
                "Filtered contribution by city and time band" if public else "Filtered final contribution by store")
        city = st.selectbox("Table city" if public else "Store table city",
                            ["All selected cities", *cities], key="econ_city_choice")
        store_filter = filters if city == "All selected cities" else replace(filters, cities=(city,))
        if public:
            store_table(breakdown(filters.time_bands or BANDS, store_filter, "time_bands", summarize),
                        max_height=225, label="Time band")
        else:
            visible = selected if city == "All selected cities" else selected.loc[selected["city"].eq(city)]
            _, stores = selected_dimensions(visible, calendar, store_filter)
            store_table(breakdown(stores, store_filter, "stores", summarize), max_height=225)
    section_header("Break-Even & Demand Sensitivity",
                   "Fixed scope · published full post-launch night window (unaffected by operational filters)")
    model = data("break_even.parquet")
    scenario = data("demand_sensitivity.parquet").sort_values("growth_pct")
    left, right = st.columns([1, 1.4], gap="large")
    with left, st.container(border=True):
        heading("Break-even demand", "Orders per enabled store-night")
        scope = st.selectbox("Break-even scope", ["Overall", "City"] if public else ["Overall", "City", "Store"],
                             key="break_even_scope")
        rows = model.loc[model["scope"].eq(scope)]
        if scope != "Overall":
            dim = "city" if scope == "City" else "store_id"
            choice = st.selectbox(f"Break-even {scope.lower()}", sorted(rows[dim].dropna()), key="break_even_choice_" + dim)
            rows = rows.loc[rows[dim].eq(choice)]
        row = rows.iloc[0]
        chart(bars(["Observed", "Break-even"], [row.current_orders_per_store_night, row.break_even_orders_per_store_night],
                   colors=[CYAN, VIOLET], decimals=2, direct=True), key="econ_break_even", height=215)
        cards([("Demand growth needed", percent_value(row.demand_growth_pct_required),
                str(row.break_even_status), "")])
    with right, st.container(border=True):
        heading("Demand sensitivity", "Published hypothetical scenarios · variable margin and fixed costs held constant")
        growth = st.select_slider("Demand growth", options=scenario.growth_pct.tolist(),
                                  format_func=lambda value: f"+{value}%", key="sensitivity_growth")
        row = scenario.loc[scenario.growth_pct.eq(growth)].iloc[0]
        cards([
            ("Projected orders", indian(row.projected_orders, 1), "Order-equivalents", ""),
            ("Projected contribution", rupee(row.projected_contribution_margin, 2), "Selected scenario",
             tone(row.projected_contribution_margin)),
        ])
        y = [float(v) for v in scenario.projected_contribution_margin]
        fig = go.Figure(go.Scatter(x=scenario.growth_pct, y=y, mode="lines+markers", line=dict(color=VIOLET, width=3),
                                   customdata=[rupee(v, 2) for v in y],
                                   hovertemplate="+%{x}% demand<br>%{customdata}<extra></extra>"))
        fig.add_scatter(x=[growth], y=[float(row.projected_contribution_margin)], mode="markers",
                        marker=dict(color=CYAN, size=13), showlegend=False, hoverinfo="skip")
        fig.update_layout(showlegend=False)
        fig.update_xaxes(ticksuffix="%")
        chart(fig, key="econ_sensitivity", height=215, currency_values=y)

def experiment(data):
    effects = data("treatment_effects.csv")
    primary = effects.loc[effects.family.eq("primary")].set_index("outcome_id")
    orders, cm = primary.loc["night_orders"], primary.loc["night_variable_cm"]
    cards([
        ("Night order lift", percent_value(orders.relative_lift_pct, 3), "Relative to control", tone(orders.effect)),
        ("Night orders / user", indian(orders.treatment, 6), f"Free delivery · control {indian(orders.control, 6)}", ""),
        ("Night variable CM / user", rupee(cm.treatment, 2), f"Free delivery · control {rupee(cm.control, 2)}", ""),
        ("Night variable CM effect", rupee(cm.effect, 2), "Treatment minus control", tone(cm.effect)),
    ], feature_first=True)
    takeaway(f"Free delivery's night order lift was {percent_value(orders.relative_lift_pct, 3)}, "
             f"with a {rupee(cm.effect, 2)} change in night variable contribution per assigned user.",
             scope="Fixed scope · Full experiment")
    st.caption(f"{indian(orders.treatment_n)} assigned to free delivery · {indian(orders.control_n)} assigned to control · all assigned users")
    section_header("Primary Effects & Weekly Dynamics", "Point estimates, 95% intervals, and weekly novelty trends")
    left, right = st.columns([1, 1.15], gap="large")
    with left, st.container(border=True):
        heading("Treatment effect", "Point estimate and 95% interval · treatment minus control")
        options = effects.loc[effects.family.isin(["primary", "secondary"]), "outcome_id"].tolist()
        estimates = effects.loc[effects.family.isin(["primary", "secondary"])].set_index("outcome_id")
        key = st.selectbox("Experiment outcome", options, format_func=lambda value: estimates.loc[value, "outcome"],
                           key="experiment_outcome")
        row = estimates.loc[key]
        pretty = (lambda v: rupee(v, 2)) if row.unit.startswith("INR") else (lambda v: indian(v, 4))
        fig = go.Figure(go.Scatter(
            x=[row.effect], y=["Treatment effect"], mode="markers",
            marker=dict(color=GREEN if row.effect >= 0 else RED, size=12),
            error_x=dict(type="data", symmetric=False, array=[row.ci_high - row.effect],
                         arrayminus=[row.effect - row.ci_low], color=CYAN, thickness=2, width=7),
            customdata=[[pretty(row.effect), pretty(row.ci_low), pretty(row.ci_high)]],
            hovertemplate="Effect %{customdata[0]}<br>95% CI %{customdata[1]} to %{customdata[2]}<extra></extra>",
        ))
        fig.add_vline(x=0, line_color="#94A3B8", line_dash="dot")
        fig.update_xaxes(title_text=row.unit, range=[min(0, row.ci_low) - max(abs(row.effect) * .15, .001),
                                                    max(0, row.ci_high) + max(abs(row.effect) * .15, .001)])
        fig.update_yaxes(showticklabels=False)
        chart(fig, key="experiment_interval", height=220,
              currency_values=[row.ci_low, row.ci_high] if row.unit.startswith("INR") else (), horizontal=True)
        st.caption(f"Raw p {pvalue(row.p_value)} · adjusted p {pvalue(row.multiplicity_p_value)} · {row.family.title()} outcome")
    with right, st.container(border=True):
        heading("Weekly novelty", "Weekly assignment effects against a zero-effect reference")
        definitions = {
            "Night orders": ("night_orders", "Orders / assigned customer"),
            "Night conversion": ("conversion", "Percentage points"),
            "Variable contribution": ("variable_cm", "INR / assigned customer"),
        }
        label = st.selectbox("Weekly effect", list(definitions), key="experiment_weekly_metric")
        prefix, unit = definitions[label]
        weekly = data("weekly_experiment.csv")
        x = weekly.post_launch_week
        fig = go.Figure()
        fig.add_scatter(x=x, y=weekly[f"{prefix}_ci_low"], showlegend=False, mode="lines",
                        line=dict(width=0), hoverinfo="skip")
        fig.add_scatter(x=x, y=weekly[f"{prefix}_ci_high"], showlegend=False, mode="lines", fill="tonexty",
                        fillcolor="rgba(79,70,229,0.16)", line=dict(width=0), hoverinfo="skip")
        fig.add_scatter(x=x, y=weekly[f"{prefix}_effect"], showlegend=False, mode="lines+markers",
                        line=dict(color=VIOLET, width=3), hovertemplate="Week %{x}<br>Effect %{y:.4f}<extra></extra>")
        fig.add_hline(y=0, line_color="#94A3B8", line_dash="dot")
        fig.update_xaxes(dtick=1, title_text="Post-launch week")
        fig.update_yaxes(title_text=unit)
        chart(fig, key="experiment_novelty", height=220,
              currency_values=weekly[f"{prefix}_effect"] if prefix == "variable_cm" else ())
        test = data("novelty_tests.csv")
        match = test.loc[test["test"].eq("late_minus_early") & test.outcome_id.eq(prefix)].iloc[0]
        change = rupee(match.effect, 2) if prefix == "variable_cm" else indian(match.effect, 4)
        st.caption(f"Late minus early: {change} · Holm p {pvalue(match.adjusted_p_value)}")
    section_header("Financial Decomposition & Randomization Balance",
                   "Per-user margin drivers and baseline covariate balance")
    left, right = st.columns([1.35, 1], gap="large")
    with left, st.container(border=True):
        heading("Incremental financial impact", "INR per assigned user · treatment minus control")
        finance = effects.loc[effects.family.eq("financial_decomposition")].set_index("outcome_id")["effect"]
        changes = (finance["merchandise_margin"], finance["delivery_fee_revenue"],
                   -finance["rider_cost"], -finance["packaging_cost"], finance["day_variable_cm"])
        total = finance["total_variable_cm"]
        chart(waterfall(["Merchandise", "Delivery fees", "Riders", "Packaging", "Day CM", "Total CM"],
                        changes, total),
              key="experiment_financial", currency_values=[*changes, total])
    with right, st.container(border=True):
        heading("Baseline balance", "Absolute standardized differences · 0.10 reference")
        balance = data("randomization_balance.csv")
        balance = balance.loc[balance.section.isin(["numeric", "binary"])].copy()
        names = {
            "Tenure at launch (days)": "Tenure",
            "Pre-launch orders per assigned user": "Prior orders",
            "Pre-launch GMV per assigned user (INR)": "Prior GMV",
            "Pre-launch net GMV per assigned user (INR)": "Prior net GMV",
            "Pre-launch active weeks": "Active weeks",
            "Pre-launch active customer": "Prior activity",
        }
        fig = go.Figure(go.Bar(x=balance.smd.abs(), y=balance.metric.map(names), orientation="h",
                               marker_color=CYAN, hovertemplate="%{y}<br>|SMD| %{x:.4f}<extra></extra>"))
        fig.update_yaxes(autorange="reversed")
        fig.add_vline(x=.10, line_color=VIOLET, line_dash="dot")
        fig.update_xaxes(range=[0, max(.105, balance.smd.abs().max() * 1.12)])
        chart(fig, key="experiment_balance")
        srm = data("randomization_balance.csv").loc[lambda frame: frame.section.eq("allocation")].iloc[0]
        st.caption(f"50:50 assignment diagnostic · p {pvalue(srm.p_value)}")
    section_header("Statistical Significance Summary",
                   "Holm for primary outcomes · Benjamini–Hochberg for exploratory outcomes")
    with st.container(border=True):
        heading("Statistical significance", "Holm for primary outcomes · Benjamini–Hochberg for exploratory outcomes")
        table = estimates.reset_index()[["outcome", "family", "unit", "effect", "ci_low", "ci_high",
                                         "p_value", "multiplicity_p_value"]].copy()
        for field in ("effect", "ci_low", "ci_high"):
            table[field] = table[field].map(lambda value: indian(value, 4))
        for field in ("p_value", "multiplicity_p_value"):
            table[field] = table[field].map(pvalue)
        st.dataframe(table.set_axis(["Outcome", "Family", "Unit", "Effect", "CI low", "CI high", "Raw p", "Adjusted p"],
                                    axis=1), hide_index=True, width="stretch", height=315)


def customer(metrics, data):
    customer_available = metrics["distinct_customers"] is not None
    cards([
        ("Repeat rate", percentage(metrics["repeat_rate"]) if customer_available else "Unavailable",
         "Within the selected filter context", ""),
        ("Distinct customers", indian(metrics["distinct_customers"]) if customer_available else "Unavailable",
         "At least one selected delivery", ""),
        ("Repeat customers", indian(metrics["repeat_customers"]) if customer_available else "Unavailable",
         "At least two selected deliveries", ""),
    ], feature_first=True)
    empty_state(metrics)
    if metrics["distinct_customers"]:
        takeaway(f"{indian(metrics['repeat_customers'])} of {indian(metrics['distinct_customers'])} selected customers "
                 f"placed at least two orders ({percentage(metrics['repeat_rate'])}).")
    with st.container(border=True):
        heading("Customer frequency", "Filtered · exact thresholds within the selected deliveries")
        distinct, repeat = metrics["distinct_customers"], metrics["repeat_customers"]
        if distinct is not None:
            chart(bars(["One delivery", "Two or more"], [distinct - repeat, repeat], horizontal=True, direct=True,
                       colors=[CYAN, VIOLET]), key="customer_frequency", height=145)
        else:
            st.caption("Customer frequency is unavailable for this week range.")
        st.caption("The frequency view separates one delivery from two or more.")
    section_header("Night Retention & Engagement",
                   "Fixed scope · full eight-week experiment. Cohorts reflect first observed night activity.")
    picker, inactive = st.columns([1.5, 1], gap="large")
    with picker:
        scope = st.radio("Experiment cohort", list(ARM_NAMES), format_func=ARM_NAMES.get, horizontal=True, key="retention_scope")
    retention = data("retention_cohorts.csv").loc[lambda rows: rows.scope.eq(scope)]
    values = retention.pivot(index="cohort_week", columns="horizon", values="retention_rate").sort_index()
    eligible = retention.pivot(index="cohort_week", columns="horizon", values="eligible_customers").reindex_like(values)
    labels = [[percentage(v, 0) if pd.notna(v) else "" for v in row] for row in values.to_numpy()]
    novelty = data("novelty_tests.csv")
    engagement = novelty.loc[novelty.test.eq("engagement_summary") & novelty.scope.eq(scope)].set_index("outcome_id")
    zero = engagement.loc["active_weeks_0"]
    with inactive:
        cards([("Zero active night weeks", indian(zero["count"]),
                f'{percentage(zero.assigned_share)} of {indian(zero.assigned_users)} assigned users · {ARM_NAMES[scope]}', "")])
    left, right = st.columns([1.5, 1], gap="medium")
    with left, st.container(border=True):
        heading("Retention cohorts", "Blank cells fall beyond the observation window.")
        fig = go.Figure(go.Heatmap(
            x=[f"+{col}" for col in values.columns], y=[f"W{i}" for i in values.index], z=values.to_numpy(),
            text=labels, texttemplate="%{text}", textfont=dict(size=12, color="#0F172A"), hoverongaps=False,
            customdata=[[[percentage(v, 2), indian(n)] for v, n in zip(row, counts)]
                        for row, counts in zip(values.to_numpy(), eligible.to_numpy())],
            zmin=0, zmax=1, colorscale=[[0, "#F1F5F9"], [.5, "#C7D2FE"], [1, "#818CF8"]],
            colorbar=dict(tickformat=".0%", thickness=10),
            hovertemplate="Cohort %{y} · %{x}<br>%{customdata[0]} retained · %{customdata[1]} eligible<extra></extra>",
        ))
        fig.update_yaxes(autorange="reversed")
        fig.update_xaxes(title_text="Weeks since first night order")
        chart(fig, key="customer_retention", height=286)
    with right, st.container(border=True):
        heading("Active night weeks", "Assigned users with at least one active week · see zero weeks separately")
        weeks = ([str(i) for i in range(1, 5)] + ["5–8"] if "active_weeks_5–8" in engagement.index
                 else [str(i) for i in range(1, 9)])
        values = engagement.loc[[f"active_weeks_{i}" for i in weeks], "count"]
        fig = bars(weeks, values, colors=[VIOLET] * len(weeks), horizontal=True, direct=True)
        fig.update_xaxes(title_text="Assigned users")
        fig.update_yaxes(title_text="Distinct active weeks")
        chart(fig, key="customer_active", height=286)
    with st.container(border=True):
        heading("Early and late engagement", "Assigned users returning in both launch weeks 1–2 and weeks 7–8")
        cards([
            (label, indian(engagement.loc[key, "count"]), percentage(engagement.loc[key, "assigned_share"]) + " of assigned users", "")
            for key, label in (
                ("both_early_and_late", "Active early and late"),
                ("at_least_two_weeks", "Two or more active weeks"),
                ("at_least_four_weeks", "Four or more active weeks"),
                ("multiple_orders_one_week", "Multiple orders in one week only"),
            )
        ])
        early_late = novelty.loc[novelty.test.eq("late_minus_early") & novelty.outcome_id.eq("conversion")].iloc[0]
        st.caption("Average weekly conversion in both assignment arms")
        st.dataframe(pd.DataFrame([
            {"Period": label, "Free delivery": percent_value(early_late[f"{key}_treatment"]),
             "Control": percent_value(early_late[f"{key}_control"])}
            for key, label in (("early", "Weeks 1–2"), ("late", "Weeks 7–8"))
        ]), hide_index=True, width="stretch", height=112)
