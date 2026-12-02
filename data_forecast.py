"""Backtested daily GMV forecasts for the Olist dashboard.

Target is gross merchandise value by purchase date: item price summed per
order, every order status included. Trains on every complete day of the
extract up to 2018-08-20, then forecasts 41 days (2018-08-21 to 2018-09-30) so
calendar September is fully covered. The truncated extract tail is deleted
before training. Compares simple daily models on a recent backtest and on a
Sep-Nov 2017 annual holdout, then ranks them by recent WAPE. Also reads daily
order value by status from the raw orders, so canceled and in-flight orders
can sit next to the forecast.

The dashboard's region and category filters narrow the series; a scope below
the volume floor keeps its history but gets no forecast, and the date picker is
never part of the target.

No Streamlit import. Run with: python data_forecast.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import warnings
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

LEADING_RUN = 14
MAX_TAIL_DAYS = 56
TAIL_THRESHOLD = 0.8
MIN_TRAIN_DAYS = 56
BACKTEST_FOLDS = 3
MIN_FOLD_DAYS = 7

# 41 days from the 2018-08-20 origin covers 2018-08-21 through 2018-09-30,
# so the calendar September total is fully inside the forecast.
HORIZON = 41

# Last day with real purchase records. Everything after is phantom rows
# (0-4 orders/day, no item rows) and is excluded at the query boundary.
EXTRACT_END = date(2018, 8, 29)

# Orders are grouped by what happened to them. Olist has no "returned" status:
# canceled and unavailable are the lost orders. A pending order older than
# PROCESSING_WINDOW days at the end of the data is stale, not in transit, so it
# is reported as unsolved.
STATUS_LAYERS = ("Delivered", "Unsolved", "Unavailable", "Canceled", "Processing")
PROCESSING_WINDOW = 30

# The only annual holdout the data can support: train through Aug 2017,
# test Sep-Nov 2017 (the one November with a Black Friday).
ANNUAL_TRAIN_END = date(2017, 8, 31)
ANNUAL_TEST_START = date(2017, 9, 1)
ANNUAL_TEST_END = date(2017, 11, 30)

ANNUAL_MEMBERS = ("ridge_annual", "seasonal_profile")

# These models need a prior year to fit. The 2016 data is empty, so the
# Sep-Nov 2017 holdout cannot score them fairly.
SKIP_ANNUAL_HOLDOUT = {"seasonal_profile", "year_over_year"}

# Forecast scope. The dashboard filter bar narrows the GMV series; these
# thresholds decide whether the narrowed series can carry a forecast at all.
# The window is the three backtest folds, so it measures the data the recent
# WAPE is computed on. Below one order a day the series is mostly zeros.
SCOPE_WINDOW_DAYS = BACKTEST_FOLDS * HORIZON
SCOPE_SOLID_ORDERS_PER_DAY = 5.0
SCOPE_THIN_ORDERS_PER_DAY = 1.0
SCOPE_SOLID_ZERO_SHARE = 0.10
SCOPE_THIN_ZERO_SHARE = 0.50

# The annual holdout needs enough selling days to mean anything; a category
# that barely existed in 2017 would otherwise post a wild percentage.
ANNUAL_MIN_SELLING_DAYS = 30


# --------------------------------------------------------------------------------------
# Series
# --------------------------------------------------------------------------------------


def incomplete_tail(series: pd.Series) -> int:
    """Count trailing days whose purchase records are missing from the extract.

    Each of the last days is compared with the median of the same weekday over
    the eight weeks before the final week; the trailing run that sits far below
    that level is the incomplete part.
    """
    if len(series) < MIN_TRAIN_DAYS + 14:
        return 0
    reference = series.iloc[-63:-7]
    baseline = reference.groupby(reference.index.weekday).median()
    cut = 0
    limit = min(MAX_TAIL_DAYS, len(series) - MIN_TRAIN_DAYS)
    for position in range(len(series) - 1, len(series) - 1 - limit, -1):
        stamp = series.index[position]
        level = float(baseline.get(stamp.weekday(), 0.0))
        if level <= 0:
            break
        if float(series.iloc[position]) < TAIL_THRESHOLD * level:
            cut += 1
        else:
            break
    return cut


CATEGORY_ENGLISH_SQL = """
    CASE
        WHEN p.product_category_name = 'portateis_cozinha_e_preparadores_de_alimentos'
            THEN 'portable kitchen appliances and food processors'
        WHEN p.product_category_name = 'pc_gamer' THEN 'gaming PC'
        WHEN pc.product_category_name_english IS NULL
            OR TRIM(pc.product_category_name_english) = '' THEN 'others'
        ELSE pc.product_category_name_english
    END
"""


def _category_items_sql(
    categories: tuple[str, ...], seller_filter: bool = False
) -> str:
    """Order-item sums for one category and/or seller selection.

    The CASE mirrors the Merged_raw_data_delivered view, so the filter values
    match the category options the dashboard offers ('others', 'gaming PC',
    'portable kitchen appliances and food processors'). A seller filter reads
    the `allowed_sellers` temp table, which the caller creates.
    """
    if not categories and not seller_filter:
        return ""
    clauses: list[str] = []
    joins = ""
    if categories:
        marks = ", ".join("?" * len(categories))
        joins = """
            LEFT JOIN Raw_products p ON p.product_id = oi.product_id
            LEFT JOIN Raw_product_category pc
                ON pc.product_category_name = p.product_category_name
        """
        clauses.append(f"{CATEGORY_ENGLISH_SQL} IN ({marks})")
    if seller_filter:
        clauses.append("oi.seller_id IN (SELECT seller_id FROM allowed_sellers)")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return f"""
        SELECT oi.order_id, SUM(CAST(oi.price AS REAL)) AS item_value
        FROM Raw_order_item oi
        {joins}
        {where}
        GROUP BY oi.order_id
    """


def _daily_totals(
    database_path: str | Path,
    states: tuple[str, ...],
    categories: tuple[str, ...],
    seller_ids: tuple[str, ...] = (),
) -> pd.DataFrame:
    """Daily GMV, imputed GMV and order count for one scope.

    The category filter works on item rows, the same basis the delivered view
    counts. An order only counts when it has an item in the selection, so
    payment-only orders lose their imputation instead of being attributed to a
    category they do not have. State filters go through Raw_customer and keep
    the payment imputation for canceled and unavailable orders.

    A seller filter keeps orders with items from the allowed sellers and orders
    with no item rows at all (which have no seller), so the same orders stay in
    the all-seller and filtered series.
    """
    state_clause = ""
    if states:
        marks = ", ".join("?" * len(states))
        state_clause = (
            " AND o.customer_id IN ("
            f"SELECT customer_id FROM Raw_customer WHERE customer_state IN ({marks}))"
        )

    seller_filter = bool(seller_ids)
    imputation = """
        SUM(
            CASE
                WHEN i.order_id IS NULL AND p.payment_value IS NOT NULL
                    AND o.order_id NOT IN (SELECT order_id FROM has_items) THEN
                    p.payment_value * CASE
                        WHEN p.payment_value < 100  THEN 0.743
                        WHEN p.payment_value < 150  THEN 0.830
                        WHEN p.payment_value < 200  THEN 0.851
                        WHEN p.payment_value < 300  THEN 0.869
                        WHEN p.payment_value < 500  THEN 0.893
                        WHEN p.payment_value < 1000 THEN 0.924
                        ELSE 0.947
                    END
                ELSE 0.0
            END
        )
    """
    if categories:
        items_sql = _category_items_sql(categories, seller_filter)
        imputed_sql = "SUM(0.0)"
        orders_sql = "COUNT(DISTINCT i.order_id)"
    else:
        items_sql = _category_items_sql((), seller_filter) or """
            SELECT order_id, SUM(CAST(price AS REAL)) AS item_value
            FROM Raw_order_item
            GROUP BY order_id
        """
        imputed_sql = imputation
        orders_sql = (
            "COUNT(DISTINCT CASE WHEN i.order_id IS NOT NULL "
            "OR (p.payment_value IS NOT NULL AND o.order_id NOT IN "
            "(SELECT order_id FROM has_items)) THEN o.order_id END)"
        )

    query = f"""
        WITH items AS ({items_sql}),
        pay AS (
            SELECT order_id, SUM(CAST(payment_value AS REAL)) AS payment_value
            FROM Raw_payments
            GROUP BY order_id
        ),
        has_items AS (SELECT DISTINCT order_id FROM Raw_order_item)
        SELECT
            date(o.order_purchase_timestamp) AS day,
            SUM(COALESCE(i.item_value, 0.0)) AS item_value,
            {imputed_sql} AS imputed_value,
            {orders_sql} AS orders
        FROM Raw_orders o
        LEFT JOIN items i ON i.order_id = o.order_id
        LEFT JOIN pay p ON p.order_id = o.order_id
        WHERE o.order_purchase_timestamp < '2018-08-30 00:00:00'{state_clause}
        GROUP BY 1
        ORDER BY 1
    """
    # Category placeholders live in the items CTE, which reads before the
    # WHERE clause, so their parameters bind first.
    params = [*categories, *states]
    with sqlite3.connect(database_path) as connection:
        if seller_filter:
            connection.execute(
                "CREATE TEMP TABLE IF NOT EXISTS allowed_sellers "
                "(seller_id TEXT PRIMARY KEY)"
            )
            connection.executemany(
                "INSERT OR IGNORE INTO allowed_sellers (seller_id) VALUES (?)",
                [(seller,) for seller in seller_ids],
            )
        return pd.read_sql_query(
            query, connection, params=params, parse_dates=["day"]
        )


def build_sales_series(
    database_path: str | Path,
    states: tuple[str, ...] = (),
    categories: tuple[str, ...] = (),
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """Daily GMV by purchase date for one dashboard scope, trimmed for gaps.

    Value is the item price of every order, all statuses. Orders that have no
    item rows at all (canceled and unavailable orders, mostly) would otherwise
    count as zero, so their payment value is scaled down to item-price level by
    the measured ratio for their payment size bucket; a category filter drops
    that imputation because those orders have no category.

    Without filters the whole extract is used and the incomplete leading and
    trailing runs are trimmed. With filters the series is reindexed on that same
    canonical window: the cut belongs to the extract, not to the selection, and
    a filtered day without sales is a real zero rather than a gap.
    """
    states = tuple(states)
    categories = tuple(categories)
    seller_ids = tuple(seller_ids)
    filters = {
        "states": list(states),
        "categories": list(categories),
        "sellers": len(seller_ids),
    }
    frame = _daily_totals(database_path, states, categories, seller_ids)
    notes: list[str] = []

    if frame.empty:
        return {
            "dates": [],
            "values": [],
            "orders": [],
            "kept_start": None,
            "kept_end": None,
            "data_end": None,
            "filters": filters,
            "notes": ["no purchase records for this scope"],
        }

    frame = frame.set_index("day")
    # The query bound is the whole guard against the phantom tail; assert it
    # held rather than silently training on rows past the last real day.
    if frame.index[-1] > pd.Timestamp(EXTRACT_END):
        raise ValueError(f"purchase records past EXTRACT_END: {frame.index[-1].date()}")
    daily = frame["item_value"].fillna(0.0) + frame["imputed_value"].fillna(0.0)
    daily_orders = frame["orders"].fillna(0).astype(int)

    if states or categories or seller_ids:
        canonical = _cached_sales_series(
            str(database_path), os.path.getmtime(database_path), (), (), ()
        )
        index = pd.date_range(canonical["kept_start"], canonical["data_end"], freq="D")
        series = daily.reindex(index, fill_value=0.0)
        orders = daily_orders.reindex(series.index, fill_value=0).astype(int)
        notes.append(
            "GMV by purchase date: item price for the selected states, categories "
            "and sellers, all order statuses; payment-only orders are excluded "
            "when a category filter is active."
        )
        return {
            "dates": [stamp.date() for stamp in series.index],
            "values": series.to_numpy(dtype=float).tolist(),
            "orders": orders.to_numpy(dtype=int).tolist(),
            "kept_start": series.index[0].date(),
            "kept_end": series.index[-1].date(),
            "data_end": series.index[-1].date(),
            "filters": filters,
            "notes": notes,
        }

    # Fill the missing calendar days with zero, up to the last real day.
    series = daily.reindex(
        pd.date_range(frame.index.min(), EXTRACT_END, freq="D"), fill_value=0.0
    )

    # Keep from the first day of the first run of 14 consecutive selling days.
    selling = series.to_numpy() > 0
    run = 0
    first_kept = 0
    for position, is_selling in enumerate(selling):
        run = run + 1 if is_selling else 0
        if run == LEADING_RUN:
            first_kept = position - LEADING_RUN + 1
            break
    else:
        notes.append("no 14-day selling run; kept from the window start")
    if first_kept:
        notes.append(f"dropped {first_kept} leading day(s) before the first 14-day selling run")
    series = series.iloc[first_kept:]

    # Cut the days whose purchase records never made it into the extract, so
    # they never reach the model or the chart.
    tail = incomplete_tail(series)
    if tail:
        notes.append(
            f"deleted the last {tail} truncated day(s) "
            f"({series.index[-tail]:%Y-%m-%d} to {series.index[-1]:%Y-%m-%d}): "
            f"purchase records are missing there; "
            f"the series ends on {series.index[-tail - 1]:%Y-%m-%d}"
        )
        series = series.iloc[:-tail]

    notes.append(
        "GMV by purchase date: item price for all order statuses; orders with no "
        "item rows are imputed at payment x size-bucket ratio."
    )

    orders = daily_orders.reindex(series.index, fill_value=0).astype(int)
    return {
        "dates": [stamp.date() for stamp in series.index],
        "values": series.to_numpy(dtype=float).tolist(),
        "orders": orders.to_numpy(dtype=int).tolist(),
        "kept_start": series.index[0].date() if len(series) else None,
        "kept_end": series.index[-1].date() if len(series) else None,
        "data_end": series.index[-1].date() if len(series) else None,
        "filters": filters,
        "notes": notes,
    }


# --------------------------------------------------------------------------------------
# Order value by status layer
# --------------------------------------------------------------------------------------


def _state_clause(states: tuple[str, ...]) -> tuple[str, list]:
    """`AND c.customer_state IN (...)` for the status query, or nothing."""
    if not states:
        return "", []
    marks = ", ".join("?" * len(states))
    return f" AND c.customer_state IN ({marks})", list(states)


def status_layers(
    database_path: str | Path,
    start: date,
    end: date,
    states: list[str],
    categories: list[str],
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """Daily order value per status layer, on the same range and filters.

    Value is the sum of item prices, the same basis as the revenue series.
    Without a category filter, orders without item rows fall back to their
    payment value; otherwise the unavailable and part of the canceled layers
    would be flat zero. With a category filter the join is item-level, so the
    stack sums to the same basis as the filtered GMV line. A seller filter
    drops orders whose items all come from excluded sellers but keeps orders
    with no item rows, which have no seller.
    """
    state_clause, state_params = _state_clause(tuple(states))
    seller_filter = bool(seller_ids)
    if categories or seller_filter:
        items_sql = _category_items_sql(tuple(categories), seller_filter)
    else:
        items_sql = """
            SELECT order_id, SUM(CAST(price AS REAL)) AS item_value
            FROM Raw_order_item
            GROUP BY order_id
        """
    item_join = "JOIN" if categories else "LEFT JOIN"
    value_sql = (
        "SUM(i.item_value)"
        if categories
        else "SUM(COALESCE(i.item_value, p.paid, 0))"
    )
    seller_clause = ""
    if seller_filter and not categories:
        seller_clause = (
            " AND (i.order_id IS NOT NULL OR o.order_id NOT IN "
            "(SELECT order_id FROM has_items))"
        )

    window_start = end - timedelta(days=PROCESSING_WINDOW - 1)
    query = f"""
        WITH items AS ({items_sql}),
        pay AS (
            SELECT order_id, SUM(CAST(payment_value AS REAL)) AS paid
            FROM Raw_payments
            GROUP BY order_id
        ),
        has_items AS (SELECT DISTINCT order_id FROM Raw_order_item)
        SELECT
            date(o.order_purchase_timestamp) AS day,
            CASE
                WHEN o.order_status = 'delivered' THEN 'Delivered'
                WHEN o.order_status = 'canceled' THEN 'Canceled'
                WHEN o.order_status = 'unavailable' THEN 'Unavailable'
                WHEN date(o.order_purchase_timestamp) >= ? THEN 'Processing'
                ELSE 'Unsolved'
            END AS layer,
            COUNT(*) AS orders,
            {value_sql} AS value
        FROM Raw_orders o
        JOIN Raw_customer c ON c.customer_id = o.customer_id
        {item_join} items i ON i.order_id = o.order_id
        LEFT JOIN pay p ON p.order_id = o.order_id
        WHERE o.order_purchase_timestamp >= ?
          AND o.order_purchase_timestamp < ?{state_clause}{seller_clause}
        GROUP BY 1, 2
    """
    # Timestamps are text, so the bounds compare as strings. Parameter order is
    # textual: the items CTE, then the CASE, then the WHERE clause.
    params = [
        *categories,
        str(window_start),
        f"{start} 00:00:00",
        f"{end + timedelta(days=1)} 00:00:00",
        *state_params,
    ]
    with sqlite3.connect(database_path) as connection:
        if seller_filter:
            connection.execute(
                "CREATE TEMP TABLE IF NOT EXISTS allowed_sellers "
                "(seller_id TEXT PRIMARY KEY)"
            )
            connection.executemany(
                "INSERT OR IGNORE INTO allowed_sellers (seller_id) VALUES (?)",
                [(seller,) for seller in seller_ids],
            )
        frame = pd.read_sql_query(query, connection, params=params)

    index = pd.date_range(start, end, freq="D")
    values = {name: pd.Series(0.0, index=index) for name in STATUS_LAYERS}
    orders = {name: pd.Series(0.0, index=index) for name in STATUS_LAYERS}
    if not frame.empty:
        frame["day"] = pd.to_datetime(frame["day"])
        for name in STATUS_LAYERS:
            part = frame[frame["layer"] == name]
            if part.empty:
                continue
            values[name] = part.groupby("day")["value"].sum().reindex(index, fill_value=0.0)
            orders[name] = part.groupby("day")["orders"].sum().reindex(index, fill_value=0.0)

    return {
        "dates": [stamp.date() for stamp in index],
        "layers": {
            name: values[name].fillna(0.0).astype(float).tolist() for name in STATUS_LAYERS
        },
        "orders": {name: int(orders[name].sum()) for name in STATUS_LAYERS},
        "totals": {name: float(values[name].sum()) for name in STATUS_LAYERS},
        "window_start": window_start,
    }


@lru_cache(maxsize=8)
def _cached_status_layers(
    path: str,
    modified: float,
    start: date,
    end: date,
    states: tuple[str, ...],
    categories: tuple[str, ...],
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """Cache by file mtime and filters; the forecast reruns on every widget."""
    return status_layers(
        path, start, end, list(states), list(categories), seller_ids
    )


@lru_cache(maxsize=8)
def _cached_sales_series(
    path: str,
    modified: float,
    states: tuple[str, ...],
    categories: tuple[str, ...],
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """Cache by file mtime and scope; filtered series are reused on reruns."""
    return build_sales_series(path, states, categories, seller_ids)


# --------------------------------------------------------------------------------------
# Models: predict(history, steps) -> list[float]
# history is a pandas Series indexed by date.
# --------------------------------------------------------------------------------------


def predict_naive(history: pd.Series, steps: int) -> list[float]:
    """Repeat the last observed day."""
    last_value = float(history.iloc[-1])
    return [last_value] * steps


def predict_seasonal_naive(history: pd.Series, steps: int) -> list[float]:
    """Repeat the value from seven days earlier."""
    values = history.to_numpy(dtype=float)
    if len(values) < 7:
        return [float(values[-1])] * steps
    # Same weekday as the day being forecast.
    return [float(values[-7 + step % 7]) for step in range(steps)]


def predict_drift(history: pd.Series, steps: int) -> list[float]:
    """Extend the line from the first to the last value."""
    values = history.to_numpy(dtype=float)
    # Average daily change over the whole history.
    slope = (values[-1] - values[0]) / max(1, len(values) - 1)
    return [max(0.0, float(values[-1] + slope * (step + 1))) for step in range(steps)]


def predict_moving_average(history: pd.Series, steps: int) -> list[float]:
    """Flat forecast at the mean of the last seven days."""
    # Seven-day mean averages out the weekday pattern.
    level = float(np.mean(history.to_numpy(dtype=float)[-7:]))
    return [level] * steps


def predict_weekday_average(history: pd.Series, steps: int) -> list[float]:
    """Average each future weekday over the last four weeks."""
    future = pd.date_range(history.index[-1] + pd.Timedelta(days=1), periods=steps, freq="D")
    recent = history.iloc[-28:]
    # One mean per weekday from the last four weeks.
    weekday_means = recent.groupby(recent.index.weekday).mean()
    fallback = float(history.iloc[-1])
    return [float(weekday_means.get(day.weekday(), fallback)) for day in future]


def _calendar_matrix(dates, origin, annual_harmonics: int = 0) -> np.ndarray:
    """Design matrix: intercept, scaled day index, weekday dummies, harmonics."""
    index = pd.DatetimeIndex(dates)
    # Day index in units of 100 days, measured from the first history day.
    days = (index - pd.Timestamp(origin)).days.to_numpy(dtype=float)
    weekday = index.weekday.to_numpy()
    columns = [np.ones(len(index)), days / 100.0]
    # Six weekday dummies; Monday is the baseline.
    columns += [(weekday == day).astype(float) for day in range(1, 7)]
    # Two harmonics of the seven-day cycle.
    angle = 2.0 * np.pi * days / 7.0
    columns += [np.sin(angle), np.cos(angle), np.sin(2.0 * angle), np.cos(2.0 * angle)]
    # Annual harmonics, used by the long-horizon model.
    if annual_harmonics:
        year_angle = 2.0 * np.pi * days / 365.25
        for harmonic in range(1, annual_harmonics + 1):
            columns += [np.sin(harmonic * year_angle), np.cos(harmonic * year_angle)]
    return np.column_stack(columns)


def _ridge_forecast(history: pd.Series, steps: int, annual_harmonics: int) -> list[float]:
    """Ridge regression on the calendar matrix, alpha fixed at 1.0."""
    origin = history.index[0]
    x_history = _calendar_matrix(history.index, origin, annual_harmonics)
    future = pd.date_range(history.index[-1] + pd.Timedelta(days=1), periods=steps, freq="D")
    x_future = _calendar_matrix(future, origin, annual_harmonics)
    values = history.to_numpy(dtype=float)
    # Ridge solution (X'X + alpha I) w = X'y, with the intercept unpenalized.
    alpha = 1.0
    penalty = alpha * np.eye(x_history.shape[1])
    penalty[0, 0] = 0.0
    weights = np.linalg.solve(x_history.T @ x_history + penalty, x_history.T @ values)
    return [max(0.0, float(value)) for value in x_future @ weights]


def predict_ridge_calendar(history: pd.Series, steps: int) -> list[float]:
    """Linear trend plus weekday dummies and weekly harmonics."""
    return _ridge_forecast(history, steps, annual_harmonics=0)


def predict_ridge_annual(history: pd.Series, steps: int) -> list[float]:
    """Weekly model plus two annual harmonics, so November can lift."""
    return _ridge_forecast(history, steps, annual_harmonics=2)


def predict_seasonal_profile(history: pd.Series, steps: int) -> list[float]:
    """Apply last year's monthly shape to the recent level, split by weekday."""
    monthly = history.resample("MS").sum()
    # Centred 12-month mean removes the trend before the month factor is taken.
    baseline = monthly.rolling(12, center=True).mean()
    factors: dict[tuple[int, int], float] = {}
    for stamp in monthly.index:
        base = baseline.get(stamp)
        if pd.notna(base) and base > 0:
            factors[(stamp.month, stamp.year)] = float(monthly[stamp] / base)

    # Use the last three complete months as the current level; drop a partial month.
    last_day = history.index[-1]
    if last_day.is_month_end:
        complete = monthly
    else:
        complete = monthly[monthly.index < last_day.replace(day=1)]
    if len(complete) >= 3:
        level = float(complete.iloc[-3:].mean())
    elif len(complete) > 0:
        level = float(complete.mean())
    else:
        level = float(history.iloc[-28:].mean() * 30.4)

    # Weekday weights from the last four weeks.
    recent = history.iloc[-28:]
    weekday = recent.groupby(recent.index.weekday).mean()
    weekday = weekday / weekday.mean()

    future = pd.date_range(last_day + pd.Timedelta(days=1), periods=steps, freq="D")
    forecast = []
    for day in future:
        factor = factors.get((day.month, day.year - 1), 1.0)
        daily_level = level * factor / day.days_in_month
        forecast.append(max(0.0, daily_level * float(weekday.get(day.weekday(), 1.0))))
    return forecast


def predict_year_over_year(history: pd.Series, steps: int) -> list[float]:
    """Repeat the same weekday last year, scaled by recent year-over-year growth."""
    values = history.to_numpy(dtype=float)
    growth = 1.0
    # Last 90 days against the same 90 days a year earlier.
    if len(values) >= 455:
        recent = values[-90:].sum()
        base = values[-455:-365].sum()
        if base > 0:
            growth = float(np.clip(recent / base, 0.8, 2.0))
    fallback = float(np.mean(values[-7:]))
    future = pd.date_range(history.index[-1] + pd.Timedelta(days=1), periods=steps, freq="D")
    forecast = []
    for day in future:
        past = day - pd.Timedelta(days=364)
        if past in history.index:
            forecast.append(float(history.loc[past]) * growth)
        else:
            forecast.append(fallback * growth)
    return [max(0.0, value) for value in forecast]


def predict_holt_winters(history: pd.Series, steps: int) -> list[float]:
    """Additive trend and weekly seasonality; needs statsmodels."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    model = ExponentialSmoothing(
        history, trend="add", seasonal="add", seasonal_periods=7, initialization_method="estimated"
    )
    # Short series often trip the optimizer's convergence warning; the backtest score still judges the fit.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fitted = model.fit()
    return [max(0.0, float(value)) for value in fitted.forecast(steps)]


def predict_sarima(history: pd.Series, steps: int) -> list[float]:
    """Differenced AR(1) with a weekly seasonal difference; needs statsmodels."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    model = SARIMAX(history, order=(1, 1, 0), seasonal_order=(0, 1, 0, 7))
    fitted = model.fit(disp=False)
    return [max(0.0, float(value)) for value in fitted.forecast(steps)]


MODEL_FUNCTIONS = {
    "naive": predict_naive,
    "seasonal_naive": predict_seasonal_naive,
    "drift": predict_drift,
    "moving_average": predict_moving_average,
    "weekday_average": predict_weekday_average,
    "ridge_calendar": predict_ridge_calendar,
    "ridge_annual": predict_ridge_annual,
    "seasonal_profile": predict_seasonal_profile,
    "year_over_year": predict_year_over_year,
    "holt_winters": predict_holt_winters,
    "sarima": predict_sarima,
}

MODEL_DESCRIPTIONS = {
    "naive": "Repeats the last observed day.",
    "seasonal_naive": "Repeats the same weekday from last week.",
    "drift": "Extends the average daily change from the first to the last day.",
    "moving_average": "Flat line at the last 7-day mean.",
    "weekday_average": "Average of each weekday over the last four weeks.",
    "ridge_calendar": "Linear trend plus weekday dummies and weekly harmonics.",
    "ridge_annual": "Weekly model plus annual harmonics, so the forecast can lift into November.",
    "seasonal_profile": "Last year's monthly shape applied to the recent level, split by weekday.",
    "year_over_year": "Same weekday last year, scaled by recent year-over-year growth.",
    "holt_winters": "Exponential smoothing with trend and weekly seasonality.",
    "sarima": "AR(1) with a weekly seasonal difference.",
    "ensemble": "Average of the three best models on the same backtest.",
    "annual_ensemble": "Average of the two annual models, ridge_annual and seasonal_profile.",
}


# --------------------------------------------------------------------------------------
# Backtest
# --------------------------------------------------------------------------------------


def wape(actual: np.ndarray, predicted: np.ndarray) -> float:
    """Weighted absolute percentage error: sum|a-p| / sum(a)."""
    total = float(np.sum(actual))
    if total == 0:
        return float("inf")
    return float(np.sum(np.abs(actual - predicted)) / total)


def mae(actual: np.ndarray, predicted: np.ndarray) -> float:
    """Mean absolute error in reais per day."""
    return float(np.mean(np.abs(actual - predicted)))


def backtest_folds(history: pd.Series, horizon: int) -> dict | None:
    """Three expanding-window folds with the same cutoffs for every model."""
    length = len(history)
    # Leave at least 56 training days before the first test window.
    horizon_used = min(horizon, (length - MIN_TRAIN_DAYS) // BACKTEST_FOLDS)
    if horizon_used < MIN_FOLD_DAYS:
        return None
    cutoffs = [
        length - BACKTEST_FOLDS * horizon_used + fold * horizon_used
        for fold in range(BACKTEST_FOLDS)
    ]
    folds = []
    for cutoff in cutoffs:
        folds.append(
            {
                "train": history.iloc[:cutoff],
                "actual": history.iloc[cutoff : cutoff + horizon_used].to_numpy(dtype=float),
            }
        )
    return {"horizon": horizon_used, "folds": folds}


def evaluate_models(folds: list[dict], horizon: int) -> tuple[dict, list[str]]:
    """Backtest every model on the same folds; skip failures with a note."""
    results: dict[str, dict] = {}
    notes: list[str] = []
    for name, predict in MODEL_FUNCTIONS.items():
        try:
            fold_predictions = [
                np.asarray(predict(fold["train"], horizon), dtype=float) for fold in folds
            ]
        except Exception as error:  # optional models may be unavailable
            notes.append(f"{name} skipped: {type(error).__name__}: {error}")
            continue
        actual = np.concatenate([fold["actual"] for fold in folds])
        predicted = np.concatenate(fold_predictions)
        results[name] = {
            "predictions": fold_predictions,
            "wape": wape(actual, predicted),
            "mae": mae(actual, predicted),
        }
    return results, notes


def add_ensemble(results: dict, folds: list[dict]) -> tuple[dict, list[str]]:
    """Equal-weight average of the three best models, scored on the same folds."""
    ranking = sorted(results, key=lambda name: results[name]["wape"])
    top_three = ranking[:3]
    # Average the members' forecasts fold by fold; no weights are fitted.
    fold_predictions = [
        np.mean([results[name]["predictions"][fold] for name in top_three], axis=0)
        for fold in range(len(folds))
    ]
    actual = np.concatenate([fold["actual"] for fold in folds])
    predicted = np.concatenate(fold_predictions)
    results["ensemble"] = {
        "predictions": fold_predictions,
        "wape": wape(actual, predicted),
        "mae": mae(actual, predicted),
    }
    return results, top_three


def add_annual_ensemble(results: dict, folds: list[dict]) -> tuple[dict, list[str]]:
    """Average the annual models, so the November lift is not one model's guess."""
    members = [name for name in ANNUAL_MEMBERS if name in results]
    if not members:
        return results, []
    fold_predictions = [
        np.mean([results[name]["predictions"][fold] for name in members], axis=0)
        for fold in range(len(folds))
    ]
    actual = np.concatenate([fold["actual"] for fold in folds])
    predicted = np.concatenate(fold_predictions)
    results["annual_ensemble"] = {
        "predictions": fold_predictions,
        "wape": wape(actual, predicted),
        "mae": mae(actual, predicted),
    }
    return results, members


def annual_holdout_scores(history: pd.Series) -> dict[str, float]:
    """Score every model on Sep-Nov 2017, trained through Aug 2017."""
    if history.index[0].date() > ANNUAL_TRAIN_END:
        return {}
    train = history[history.index <= pd.Timestamp(ANNUAL_TRAIN_END)]
    test = history[
        (history.index >= pd.Timestamp(ANNUAL_TEST_START))
        & (history.index <= pd.Timestamp(ANNUAL_TEST_END))
    ]
    if len(train) < MIN_TRAIN_DAYS or len(test) < MIN_FOLD_DAYS:
        return {}
    # A category or state with almost no sales in the holdout would produce a
    # wild percentage, so treat the annual column as not applicable.
    if int((test > 0).sum()) < ANNUAL_MIN_SELLING_DAYS:
        return {}
    actual = test.to_numpy(dtype=float)
    scores: dict[str, float] = {}
    predictions: dict[str, np.ndarray] = {}
    for name, predict in MODEL_FUNCTIONS.items():
        if name in SKIP_ANNUAL_HOLDOUT:
            continue
        try:
            point = np.asarray(predict(train, len(test)), dtype=float)
        except Exception:  # a model that needs more history than the holdout has
            continue
        scores[name] = wape(actual, point)
        predictions[name] = point

    members = [name for name in ANNUAL_MEMBERS if name in predictions]
    if len(members) == len(ANNUAL_MEMBERS):
        scores["annual_ensemble"] = wape(
            actual, np.mean([predictions[name] for name in members], axis=0)
        )
    # The ordinary ensemble is the top three models on this holdout.
    ranked = sorted(
        (name for name in scores if name not in ("ensemble", "annual_ensemble")),
        key=lambda name: scores[name],
    )[:3]
    if ranked:
        scores["ensemble"] = wape(
            actual, np.mean([predictions[name] for name in ranked], axis=0)
        )
    return scores


def final_predict(
    name: str,
    history: pd.Series,
    horizon: int,
    top_three: list[str],
    annual_members: list[str],
) -> np.ndarray:
    """Point forecast from the chosen model, or the average of its members."""
    if name == "ensemble":
        members = top_three
    elif name == "annual_ensemble":
        members = annual_members
    else:
        return np.asarray(MODEL_FUNCTIONS[name](history, horizon), dtype=float)
    return np.mean(
        [np.asarray(MODEL_FUNCTIONS[member](history, horizon), dtype=float) for member in members],
        axis=0,
    )


def build_forecast_entry(point, future, predicted, actual) -> dict:
    """Forecast dict with the 80% and 95% residual bands from the backtest."""
    point = np.clip(np.asarray(point, dtype=float), 0.0, None)
    forecast = {
        "dates": [stamp.date() for stamp in future],
        "values": point.tolist(),
        "september_total": float(
            sum(value for stamp, value in zip(future, point) if stamp.month == 9)
        ),
        "lower_80": None,
        "upper_80": None,
        "lower_95": None,
        "upper_95": None,
    }
    residuals = actual - predicted
    if len(residuals) >= 3:
        q10, q90 = np.percentile(residuals, [10, 90])
        q025, q975 = np.percentile(residuals, [2.5, 97.5])
        forecast["lower_80"] = np.clip(point + q10, 0.0, None).tolist()
        forecast["upper_80"] = np.clip(point + q90, 0.0, None).tolist()
        forecast["lower_95"] = np.clip(point + q025, 0.0, None).tolist()
        forecast["upper_95"] = np.clip(point + q975, 0.0, None).tolist()
    return forecast


TIMESFM_LICENSE_NOTE = (
    "TimesFM challenger rows are zero-shot predictions from google/timesfm-3.0-pytorch; "
    "the weights are non-commercial/non-production. The ensemble remains the default."
)

TIMESFM_FILTERED_NOTE = (
    "TimesFM rows are trained on total GMV and are hidden while region or "
    "category filters are applied."
)


def load_timesfm_artifact(
    path: str,
    series: dict,
    history: pd.Series,
    horizon: int,
    artifact_path: str | Path | None = None,
) -> tuple[dict | None, str | None]:
    """Read the TimesFM artifact if it still matches the current extract.

    Returns `(None, None)` when there is no artifact, and `(None, reason)` when
    it cannot be trusted. The dashboard must never fail because of TimesFM.
    """
    artifact_path = (
        Path(artifact_path)
        if artifact_path is not None
        else Path(__file__).with_name("timesfm_results.json")
    )
    if not artifact_path.exists():
        return None, None
    try:
        with artifact_path.open("r", encoding="utf-8") as handle:
            artifact = json.load(handle)
    except (OSError, ValueError) as error:
        return None, f"unreadable JSON ({type(error).__name__})"
    if artifact.get("schema_version") != 1:
        return None, f"schema_version {artifact.get('schema_version')!r} is not 1"
    try:
        modified = round(os.path.getmtime(path), 3)
    except OSError as error:
        return None, f"database unreadable ({type(error).__name__})"
    if artifact.get("database_mtime") != modified:
        return None, "database changed since the artifact was written"
    if (
        artifact.get("history_start") != str(series["kept_start"])
        or artifact.get("history_end") != str(series["data_end"])
    ):
        return None, "history range does not match the current extract"
    if artifact.get("n_days") != len(history):
        return None, "history length does not match the current extract"
    if artifact.get("horizon") != horizon:
        return None, "horizon does not match the current backtest"
    return artifact, None


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


def scope_summary(series: dict, window: int = SCOPE_WINDOW_DAYS) -> dict:
    """Volume profile of one scope and whether it can carry a forecast.

    Orders per day and the share of zero-order days over the backtest window
    decide the tier. A handful of orders a day cannot support a daily model or
    a stable WAPE, even when the history is long.
    """
    orders = np.asarray(series.get("orders") or [], dtype=float)
    recent = orders[-window:] if len(orders) else np.array([], dtype=float)
    orders_per_day = float(recent.mean()) if len(recent) else 0.0
    zero_share = float((recent <= 0).mean()) if len(recent) else 1.0
    if orders_per_day < SCOPE_THIN_ORDERS_PER_DAY or zero_share > SCOPE_THIN_ZERO_SHARE:
        quality = "insufficient"
    elif (
        orders_per_day < SCOPE_SOLID_ORDERS_PER_DAY
        or zero_share > SCOPE_SOLID_ZERO_SHARE
    ):
        quality = "thin"
    else:
        quality = "solid"
    return {
        "quality": quality,
        "orders_per_day": orders_per_day,
        "zero_share": zero_share,
        "total_orders": int(orders.sum()),
        "days": int(len(orders)),
        "window": int(min(window, len(orders))),
        "gmv_total": float(np.sum(series.get("values") or [])),
    }


def forecast_all(
    database_path: str | Path,
    states: tuple[str, ...] = (),
    categories: tuple[str, ...] = (),
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """Forecast one dashboard scope, cached by database mtime and filters.

    The scope is the filter bar's states and categories plus the optional seller
    allowlist from the rating scenario. The date picker is not part of it: the
    chart slider is the only time control, and every call forecasts the full
    history plus the next HORIZON days.
    """
    path = str(database_path)
    return _cached_forecast_all(
        path,
        round(os.path.getmtime(path), 3),
        tuple(states),
        tuple(categories),
        tuple(seller_ids),
    )


@lru_cache(maxsize=16)
def _cached_forecast_all(
    path: str,
    modified: float,
    states: tuple[str, ...],
    categories: tuple[str, ...],
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """One completed forecast per scope; the models refit on any filter change."""
    return _forecast_scope(path, states, categories, seller_ids)


def _forecast_scope(
    path: str,
    states: tuple[str, ...],
    categories: tuple[str, ...],
    seller_ids: tuple[str, ...] = (),
) -> dict:
    """Build the GMV series, backtest the models and return ranked forecasts.

    The forecast starts the day after the last complete day and runs HORIZON
    days, which covers calendar September. A scope below the volume floor keeps
    its history but gets no forecast, so the dashboard never ranks models on a
    handful of orders.
    """
    modified = os.path.getmtime(path)
    series = _cached_sales_series(path, modified, states, categories, seller_ids)
    notes = list(series["notes"])
    output = {
        "history": series,
        "forecast": None,
        "forecasts": {},
        "scores": [],
        "statuses": None,
        "winner": None,
        "default_model": None,
        "scope": scope_summary(series),
        "filters": {
            "states": list(states),
            "categories": list(categories),
            "sellers": len(seller_ids),
        },
        "ensemble_members": [],
        "baseline_wape": None,
        "notes": notes,
    }

    # Layers come from the raw orders, not the delivered view, so canceled,
    # unavailable and stale orders are visible next to the forecast.
    if series["kept_start"] and series["data_end"]:
        try:
            output["statuses"] = _cached_status_layers(
                path,
                modified,
                series["kept_start"],
                series["data_end"],
                states,
                categories,
                seller_ids,
            )
        except Exception as error:  # a filter or schema the raw tables cannot answer
            notes.append(f"order status layers unavailable: {type(error).__name__}: {error}")

    if not series["values"]:
        notes.append("no usable history after trimming")
        return output

    if output["scope"]["quality"] == "insufficient":
        notes.append(
            "not enough volume for a filtered forecast: "
            f"{output['scope']['orders_per_day']:.1f} orders/day over the last "
            f"{output['scope']['window']} days"
        )
        return output

    history = pd.Series(
        series["values"],
        index=pd.date_range(series["kept_start"], periods=len(series["values"]), freq="D"),
    )
    split = backtest_folds(history, HORIZON)
    if split is None:
        notes.append(
            f"not enough data: need {MIN_TRAIN_DAYS} training days and a {MIN_FOLD_DAYS}-day fold"
        )
        return output

    results, model_notes = evaluate_models(split["folds"], split["horizon"])
    notes.extend(model_notes)
    if not results:
        notes.append("every model failed; no forecast")
        return output

    results, top_three = add_ensemble(results, split["folds"])
    results, annual_members = add_annual_ensemble(results, split["folds"])
    # The dashboard only shows what composes the ensemble. The other models
    # still compete, they just never reach the result.
    output["ensemble_members"] = list(top_three)
    seasonal = results.get("seasonal_naive")
    output["baseline_wape"] = seasonal["wape"] if seasonal else None
    ranking = sorted(results, key=lambda name: results[name]["wape"])
    winner = ranking[0]

    annual_scores = annual_holdout_scores(history)
    # One fixed horizon, so the default is simply the recent backtest winner.
    default_model = winner

    # The forecast starts the day after the last complete day.
    future = pd.date_range(
        pd.Timestamp(series["data_end"]) + pd.Timedelta(days=1), periods=HORIZON, freq="D"
    )

    forecasts: dict[str, dict] = {}
    actual = np.concatenate([fold["actual"] for fold in split["folds"]])
    for name in ranking:
        try:
            point = final_predict(name, history, HORIZON, top_three, annual_members)
        except Exception as error:  # e.g. an optional model that only fails on the full series
            notes.append(f"{name} failed on the full history ({error}); skipped")
            continue
        point = np.clip(np.asarray(point, dtype=float), 0.0, None)
        predicted = np.concatenate(results[name]["predictions"])
        forecasts[name] = build_forecast_entry(point, future, predicted, actual)

    challenger_rows: list[dict] = []
    if states or categories or seller_ids:
        notes.append(TIMESFM_FILTERED_NOTE)
    else:
        artifact, reason = load_timesfm_artifact(path, series, history, split["horizon"])
        if reason:
            notes.append(f"TimesFM artifact ignored: {reason}; rerun python timesfm_forecast.py.")
        elif artifact:
            notes.append(TIMESFM_LICENSE_NOTE)
            expected_dates = [stamp.date().isoformat() for stamp in future]
            for name, item in artifact.get("variants", {}).items():
                try:
                    fold_predictions = [
                        np.asarray(point, dtype=float) for point in item["predictions"]
                    ]
                    values = np.asarray(item["forecast"]["values"], dtype=float)
                    valid = (
                        len(fold_predictions) == len(split["folds"])
                        and all(len(point) == split["horizon"] for point in fold_predictions)
                        and item["forecast"]["dates"] == expected_dates
                        and len(values) == len(future)
                        and np.isfinite(values).all()
                        and all(np.isfinite(point).all() for point in fold_predictions)
                    )
                except (KeyError, TypeError, ValueError):
                    valid = False
                if not valid:
                    notes.append(f"{name} skipped: artifact shape mismatch")
                    continue
                predicted = np.concatenate(fold_predictions)
                forecasts[name] = build_forecast_entry(values, future, predicted, actual)
                annual_scores[name] = item.get("annual_wape")
                challenger_rows.append(
                    {
                        "model": name,
                        "wape": wape(actual, predicted),
                        "mae": mae(actual, predicted),
                        "annual_wape": item.get("annual_wape"),
                        "description": item.get("description")
                        or MODEL_DESCRIPTIONS.get(name, ""),
                        "bias": item.get("bias"),
                        "challenger": True,
                    }
                )

    if not forecasts:
        notes.append("every model failed on the full history; no forecast")
        return output

    if default_model not in forecasts:
        default_model = winner if winner in forecasts else next(iter(forecasts))
    # The dashboard opens on the ensemble, the method the product uses.
    default_model = "ensemble" if "ensemble" in forecasts else default_model

    scores = []
    for name in ranking:
        if name not in forecasts:
            continue
        scores.append(
            {
                "model": name,
                "wape": results[name]["wape"],
                "mae": results[name]["mae"],
                "annual_wape": annual_scores.get(name),
                "description": MODEL_DESCRIPTIONS.get(name, ""),
            }
        )
    scores.extend(challenger_rows)
    scores.sort(key=lambda row: row["wape"])
    kept = set(output["ensemble_members"]) | {"ensemble"}
    scores = [
        row
        for row in scores
        if row["model"] in kept or row["model"].startswith("timesfm")
    ]

    notes.append(
        f"trained on {series['kept_start']} to {series['kept_end']} "
        f"({len(history)} complete days); the forecast starts {future[0]:%Y-%m-%d} "
        f"and runs {HORIZON} days to {future[-1]:%Y-%m-%d}"
    )
    notes.append("September GMV is the sum of forecast days 2018-09-01 through 2018-09-30")
    notes.append(f"recent backtest: {BACKTEST_FOLDS} folds x {split['horizon']} days")
    if annual_scores:
        notes.append(
            "annual holdout: trained through 2017-08-31, tested Sep-Nov 2017; "
            "models that need a prior year are not scored"
        )
    notes.append(
        "annual seasonality comes from a single November (2017); treat the November "
        "level as a scenario, not a validated prediction"
    )

    output["forecasts"] = forecasts
    output["forecast"] = forecasts[default_model]
    output["default_model"] = default_model
    output["scores"] = scores
    output["winner"] = winner
    return output


def main() -> None:
    result = forecast_all("Queries.sqlite")
    history = result["history"]
    print(
        f"trained on {history['kept_start']} to {history['kept_end']} "
        f"({len(history['values'])} complete days); data ends {history['data_end']}"
    )
    print(f"default model: {result['default_model']} | recent winner: {result['winner']}")
    for rank, row in enumerate(result["scores"], start=1):
        annual = "n/a" if row["annual_wape"] is None else f"{row['annual_wape'] * 100:.1f}%"
        print(
            f"{rank:>2} {row['model']:<16} recent {row['wape'] * 100:5.1f}%  "
            f"annual {annual:>6}  MAE R$ {row['mae']:,.2f}"
        )
    statuses = result["statuses"]
    if statuses:
        total = sum(statuses["totals"].values())
        print(f"\nlayers ({statuses['window_start']} onward is Processing):")
        for name, value in statuses["totals"].items():
            print(f"  {name:<12} R$ {value:>12,.0f}  {value / total * 100:5.2f}%")
    forecast = result["forecast"]
    frame = pd.Series(forecast["values"], index=pd.to_datetime(forecast["dates"]))
    print(f"\nforecast {forecast['dates'][0]} to {forecast['dates'][-1]}, total R$ {frame.sum():,.0f}")
    print(f"September GMV R$ {forecast['september_total']:,.0f}")

    assert history["kept_start"] == date(2017, 1, 5)
    assert history["kept_end"] == date(2018, 8, 20)
    assert forecast["dates"][0] == date(2018, 8, 21)
    assert forecast["dates"][-1] == date(2018, 9, 30)
    assert len(forecast["dates"]) == 41


if __name__ == "__main__":
    main()
