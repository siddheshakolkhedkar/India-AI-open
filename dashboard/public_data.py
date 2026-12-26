"""Allowlisted release assets and exact customer KPI lookups."""

from pathlib import Path

import pandas as pd

from dashboard.metrics import calculate_metrics


ROOT = Path(__file__).resolve().parents[1] / "data" / "dashboard"
CUSTOMER_BOUNDARIES = (1, 5, 9, 13, 17)
STATISTICS = ("randomization_balance.csv", "treatment_effects.csv", "experiment_sensitivity.csv",
              "weekly_experiment.csv", "retention_cohorts.csv", "novelty_tests.csv")
BONUS_ASSETS = ("daytime_behaviour.csv", "daily_forecast.csv", "weekly_forecast.csv", "forecast_model_comparison.csv")
ASSETS = ("operations.parquet", "customer_counts.parquet", "store_costs_by_week.parquet",
          "break_even.parquet", "demand_sensitivity.parquet", *STATISTICS, *BONUS_ASSETS)


def load_public_dataset(name: str) -> pd.DataFrame:
    if name not in ASSETS:
        raise ValueError(f"Unknown release dataset {name!r}")
    path = ROOT / name
    return pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)


def public_metrics(operations, counts, calendar, filters, include_customers=True):
    if filters.stores is not None or filters.hours is not None or (include_customers and filters.post_launch is not None):
        raise ValueError("Use explicit week ranges and IST day/night bands for release selections")
    if filters.weeks and sorted(set(filters.weeks)) != list(range(min(filters.weeks), max(filters.weeks) + 1)):
        raise ValueError("Release week ranges must be contiguous")
    totals = (0, 0)
    available = not include_customers or not any(
        values == () for values in (filters.weeks, filters.cities, filters.time_bands, filters.experiment_groups)
    )

    if include_customers and available:
        start = min(filters.weeks) if filters.weeks else int(operations.week_number.min())
        end = max(filters.weeks) if filters.weeks else int(operations.week_number.max())
        available = start in CUSTOMER_BOUNDARIES and end + 1 in CUSTOMER_BOUNDARIES
        if available:
            band = filters.time_bands[0] if filters.time_bands and len(filters.time_bands) == 1 else "All"
            mask = counts.week_from.eq(start) & counts.week_to.eq(end) & counts.time_band.eq(band)
            if filters.cities is not None:
                mask &= counts.city.isin(filters.cities)
            if filters.experiment_groups is not None:
                mask &= counts.experiment_group.isin(filters.experiment_groups)
            totals = tuple(int(v) for v in counts.loc[mask, ["distinct_customers", "repeat_customers"]].sum())
    elif include_customers:
        available = True  # Explicitly empty filters have no customers.

    metrics = calculate_metrics(operations, None, calendar, filters, customer_totals=totals)
    if not available:
        metrics.update(distinct_customers=None, repeat_customers=None, repeat_rate=None)
    return metrics
