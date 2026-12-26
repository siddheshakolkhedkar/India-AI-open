"""Standalone release candidate. Run with Streamlit from the release directory."""

import sys
from pathlib import Path

import streamlit as st

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dashboard.bonus_views import daytime_behaviour, demand_forecast
from dashboard.components import CSS, hero
from dashboard.metrics import Filters, filter_operations
from dashboard.public_data import ASSETS, ROOT, load_public_dataset, public_metrics
from dashboard.views import customer, economics, experiment, overview


PAGES = {
    "Executive Overview": "Demand, profitability, and delivery performance across the network.",
    "Unit Economics": "Revenue, shared costs, and city contribution.",
    "Experiment Lab": "Published treatment effects, balance checks, and changes over time.",
    "Customer Behaviour": "Released customer counts and fixed-scope night retention.",
    "Demand Forecast": "Compare expected night demand and contribution with the break-even threshold.",
}


@st.cache_data(show_spinner=False)
def data(filename):
    return load_public_dataset(filename)


@st.cache_data(show_spinner=False, max_entries=128)
def summarize(filters, include_customers=True):
    return public_metrics(data("operations.parquet"), data("customer_counts.parquet"),
                          data("store_costs_by_week.parquet"), filters, include_customers)


def main():
    st.set_page_config(page_title="Zippto Night Owl", layout="wide", initial_sidebar_state="auto")
    st.markdown(CSS, unsafe_allow_html=True)
    if any(not (ROOT / filename).is_file() for filename in ASSETS):
        st.error("Release assets are missing. Start Streamlit from the prepared release directory.")
        return
    operations = data("operations.parquet")
    calendar = data("store_costs_by_week.parquet")
    first = int(operations.week_number.min())
    last = int(operations.week_number.max())
    launch = int(operations.loc[operations.is_post_launch, "week_number"].min())
    defaults = {"release_cities": [], "release_weeks": (launch, last),
                "release_band": "All IST hours", "release_group": "All groups"}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    with st.sidebar:
        st.markdown('<div class="brand"><div class="brand-mark">Z</div><div class="brand-name">'
                    'Zippto<div class="brand-sub">Night Owl Analytics</div></div></div>', unsafe_allow_html=True)
        page = st.radio("Pages", list(PAGES), label_visibility="collapsed", key="release_page")
        st.divider()
        st.markdown("**Global filters**")
        cities = st.multiselect("City", sorted(operations.city.unique()), key="release_cities", placeholder="All cities")
        start, end = st.slider("Dataset week range", first, last, key="release_weeks")
        if page in {"Executive Overview", "Customer Behaviour"}:
            st.caption("For customer KPIs, start at week 1, 5, 9 or 13 and end at week 4, 8, 12 or 16.")
        band = st.selectbox("Hour band (IST)", ["All IST hours", "Night", "Day"], key="release_band")
        group = st.selectbox("Experiment group", ["All groups", "Free delivery", "Control"], key="release_group")
        st.button("Reset filters", on_click=st.session_state.update, args=(defaults,), width="stretch")
        st.caption("City replaces store detail. IST detail is available by day/night band.")
    filters = Filters(cities=tuple(sorted(cities)) or None, weeks=tuple(range(start, end + 1)),
                      time_bands=None if band == "All IST hours" else (band,),
                      experiment_groups={"All groups": None, "Free delivery": ("free_delivery",),
                                         "Control": ("control",)}[group])
    scope = f"Release candidate · Dataset weeks {start}–{end} · IST"
    if page == "Experiment Lab":
        scope = "Fixed scope · Full post-launch experiment · Intent to treat"
    elif page == "Demand Forecast":
        scope = "Fixed scope · All cities and groups · Four weeks after the dataset ends"
    hero(page, PAGES[page], scope)
    if page == "Experiment Lab":
        experiment(data)
        return
    if page == "Demand Forecast":
        demand_forecast(data)
        return
    metrics = summarize(filters, page != "Unit Economics")
    if page in {"Executive Overview", "Customer Behaviour"} and metrics["distinct_customers"] is None:
        st.info(f"Exact customer counts and repeat rate are unavailable for weeks {start}–{end}. "
                "Overlapping exact counts for arbitrary ranges can expose very small groups. "
                "Choose a range aligned to the four-week blocks shown in the sidebar. "
                "Order and financial KPIs still use your selected weeks.")
    selected = filter_operations(operations, filters)
    if page == "Executive Overview":
        overview(selected, filters, metrics, summarize, calendar, filters.weeks, data, public=True)
    elif page == "Unit Economics":
        economics(selected, filters, metrics, summarize, calendar, data, public=True)
    else:
        customer(metrics, data)
        daytime_behaviour(data)


if __name__ == "__main__":
    main()
