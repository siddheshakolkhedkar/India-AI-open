"""Aggregate dashboard KPIs in the selected delivery context."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


NIGHT_HOURS = frozenset(range(4))
EXPERIMENT_GROUPS = frozenset({"control", "free_delivery"})
MONEY_COLUMNS = (
    "gmv", "net_gmv", "refund_amount", "discount", "delivery_fee", "net_revenue",
    "rider_cost", "packaging_cost", "variable_cm", "allocated_store_cost", "allocated_contribution",
)


@dataclass(frozen=True)
class Filters:
    """None selects all values for a dimension. An empty tuple selects none."""

    cities: tuple[str, ...] | None = None
    stores: tuple[str, ...] | None = None
    weeks: tuple[int, ...] | None = None
    hours: tuple[int, ...] | None = None
    time_bands: tuple[str, ...] | None = None
    experiment_groups: tuple[str, ...] | None = None
    post_launch: bool | None = None


def _geography_and_weeks(frame: pd.DataFrame, filters: Filters) -> pd.Series:
    selected = pd.Series(True, index=frame.index)
    for column, values in (("city", filters.cities), ("store_id", filters.stores), ("week_number", filters.weeks)):
        if values is not None:
            selected &= frame[column].isin(values)
    return selected


def filter_operations(frame: pd.DataFrame, filters: Filters) -> pd.DataFrame:
    selected = _geography_and_weeks(frame, filters)
    for column, values in (("order_hour", filters.hours), ("time_band", filters.time_bands),
                           ("experiment_group", filters.experiment_groups)):
        if values is not None:
            selected &= frame[column].isin(values)
    if filters.post_launch is not None:
        selected &= frame["is_post_launch"].eq(filters.post_launch)
    return frame.loc[selected]


def customer_counts(patterns: pd.DataFrame, cell_ids: pd.Series) -> tuple[int, int]:
    """Return exact active and repeat counts, weighting each pattern by its multiplicity."""
    if patterns.empty or cell_ids.empty:
        return 0, 0
    activities = patterns["activity_codes"]
    sizes = activities.map(len).to_numpy(dtype=np.int64)
    codes = np.concatenate(activities.to_numpy()).astype(np.int64, copy=False)
    matches = np.isin(codes // 2, cell_ids.to_numpy())
    orders = np.add.reduceat((1 + codes % 2) * matches, np.cumsum(sizes) - sizes)
    weights = patterns["multiplicity"].to_numpy(dtype=np.int64)
    return int(weights[orders > 0].sum()), int(weights[orders > 1].sum())


def idle_store_cost(store_nights: pd.DataFrame, filters: Filters):
    """Return idle costs included in the KPI and costs left unassigned by filters."""
    hours = NIGHT_HOURS if filters.hours is None else NIGHT_HOURS.intersection(filters.hours)
    groups = EXPERIMENT_GROUPS if filters.experiment_groups is None else EXPERIMENT_GROUPS.intersection(
        filters.experiment_groups
    )
    if (filters.post_launch is False or not hours or not groups
        or (filters.time_bands is not None and "Night" not in filters.time_bands)):
        return 0, 0
    selected = _geography_and_weeks(store_nights, filters) & store_nights["zero_order_flag"]
    total = store_nights.loc[selected, "fixed_store_cost"].sum()
    if hours == NIGHT_HOURS and groups == EXPERIMENT_GROUPS:
        return total, 0
    return 0, total


def calculate_metrics(
    operations: pd.DataFrame, patterns: pd.DataFrame, store_nights: pd.DataFrame, filters: Filters = Filters(),
    *, customer_totals: tuple[int, int] | None = None,
) -> dict:
    """Return additive totals, weighted ratios, and exact selected customer counts."""
    selected = filter_operations(operations, filters)
    total_orders = int(selected["delivered_orders"].sum())
    on_time = int(selected["on_time_orders"].sum())
    night_orders = int(selected.loc[selected["time_band"].eq("Night"), "delivered_orders"].sum())
    amounts = {column: selected[column].sum() for column in MONEY_COLUMNS}
    active, repeat = customer_counts(patterns, selected["cell_id"]) if customer_totals is None else customer_totals
    idle, unassigned = idle_store_cost(store_nights, filters)
    contribution = amounts["allocated_contribution"] - idle

    def ratio(numerator, denominator):
        return numerator / denominator if denominator else None

    return {
        **amounts,
        "delivered_orders": total_orders,
        "on_time_orders": on_time,
        "night_orders": night_orders,
        "distinct_customers": active,
        "repeat_customers": repeat,
        "idle_store_cost": idle,
        "unassigned_idle_store_cost": unassigned,
        "total_fixed_store_cost": amounts["allocated_store_cost"] + idle,
        "final_contribution": contribution,
        "aov": ratio(amounts["gmv"], total_orders),
        "contribution_per_order": ratio(contribution, total_orders),
        "repeat_rate": ratio(repeat, active),
        "on_time_rate": ratio(on_time, total_orders),
        "refund_rate": ratio(amounts["refund_amount"], amounts["gmv"]),
        "variable_contribution_per_order": ratio(amounts["variable_cm"], total_orders),
        "night_order_share": ratio(night_orders, total_orders),
    }
