"""Backtest and forecast aggregate night demand using the private analytical database."""

import duckdb
import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing, Holt

from src.business_questions import markdown_table
from src.experiment import LAUNCH, POST_WEEKS
from src.pipeline import DATABASE_PATH, PROJECT_ROOT


REPORTS = PROJECT_ROOT / "reports"
WEEK = 7
FORECAST_DAYS = 28
INITIAL_TRAIN_DAYS = 28
BOOTSTRAP_PATHS = 20_000
BOOTSTRAP_SEED = 20261226
MODELS = {
    "seasonal_naive": "Seasonal naïve (7 days)",
    "moving_average": "Trailing 7-day moving average",
    "holt_winters": "Holt–Winters additive weekly",
    "damped_trend": "Damped trend smoothing",
}
QUANTILES = {"lower_95": 0.025, "lower_80": 0.10, "upper_80": 0.90, "upper_95": 0.975}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_history(connection):
    days = POST_WEEKS * WEEK
    historical = connection.execute("""
        WITH calendar AS (
            SELECT CAST(? AS DATE) + day::INTEGER AS date_ist FROM range(?) AS d(day)
        ), demand AS (
            SELECT order_date AS date_ist, count(*) AS actual_orders
            FROM clean.orders WHERE is_post_launch AND is_night GROUP BY order_date
        )
        SELECT c.date_ist, coalesce(d.actual_orders, 0) AS actual_orders
        FROM calendar c LEFT JOIN demand d USING (date_ist) ORDER BY c.date_ist
    """, [LAUNCH, days]).df()
    totals = connection.execute("""
        SELECT delivered_orders, enabled_store_nights, total_variable_cm, total_fixed_store_cost,
            current_orders_per_store_night, avg_variable_cm_per_order, fixed_cost_per_store_night,
            break_even_orders_per_store_night
        FROM analytics.night_break_even WHERE scope = 'Overall'
    """).df().iloc[0]
    daily_costs = connection.execute("""
        SELECT operating_date AS date_ist, count(*) AS enabled_store_nights,
            sum(night_orders) AS phase4_orders, sum(fixed_store_cost) AS fixed_cost
        FROM analytics.store_night_economics GROUP BY operating_date ORDER BY operating_date
    """).df()
    configured_stores, configured_cost, raw_total = connection.execute("""
        SELECT (SELECT count(*) FROM clean.stores WHERE night_enabled),
            (SELECT try_cast(night_store_cost_per_store_per_night_inr::VARCHAR AS DECIMAL(18, 6))
             FROM raw.cost_sheet),
            (SELECT count(*) FROM clean.orders WHERE is_post_launch AND is_night)
    """).fetchone()
    expected_dates = pd.date_range(LAUNCH, periods=days, freq="D")
    require(pd.DatetimeIndex(historical.date_ist).equals(expected_dates)
            and pd.DatetimeIndex(daily_costs.date_ist).equals(expected_dates), "History is not the complete Phase 4 calendar")
    require(np.array_equal(historical.actual_orders, daily_costs.phase4_orders)
            and historical.actual_orders.sum() == totals.delivered_orders == raw_total,
            "Historical demand differs from Phase 4 or cleaned orders")
    require(configured_stores > 0 and configured_cost > 0
            and daily_costs.enabled_store_nights.eq(configured_stores).all()
            and daily_costs.fixed_cost.eq(float(configured_cost) * configured_stores).all()
            and daily_costs.enabled_store_nights.sum() == totals.enabled_store_nights
            and daily_costs.fixed_cost.sum() == totals.total_fixed_store_cost
            and float(configured_cost) == totals.fixed_cost_per_store_night,
            "Fixed costs or eligible store count disagree with the Phase 4 calendar")
    require(totals.avg_variable_cm_per_order > 0 and
            np.isclose(totals.fixed_cost_per_store_night / totals.avg_variable_cm_per_order,
                       totals.break_even_orders_per_store_night), "Phase 4 break-even does not reconcile")
    return historical, totals, configured_stores


def fit_model(model, values):
    if model == "holt_winters":
        estimator = ExponentialSmoothing(values, trend="add", seasonal="add", seasonal_periods=WEEK,
                                         initialization_method="estimated")
    elif model == "damped_trend":
        estimator = Holt(values, damped_trend=True, initialization_method="estimated")
    else:
        return None
    fitted = estimator.fit(optimized=True)
    require(fitted.mle_retvals.success, f"{MODELS[model]} optimization failed on {len(values)} observations")
    return fitted


def baseline_paths(model, values, errors):
    """Update the lagged buffer with each predicted realization, including simulated errors."""
    paths = np.empty((WEEK + len(errors), errors.shape[1]), dtype=float)
    paths[:WEEK] = values[-WEEK:, None]
    for index, innovation in enumerate(errors, start=WEEK):
        lag = paths[index - WEEK:index]
        prediction = lag[0] if model == "seasonal_naive" else lag.mean(axis=0)
        paths[index] = np.maximum(0, prediction + innovation)
    return paths[WEEK:]


def predict(model, values, fitted, days):
    forecast = (baseline_paths(model, values, np.zeros((days, 1)))[:, 0] if fitted is None
                else np.maximum(0, np.asarray(fitted.forecast(days))))
    require(forecast.shape == (days,) and np.isfinite(forecast).all(), f"Malformed forecast for {model}")
    return forecast


def backtest(values, dates):
    records = []
    for model, label in MODELS.items():
        fits = {origin: fit_model(model, values[:origin])
                for origin in range(INITIAL_TRAIN_DAYS, len(values), WEEK)}
        for horizon in (7, 14, 28):
            origins = [origin for origin in fits if origin + horizon <= len(values)]
            actual = np.concatenate([values[origin:origin + horizon] for origin in origins])
            predicted = np.concatenate([predict(model, values[:origin], fits[origin], horizon) for origin in origins])
            errors = actual - predicted
            require(actual.sum() > 0, "WAPE denominator is zero")
            records.append(dict(
                model=model, label=label, horizon_days=horizon,
                evaluation="expanding_window" if horizon < 28 else "one_shot_holdout",
                origins=len(origins), first_train_end=dates[origins[0] - 1].date(),
                last_train_end=dates[origins[-1] - 1].date(), scored_predictions=len(actual),
                mae=np.abs(errors).mean(), rmse=np.sqrt(np.square(errors).mean()),
                wape_pct=100 * np.abs(errors).sum() / actual.sum(),
            ))
    scores = pd.DataFrame(records)
    selection = (scores.loc[scores.horizon_days.isin((7, 14))]
                 .groupby("model", as_index=False).agg(selection_wape_pct=("wape_pct", "mean"),
                                                      selection_mae=("mae", "mean"))
                 .sort_values(["selection_wape_pct", "selection_mae", "model"]).reset_index(drop=True))
    selection["selection_rank"] = selection.index + 1
    winner = selection.iloc[0].model
    scores = scores.merge(selection, on="model", validate="many_to_one")
    scores["selected"] = scores.model.eq(winner)
    return scores.sort_values(["selection_rank", "horizon_days"]), winner


def simulate(model, values, fitted):
    if fitted is None:
        preceding_weeks = np.lib.stride_tricks.sliding_window_view(values[:-1], WEEK)
        baseline = preceding_weeks[:, 0] if model == "seasonal_naive" else preceding_weeks.mean(axis=1)
        residuals = (values[WEEK:] - baseline)[WEEK:]
    else:
        residuals = np.asarray(fitted.resid)[2 * WEEK:]
    require(len(residuals) >= 2 * WEEK and len(residuals) % WEEK == 0 and np.isfinite(residuals).all(),
            "Bootstrap needs complete and finite residual weeks")
    # All weeks start on the same weekday. Sample complete blocks to retain within-week dependence.
    blocks = (residuals - residuals.mean()).reshape(-1, WEEK)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = rng.integers(len(blocks), size=(BOOTSTRAP_PATHS, FORECAST_DAYS // WEEK))
    errors = blocks[draws].reshape(BOOTSTRAP_PATHS, FORECAST_DAYS).T
    paths = (baseline_paths(model, values, errors) if fitted is None else
             np.asarray(fitted.simulate(FORECAST_DAYS, anchor="end", repetitions=BOOTSTRAP_PATHS,
                                        error="add", random_errors=errors)))
    return np.maximum(0, paths)


def forecast_frames(historical, predictions, paths, totals, stores):
    dates = pd.date_range(historical.date_ist.iloc[-1] + pd.Timedelta(days=1), periods=FORECAST_DAYS, freq="D")
    future = pd.DataFrame({"date_ist": dates, "forecast_orders": predictions})
    for label, probability in QUANTILES.items():
        future[label] = np.quantile(paths, probability, axis=1)
    history = historical.assign(series="actual")
    daily = pd.concat([history, future.assign(series="forecast")], ignore_index=True)
    daily["actual_orders"] = daily.actual_orders.astype("Int64")
    daily["break_even_orders"] = stores * totals.break_even_orders_per_store_night
    daily["enabled_store_nights"] = stores

    weeks = future.groupby(np.arange(len(future)) // WEEK, sort=True)
    weekly = weeks.agg(week_start_ist=("date_ist", "min"), week_end_ist=("date_ist", "max"),
                       forecast_orders=("forecast_orders", "sum"))
    weekly.insert(0, "forecast_week", np.arange(1, len(weekly) + 1))
    weekly_paths = paths.reshape(len(weekly), WEEK, BOOTSTRAP_PATHS).sum(axis=1)
    weekly["enabled_store_nights"] = stores * WEEK
    weekly["orders_per_enabled_store_night"] = weekly.forecast_orders / weekly.enabled_store_nights
    weekly["break_even_orders_per_enabled_store_night"] = totals.break_even_orders_per_store_night
    weekly["break_even_orders"] = weekly.enabled_store_nights * totals.break_even_orders_per_store_night
    weekly["order_gap_to_break_even"] = weekly.break_even_orders - weekly.forecast_orders
    weekly["expected_variable_contribution_inr"] = weekly.forecast_orders * totals.avg_variable_cm_per_order
    weekly["fixed_store_expenses_inr"] = weekly.enabled_store_nights * totals.fixed_cost_per_store_night
    weekly["projected_final_contribution_inr"] = (weekly.expected_variable_contribution_inr
                                                 - weekly.fixed_store_expenses_inr)
    for label, probability in QUANTILES.items():
        weekly[label] = np.quantile(weekly_paths, probability, axis=1)
        weekly[f"final_contribution_{label}_inr"] = (weekly[label] * totals.avg_variable_cm_per_order
                                                    - weekly.fixed_store_expenses_inr)
    return daily, weekly, weekly_paths


def validate(daily, weekly, weekly_paths, paths, scores, totals, stores):
    checks = []

    def check(condition, description):
        require(condition, description)
        checks.append(description)

    history, future = daily.loc[daily.series.eq("actual")], daily.loc[daily.series.eq("forecast")]
    check(len(history) == POST_WEEKS * WEEK and history.actual_orders.sum() == totals.delivered_orders,
          "All 56 historical dates and daily counts match the Phase 4 store-night calendar and clean deliveries.")
    check(len(future) == FORECAST_DAYS
          and pd.DatetimeIndex(daily.date_ist).equals(pd.date_range(LAUNCH, periods=len(daily), freq="D")),
          "Forecast covers the next 28 contiguous dates with no historical overlap.")
    check(paths.shape == (FORECAST_DAYS, BOOTSTRAP_PATHS) and np.isfinite(paths).all() and (paths >= 0).all(),
          "All simulated demand is finite and nonnegative.")
    for frame, name in ((future, "Daily"), (weekly, "Weekly")):
        bounds = frame[["lower_95", "lower_80", "forecast_orders", "upper_80", "upper_95"]].to_numpy()
        check(np.isfinite(bounds).all() and (bounds >= 0).all() and (np.diff(bounds, axis=1) >= 0).all(),
              f"{name} demand is nonnegative and the 80% and 95% bands are ordered around the point forecast.")
    check(len(weekly) == 4 and np.allclose(weekly.forecast_orders,
                                         future.forecast_orders.to_numpy().reshape(-1, WEEK).sum(axis=1))
          and np.allclose(weekly_paths.sum(axis=0), paths.sum(axis=0))
          and all(np.array_equal(weekly[label], np.quantile(weekly_paths, probability, axis=1))
                  for label, probability in QUANTILES.items()),
          "Four weekly points reconcile to daily forecasts and weekly bands reconcile to simulated weekly totals.")
    check(np.allclose(weekly.projected_final_contribution_inr,
                      -weekly.order_gap_to_break_even * totals.avg_variable_cm_per_order)
          and weekly.enabled_store_nights.sum() == stores * FORECAST_DAYS,
          "Fixed costs, projected contribution and break-even gaps reconcile.")
    check(scores.groupby("horizon_days").origins.first().to_dict() == {7: 4, 14: 3, 28: 1}
          and np.isfinite(scores[["mae", "rmse", "wape_pct"]]).all().all(),
          "All four models have finite scores on the same rolling origins and the 28-day holdout.")
    return checks


def render_report(daily, weekly, weekly_paths, scores, winner, totals, stores, checks):
    def band(row, level):
        return f"{row[f'lower_{level}']:,.0f}–{row[f'upper_{level}']:,.0f}"

    comparison = []
    for model, results in scores.groupby("label", sort=False):
        summary = [f"{r.mae:,.2f} / {r.rmse:,.2f} / {r.wape_pct:.2f}%" for r in results.itertuples()]
        comparison.append((model, *summary, f"{results.selection_wape_pct.iloc[0]:.2f}%"))
    weekly_rows = []
    for w in weekly.to_dict("records"):
        weekly_rows.append((w["week_start_ist"].date().isoformat(), f"{w['forecast_orders']:,.1f}", band(w, 80),
                            band(w, 95), f"{w['orders_per_enabled_store_night']:.2f}",
                            f"{w['expected_variable_contribution_inr']:,.2f}", f"{w['fixed_store_expenses_inr']:,.2f}",
                            f"{w['projected_final_contribution_inr']:,.2f}", f"{w['order_gap_to_break_even']:,.1f}"))
    total_band = np.quantile(weekly_paths.sum(axis=0), list(QUANTILES.values()))
    total = weekly.forecast_orders.sum()
    fixed = weekly.fixed_store_expenses_inr.sum()
    gap = weekly.order_gap_to_break_even.sum()
    lower_cm, upper_cm = total_band[[0, 3]] * totals.avg_variable_cm_per_order - fixed
    lines = [
        "# Four-week night demand forecast",
        "",
        f"**{MODELS[winner]}** forecasts **{total:,.1f} night deliveries** from "
        f"{daily.loc[daily.series.eq('forecast'), 'date_ist'].min().date()} through {daily.date_ist.max().date()} IST, "
        "the four weeks immediately after the dataset ends. "
        f"The approximate 95% interval for the full period is {total_band[0]:,.0f}–{total_band[3]:,.0f}. "
        f"Expected final contribution is INR {weekly.projected_final_contribution_inr.sum():,.2f} "
        f"(demand-only 95% interval INR {lower_cm:,.2f} to {upper_cm:,.2f}).",
        "",
        "## Backtest and model selection",
        "",
        f"Training data covers {len(daily) - FORECAST_DAYS} calendar dates and {totals.delivered_orders:,.0f} deliveries "
        "using the official IST night window [00:00, 04:00). The first forecast origin uses 28 training days. "
        "Subsequent origins expand the training set by seven days, with four origins for 7-day forecasts and "
        "three for 14-day forecasts. Each forecast uses only observations available at its origin.",
        "",
        "Metrics below are MAE / RMSE in orders and WAPE in percent. Errors are pooled across predictions within "
        "each horizon. WAPE divides absolute errors by actual order volume. Selection gives equal weight to 7-day "
        "and 14-day WAPE, with mean MAE breaking ties. The one-shot 28-day holdout uses the first 28 days to predict "
        "the final 28. Its score is excluded from selection. Its dates overlap the shorter evaluations, so it is "
        "a long-horizon sensitivity check with one origin.",
        "",
        markdown_table(("Model", "7 days", "14 days", "28-day holdout", "Selection WAPE"), comparison),
        "",
        "The trailing average forecasts recursively using the previous seven actual or forecast days. Seasonal naïve "
        "repeats the last observed week. Holt–Winters models an additive trend and weekly seasonality, and damped "
        "Holt smoothing models level and a damped trend without a seasonal term.",
        "",
        "## Weekly forecasts and financial projection",
        "",
        markdown_table(("Week starting IST", "Orders", "80% PI", "95% PI", "Orders/store-night", "Variable CM (INR)",
                        "Fixed cost (INR)", "Final CM (INR)", "Orders short of break-even"), weekly_rows),
        "",
        f"All {stores} enabled stores are assumed to operate every night, at INR "
        f"{totals.fixed_cost_per_store_night:,.2f} fixed cost per store-night. Each delivery earns the observed "
        f"Phase 4 average of INR {totals.avg_variable_cm_per_order:,.2f} in variable contribution. Historical demand "
        f"was {totals.current_orders_per_store_night:.2f} orders per store-night. The break-even threshold is "
        f"{totals.break_even_orders_per_store_night:.2f} per store-night, or {weekly.break_even_orders.iloc[0]:,.1f} "
        f"orders per week. Over four weeks the forecast is {abs(gap):,.1f} orders "
        f"{'below' if gap >= 0 else 'above'} break-even.",
        f"Four-week variable contribution is INR {weekly.expected_variable_contribution_inr.sum():,.2f} "
        f"and fixed expenses are INR {fixed:,.2f}.",
        "",
        "The projections assume unchanged operations, offer policy, store coverage and per-order economics. "
        "Store-night expenses include idle nights. Financial bands in the weekly CSV apply these fixed assumptions "
        "to demand uncertainty.",
        "",
        "## Prediction intervals and limitations",
        "",
        f"The selected model is refit on all observations. {BOOTSTRAP_PATHS:,} simulated paths resample centered "
        "one-step residuals in weekday-aligned seven-day blocks after a two-week warm-up. The simulation carries "
        "each path forward through the fitted model. Demand is bounded below by zero. Weekly intervals use "
        "quantiles of simulated weekly totals. The full-period interval uses simulated four-week totals.",
        "",
        "There are eight observed weeks and six resampling blocks. Intervals are approximate and conditional on "
        "the fitted model and historical conditions. They omit parameter and model-selection uncertainty and "
        "cannot capture unobserved holiday effects, structural changes, offer changes or much persistence beyond "
        "the week-long residual blocks. Rolling backtest origins also share observations.",
        "Only six first-week trajectories are available from the empirical blocks. The 80% and 95% bounds "
        "can coincide when both levels reach the same block extrema.",
        "",
        "## Dashboard data and validation",
        "",
        "`daily_forecast.csv` distinguishes historical and forecast dates and includes the daily break-even "
        "reference. `weekly_forecast.csv` contains demand bands and financial projections. "
        "`forecast_model_comparison.csv` contains unrounded backtest metrics and model selection rank.",
        "",
        *(f"- {check}" for check in checks),
        "",
    ]
    return "\n".join(lines)


def main():
    with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
        historical, totals, stores = load_history(connection)
    values = historical.actual_orders.to_numpy(dtype=float)
    scores, winner = backtest(values, historical.date_ist)
    fitted = fit_model(winner, values)
    points = predict(winner, values, fitted, FORECAST_DAYS)
    paths = simulate(winner, values, fitted)
    daily, weekly, weekly_paths = forecast_frames(historical, points, paths, totals, stores)
    checks = validate(daily, weekly, weekly_paths, paths, scores, totals, stores)
    report = render_report(daily, weekly, weekly_paths, scores, winner, totals, stores, checks)
    for name, frame in (("daily_forecast", daily), ("weekly_forecast", weekly), ("forecast_model_comparison", scores)):
        frame.to_csv(REPORTS / f"{name}.csv", index=False, lineterminator="\n")
    (REPORTS / "demand_forecast.md").write_text(report, encoding="utf-8")
    print(f"Selected {MODELS[winner]}. Generated daily, weekly and backtest reports.")
    for check in checks:
        print(f"PASS: {check}")


if __name__ == "__main__":
    main()
