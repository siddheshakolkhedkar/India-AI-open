"""Standalone release candidate. Run with Streamlit from the release directory."""

import sys
from pathlib import Path

import streamlit as st

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dashboard.bonus_views import daytime_behaviour, demand_forecast
from dashboard.chat_widget import render_chat_widget
from dashboard.components import CSS, hero
from dashboard.landing import landing_page
from dashboard.metrics import Filters, filter_operations
from dashboard.public_data import ASSETS, ROOT, load_public_dataset, public_metrics
from dashboard.views import customer, economics, experiment, overview


REPO_ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    "Executive Overview": "Demand, profitability, and delivery performance across the network.",
    "Unit Economics": "Revenue, shared costs, and city contribution.",
    "Experiment Lab": "Published treatment effects, balance checks, and changes over time.",
    "Customer Behaviour": "Released customer counts and fixed-scope night retention.",
    "Demand Forecast": "Compare expected night demand and contribution with the break-even threshold.",
}
NAV_ITEMS = ["Home", *PAGES.keys()]


@st.cache_data(show_spinner=False)
def data(filename):
    return load_public_dataset(filename)


@st.cache_data(show_spinner=False, max_entries=128)
def summarize(filters, include_customers=True):
    return public_metrics(data("operations.parquet"), data("customer_counts.parquet"),
                          data("store_costs_by_week.parquet"), filters, include_customers)


def _read_pdf(filename: str) -> bytes | None:
    path = REPO_ROOT / filename
    return path.read_bytes() if path.is_file() else None


def set_page(target: str) -> None:
    st.session_state["release_page"] = target


def render_top_nav(active_page: str) -> None:
    """Render clean horizontal top bar with black pill nav buttons and Reports dropdown."""
    with st.container(key="top_nav"):
        cols = st.columns([1.45, 0.85, 1.35, 1.15, 1.15, 1.35, 1.2, 0.95], gap="small")
        with cols[0]:
            st.markdown(
                '<div class="brand"><div class="brand-name">Zippto</div>'
                '<div class="brand-sub">Night Owl</div></div>',
                unsafe_allow_html=True,
            )
        for col, name in zip(cols[1:7], NAV_ITEMS):
            is_active = name == active_page
            label = f"● {name}" if is_active else name
            with col:
                st.button(
                    label,
                    key=f"top_nav_{name}",
                    type="primary" if is_active else "secondary",
                    width="stretch",
                    on_click=set_page,
                    args=(name,),
                )
        with cols[7]:
            with st.popover("Reports", width="stretch"):
                st.markdown("**Executive Documents**")
                st.caption("Download the validated PDF reports.")
                cfo_bytes = _read_pdf("Zippto_CFO_Memo.pdf")
                report_bytes = _read_pdf("Zippto_Business_Report.pdf")
                if cfo_bytes is not None:
                    st.download_button(
                        "CFO Memo (PDF)",
                        data=cfo_bytes,
                        file_name="Zippto_CFO_Memo.pdf",
                        mime="application/pdf",
                        key="nav_download_cfo",
                        width="stretch",
                    )
                if report_bytes is not None:
                    st.download_button(
                        "Business Report (PDF)",
                        data=report_bytes,
                        file_name="Zippto_Business_Report.pdf",
                        mime="application/pdf",
                        key="nav_download_report",
                        width="stretch",
                    )


def render_filter_bar(operations, first: int, last: int, defaults: dict, page: str):
    """Render compact horizontal filter toolbar directly above analytical content."""
    with st.container(key="filter_bar"):
        c_city, c_week, c_band, c_group, c_reset = st.columns([1.4, 1.5, 1.0, 1.05, 0.7], gap="small")
        with c_city:
            cities = st.multiselect(
                "City", sorted(operations.city.unique()), key="release_cities", placeholder="All cities"
            )
        with c_week:
            start, end = st.slider("Dataset week range", first, last, key="release_weeks")
        with c_band:
            band = st.selectbox("Hour band (IST)", ["All IST hours", "Night", "Day"], key="release_band")
        with c_group:
            group = st.selectbox("Experiment group", ["All groups", "Free delivery", "Control"], key="release_group")
        with c_reset:
            st.button("Reset", on_click=st.session_state.update, args=(defaults,), width="stretch")
        if page in {"Executive Overview", "Customer Behaviour"}:
            st.caption("For exact customer KPIs, align weeks to four-week blocks (start 1, 5, 9, 13; end 4, 8, 12, 16).")
    return cities, start, end, band, group


def main():
    st.set_page_config(page_title="Zippto Night Owl", layout="wide", initial_sidebar_state="collapsed")
    st.markdown(CSS, unsafe_allow_html=True)
    if any(not (ROOT / filename).is_file() for filename in ASSETS):
        st.error("Release assets are missing. Start Streamlit from the prepared release directory.")
        return

    operations = data("operations.parquet")
    calendar = data("store_costs_by_week.parquet")
    first = int(operations.week_number.min())
    last = int(operations.week_number.max())
    launch = int(operations.loc[operations.is_post_launch, "week_number"].min())
    defaults = {
        "release_cities": [],
        "release_weeks": (launch, last),
        "release_band": "All IST hours",
        "release_group": "All groups",
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    st.session_state.setdefault("release_page", "Home")
    if st.session_state["release_page"] not in NAV_ITEMS:
        st.session_state["release_page"] = "Home"

    page = st.session_state["release_page"]
    render_top_nav(page)

    if page == "Home":
        landing_page(set_page)
    else:
        cities, start, end, band, group = render_filter_bar(operations, first, last, defaults, page)

        filters = Filters(
            cities=tuple(sorted(cities)) or None,
            weeks=tuple(range(start, end + 1)),
            time_bands=None if band == "All IST hours" else (band,),
            experiment_groups={"All groups": None, "Free delivery": ("free_delivery",), "Control": ("control",)}[group],
        )
        scope = f"Release candidate · Dataset weeks {start}–{end} · IST"
        if page == "Experiment Lab":
            scope = "Fixed scope · Full post-launch experiment · Intent to treat"
        elif page == "Demand Forecast":
            scope = "Fixed scope · All cities and groups · Four weeks after the dataset ends"
        hero(page, PAGES[page], scope)

        if page == "Experiment Lab":
            experiment(data)
        elif page == "Demand Forecast":
            demand_forecast(data)
        else:
            metrics = summarize(filters, page != "Unit Economics")
            if page in {"Executive Overview", "Customer Behaviour"} and metrics["distinct_customers"] is None:
                st.info(
                    f"Exact customer counts and repeat rate are unavailable for weeks {start}–{end}. "
                    "Overlapping exact counts for arbitrary ranges can expose very small groups. "
                    "Choose a range aligned to the four-week blocks shown above. "
                    "Order and financial KPIs still use your selected weeks."
                )
            selected = filter_operations(operations, filters)
            if page == "Executive Overview":
                overview(selected, filters, metrics, summarize, calendar, filters.weeks, data, public=True)
            elif page == "Unit Economics":
                economics(selected, filters, metrics, summarize, calendar, data, public=True)
            else:
                customer(metrics, data)
                daytime_behaviour(data)

    render_chat_widget(data, summarize)


if __name__ == "__main__":
    main()
