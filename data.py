"""Data layer for the Olist sales dashboard.

No Streamlit import. Everything here can run in plain Python.

Formula index (all formulas live in this file):

    SALES            = sum of item price, freight excluded
    POP              = (current - comparison) / comparison
    Orders           = number of distinct order_id
    Customers        = number of distinct customer_unique_id
    AOV              = SALES / orders
    Delivery days    = delivered date - purchase date
    Delay days       = delivered date - estimated delivery date
                       (positive means late, negative means early)
    Seller rating    = average review score across that seller's orders
    Seller delay     = average delay days across that seller's orders
    Revenue share    = location or product revenue / total revenue * 100
    Bar width        = value / largest value * 100, with a 4% floor

Every formula below is written as a separate step so it can be changed in one
place without touching the view.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

MAP_MODES = ("Sales", "Change over period")
LOCATION_VIEWS = ("States", "Cities")
RANKING_MODES = (
    "Top 5 by sales",
    "Bottom 5 by sales",
    "Top 5 by sales increase",
    "Bottom 5 by sales decrease",
)
SELLER_MODES = ("Top by revenue", "Best rating", "Worst rating")
CATEGORY_SOURCES = ("Manual", "Percentile")
PERCENTILE_SOURCE = "Percentile"
PERCENTILE_METRICS = ("Sales", "Growth")
PERCENTILE_DEFAULT_RANGE = (0.90, 1.00)

# Named formulas.
SALES = "sum of item price, freight excluded"
POP = "(current - comparison) / comparison"
MIN_VOLUME = 10  # orders

# Comparison modes used by the filter bar.
PREVIOUS_PERIOD = "Previous period"
YEAR_OVER_YEAR = "Year over year"
CUSTOM = "Custom"


class NoDataError(ValueError):
    """Raised when the selected sales window has no delivered items."""


# --------------------------------------------------------------------------------------
# Sources
# --------------------------------------------------------------------------------------


def load(path: str | Path) -> pd.DataFrame:
    """Read delivered line items, delivery dates and one review score per order."""
    database = Path(path)
    if not database.exists():
        raise FileNotFoundError(f"Database not found: {database}")

    query = """
        SELECT
            items.order_id,
            items.order_item_id,
            items.product_id,
            items.seller_id,
            items.price,
            items.order_purchase_timestamp,
            items.order_delivered_customer_date,
            items.customer_unique_id,
            items.customer_city,
            items.customer_state,
            items.product_category_english,
            orders.order_estimated_delivery_date,
            reviews.review_score
        FROM Merged_raw_data_delivered AS items
        LEFT JOIN Raw_orders AS orders
            ON orders.order_id = items.order_id
        LEFT JOIN (
            -- Some orders have more than one review row. Average them first so the
            -- join cannot duplicate line items.
            SELECT
                order_id,
                AVG(CAST(review_score AS REAL)) AS review_score
            FROM Raw_order_reviews
            GROUP BY order_id
        ) AS reviews
            ON reviews.order_id = items.order_id
    """

    with sqlite3.connect(database) as connection:
        return pd.read_sql_query(query, connection)


def _has_table(connection: sqlite3.Connection, name: str) -> bool:
    """True when the database already carries a precomputed table.

    The analysis extract has the raw geolocation rows; the deployment ships two
    small centroid tables instead, so the same loader works for both.
    """
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def load_state_centroids(path: str | Path) -> pd.DataFrame:
    """Read one representative coordinate per Brazilian state.

    Raw coordinates are averaged inside each postal-code prefix first, then
    those prefix centres are averaged, so dense ZIP codes do not dominate.
    """
    database = Path(path)
    with sqlite3.connect(database) as connection:
        if _has_table(connection, "State_centroids"):
            return pd.read_sql_query(
                "SELECT customer_state, latitude, longitude FROM State_centroids",
                connection,
            )
        return pd.read_sql_query(
            """
            WITH zip_centers AS (
                SELECT
                    geolocation_state AS customer_state,
                    geolocation_zip_code_prefix,
                    AVG(CAST(geolocation_lat AS REAL)) AS latitude,
                    AVG(CAST(geolocation_lng AS REAL)) AS longitude
                FROM Raw_geolocation
                WHERE TRIM(geolocation_lat) <> ''
                    AND TRIM(geolocation_lng) <> ''
                GROUP BY geolocation_state, geolocation_zip_code_prefix
            )
            SELECT
                customer_state,
                AVG(latitude) AS latitude,
                AVG(longitude) AS longitude
            FROM zip_centers
            GROUP BY customer_state
            """,
            connection,
        )


def load_city_centroids(path: str | Path) -> pd.DataFrame:
    """Read one representative coordinate per customer city and state.

    Uses the raw geolocation table directly. A city that is missing from this
    table falls back to its state centroid in the map builder.
    """
    database = Path(path)
    with sqlite3.connect(database) as connection:
        if _has_table(connection, "City_centroids"):
            return pd.read_sql_query(
                "SELECT city, state, latitude, longitude FROM City_centroids",
                connection,
            )
        return pd.read_sql_query(
            """
            SELECT
                geolocation_city AS city,
                geolocation_state AS state,
                AVG(CAST(geolocation_lat AS REAL)) AS latitude,
                AVG(CAST(geolocation_lng AS REAL)) AS longitude
            FROM Raw_geolocation
            WHERE TRIM(geolocation_lat) <> ''
                AND TRIM(geolocation_lng) <> ''
            GROUP BY geolocation_city, geolocation_state
            """,
            connection,
        )


def load_geojson(path: str | Path) -> dict[str, Any]:
    """Read the Brazil state boundary file used by the map."""
    return json.loads(Path(path).read_text())


# --------------------------------------------------------------------------------------
# Derived columns
# --------------------------------------------------------------------------------------


def add_formulas(df: pd.DataFrame) -> pd.DataFrame:
    """Add parsed dates, clean dimensions, review score and delivery formulas."""
    out = df.copy()

    # Numbers and dates arrive as text from SQLite.
    out["price"] = pd.to_numeric(out["price"], errors="coerce")
    out["review_score"] = pd.to_numeric(out["review_score"], errors="coerce")
    out["purchase_date"] = pd.to_datetime(out["order_purchase_timestamp"], errors="coerce")
    out["delivery_date"] = pd.to_datetime(out["order_delivered_customer_date"], errors="coerce")
    out["estimated_date"] = pd.to_datetime(out["order_estimated_delivery_date"], errors="coerce")

    # Text dimensions.
    out["product_category_english"] = (
        out["product_category_english"].fillna("Other / untranslated").astype(str).str.strip()
    )
    out["customer_state"] = out["customer_state"].fillna("").astype(str).str.strip()
    out["customer_city"] = out["customer_city"].fillna("unknown").astype(str).str.strip()

    # Rows without these keys cannot be used in any calculation.
    out = out.dropna(
        subset=["order_id", "product_id", "price", "purchase_date", "customer_unique_id", "customer_state"]
    ).copy()

    # Calendar month, used by the monthly table.
    out["purchase_month"] = out["purchase_date"].dt.to_period("M").dt.to_timestamp()

    # Delivery days = delivered date - purchase date.
    out["delivery_days"] = (out["delivery_date"] - out["purchase_date"]).dt.days

    # Delay days = delivered date - estimated date. Positive = late.
    out["delay_days"] = (out["delivery_date"] - out["estimated_date"]).dt.days

    return out


def build(path: str | Path) -> pd.DataFrame:
    """Load the source and apply every derived column."""
    return add_formulas(load(path))


def options(df: pd.DataFrame) -> dict[str, Any]:
    """Return filter bounds, filter choices and dataset coverage."""
    return {
        "minimum_date": df["purchase_date"].min().date(),
        "maximum_date": df["purchase_date"].max().date(),
        "states": sorted(df["customer_state"].unique().tolist()),
        "categories": sorted(df["product_category_english"].unique().tolist()),
        "total_orders": int(df["order_id"].nunique()),
        "line_items": int(len(df)),
        # If any customer city is missing, the location card defaults to provinces.
        "city_complete": bool((df["customer_city"] != "unknown").all()),
    }


# --------------------------------------------------------------------------------------
# Date windows
# --------------------------------------------------------------------------------------


def month_end(month: date) -> date:
    """Last day of the calendar month that starts on `month`."""
    return (pd.Timestamp(month) + pd.offsets.MonthEnd(0)).date()


def complete_months(df: pd.DataFrame) -> list[date]:
    """First day of every calendar month fully covered by the extract."""
    if df.empty:
        return []
    minimum = df["purchase_date"].min().date()
    maximum = df["purchase_date"].max().date()
    months: list[date] = []
    for period in pd.period_range(minimum, maximum, freq="M"):
        if period.start_time.date() >= minimum and period.end_time.date() <= maximum:
            months.append(period.start_time.date())
    return months


def default_periods(months: list[date], count: int = 6) -> tuple[date, date]:
    """Last `count` complete months; falls back to everything available."""
    if not months:
        today = date.today()
        return today, today
    start = months[-count] if len(months) >= count else months[0]
    return start, month_end(months[-1])


def year_over_year_available(
    start: date, end: date, minimum_date: date, maximum_date: date
) -> bool:
    """True when the data bounds cover the same range one year earlier."""
    shifted_start = (pd.Timestamp(start) - pd.DateOffset(years=1)).date()
    shifted_end = (pd.Timestamp(end) - pd.DateOffset(years=1)).date()
    return minimum_date <= shifted_start and shifted_end <= maximum_date


def comparison_modes(
    start: date, end: date, minimum_date: date, maximum_date: date
) -> list[str]:
    """Comparison modes available for this sales period, in display order."""
    modes = [PREVIOUS_PERIOD]
    if year_over_year_available(start, end, minimum_date, maximum_date):
        modes.append(YEAR_OVER_YEAR)
    return modes


def preset_periods(
    days: int, minimum_date: date, maximum_date: date
) -> tuple[tuple[date, date], tuple[date, date]]:
    """A window ending at the latest data date, plus the equal-length prior window."""
    sales_end = maximum_date
    sales_start = max(minimum_date, sales_end - timedelta(days=days - 1))
    comparison_end = max(minimum_date, sales_start - timedelta(days=1))
    comparison_start = max(minimum_date, comparison_end - timedelta(days=days - 1))
    return (sales_start, sales_end), (comparison_start, comparison_end)


# --------------------------------------------------------------------------------------
# Core aggregates
# --------------------------------------------------------------------------------------


def slice_period(df: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Return rows purchased inside [start, end], end included."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) + pd.Timedelta(days=1)
    return df[(df["purchase_date"] >= start_ts) & (df["purchase_date"] < end_ts)].copy()


def select_window(
    df: pd.DataFrame,
    start: date,
    end: date,
    states: list[str],
    categories: list[str],
) -> pd.DataFrame:
    """Filter one period by date, customer state and product category."""
    window = slice_period(df, start, end)
    if states:
        window = window[window["customer_state"].isin(states)].copy()
    if categories:
        window = window[window["product_category_english"].isin(categories)].copy()
    return window


def select_windows(
    df: pd.DataFrame,
    sales_start: date,
    sales_end: date,
    comparison_mode: str,
    minimum_date: date,
    maximum_date: date,
    states: list[str],
    categories: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame, date, date]:
    """Filter the sales window and the resolved comparison window in one place.

    Both windows go through select_window, so they can never drift apart.
    Returns sales rows, comparison rows and the resolved comparison dates.
    Previous period is the same number of complete months immediately before;
    year over year is the same months one year earlier.
    """
    sales = select_window(df, sales_start, sales_end, states, categories)

    if comparison_mode == YEAR_OVER_YEAR and year_over_year_available(
        sales_start, sales_end, minimum_date, maximum_date
    ):
        comparison_start = (pd.Timestamp(sales_start) - pd.DateOffset(years=1)).date()
        comparison_end = (pd.Timestamp(sales_end) - pd.DateOffset(years=1)).date()
    else:
        months = (sales_end.year - sales_start.year) * 12 + (
            sales_end.month - sales_start.month
        ) + 1
        comparison_end = sales_start - timedelta(days=1)
        comparison_start = (
            pd.Timestamp(sales_start) - pd.DateOffset(months=months)
        ).date()

    comparison = select_window(df, comparison_start, comparison_end, states, categories)
    return sales, comparison, comparison_start, comparison_end


def summarize(df: pd.DataFrame) -> dict[str, float]:
    """Return SALES and the other dashboard totals for one frame."""
    gmv = float(df["price"].sum())
    orders = int(df["order_id"].nunique())
    customers = int(df["customer_unique_id"].nunique())

    # AOV = GMV / orders. Avoid dividing by zero on an empty selection.
    aov = gmv / orders if orders > 0 else 0.0

    return {"gmv": gmv, "orders": orders, "customers": customers, "aov": aov}


def pct_change(current: float, previous: float) -> float | None:
    """Return POP as a percentage. None when there is no baseline."""
    if previous is None or pd.isna(previous) or previous == 0:
        return None
    return (current / previous - 1) * 100


def _daily_totals(df: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Revenue, orders and customers for every day inside the window.

    Days with no orders are filled with zero only when they are part of `days`.
    Nothing outside the selected range is created.
    """
    if df.empty:
        return pd.DataFrame(
            {"revenue": 0.0, "orders": 0.0, "customers": 0.0}, index=days
        )

    daily = (
        df.assign(day=df["purchase_date"].dt.floor("D"))
        .groupby("day")
        .agg(
            revenue=("price", "sum"),
            orders=("order_id", "nunique"),
            customers=("customer_unique_id", "nunique"),
        )
    )
    return daily.reindex(days, fill_value=0)


def _bucket_label(start: date, end: date, multi_year: bool) -> str:
    """Readable label that shows the exact days covered by a bucket."""
    if start == end:
        label = f"{start.day} {start:%b}"
    elif start.month == end.month:
        label = f"{start.day}–{end.day} {start:%b}"
    else:
        label = f"{start.day} {start:%b}–{end.day} {end:%b}"
    if multi_year:
        label = f"{label} {end:%y}"
    return label


def chart_frame(
    sales: pd.DataFrame,
    comparison: pd.DataFrame,
    sales_start: date,
    sales_end: date,
    comparison_start: date,
    comparison_end: date,
) -> tuple[pd.DataFrame, str]:
    """Build daily-average buckets for the current and comparison periods.

    Daily under 62 days, weekly under 180, monthly above that. Buckets are
    clipped to the selected dates, and both periods are aligned by day index.
    A partial edge bucket is divided by the days it actually covers, so a short
    first or last bucket is never plotted as a full-period total.
    """
    current_days = pd.date_range(sales_start, sales_end, freq="D")
    comparison_days = pd.date_range(comparison_start, comparison_end, freq="D")
    current_daily = _daily_totals(sales, current_days)

    if comparison.empty:
        comparison_daily = pd.Series(float("nan"), index=current_days)
    else:
        comparison_source = _daily_totals(comparison, comparison_days)
        comparison_daily = pd.Series(
            [
                float(comparison_source["revenue"].iloc[offset])
                if offset < len(comparison_days)
                else float("nan")
                for offset in range(len(current_days))
            ],
            index=current_days,
        )

    # 1. Choose the granularity from the current range length.
    days = len(current_days)
    if days < 62:
        granularity = "day"
        buckets = [(offset, offset) for offset in range(days)]
    elif days < 180:
        granularity = "week"
        buckets = [
            (start, min(start + 6, days - 1)) for start in range(0, days, 7)
        ]
    else:
        granularity = "month"
        buckets = []
        periods = pd.period_range(
            current_days[0].to_period("M"),
            current_days[-1].to_period("M"),
            freq="M",
        )
        for period in periods:
            start_date = max(period.start_time.date(), sales_start)
            end_date = min(period.end_time.date(), sales_end)
            start_offset = (pd.Timestamp(start_date) - current_days[0]).days
            end_offset = (pd.Timestamp(end_date) - current_days[0]).days
            buckets.append((start_offset, end_offset))

    # 2. Average each bucket over its own days. This keeps partial edge buckets
    # on the same scale as full buckets.
    multi_year = sales_start.year != sales_end.year
    rows = []
    for start_offset, end_offset in buckets:
        current_slice = current_daily.iloc[start_offset : end_offset + 1]
        bucket_days = end_offset - start_offset + 1
        revenue = float(current_slice["revenue"].sum())
        orders = float(current_slice["orders"].sum())
        customers = float(current_slice["customers"].sum())

        comparison_slice = comparison_daily.iloc[
            start_offset : end_offset + 1
        ].dropna()
        comparison_revenue = (
            float(comparison_slice.sum()) / len(comparison_slice)
            if not comparison_slice.empty
            else float("nan")
        )

        rows.append(
            {
                "label": _bucket_label(
                    current_days[start_offset].date(),
                    current_days[end_offset].date(),
                    multi_year,
                ),
                "current": revenue / bucket_days,
                "current_orders": orders / bucket_days,
                "current_customers": customers / bucket_days,
                "current_aov": revenue / orders if orders > 0 else float("nan"),
                "comparison": comparison_revenue,
            }
        )

    return pd.DataFrame(rows), granularity


def product_performance(sales: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """One row per product with current sales, comparison sales and rating.

    Ratings reuse the review score already joined in load(). The score belongs
    to an order, so line items are collapsed to one row per product/order before
    taking the mean.

    TODO: Olist has no product name column. Products are identified by product_id
    and category until a product catalogue is added.
    """
    current = sales.groupby("product_id").agg(
        current_sales=("price", "sum"),
        current_orders=("order_id", "nunique"),
        product_category_english=("product_category_english", "first"),
    )

    if previous.empty:
        previous_sales = pd.Series(dtype=float, name="previous_sales")
    else:
        previous_sales = previous.groupby("product_id")["price"].sum().rename(
            "previous_sales"
        )

    ratings = (
        sales.drop_duplicates(subset=["product_id", "order_id"])
        .groupby("product_id")["review_score"]
        .mean()
        .rename("avg_rating")
    )

    perf = current.join(previous_sales, how="left").join(ratings, how="left")
    perf["previous_sales"] = perf["previous_sales"].fillna(0.0)
    perf["sales_change"] = perf["current_sales"] - perf["previous_sales"]
    perf["pop"] = [
        pct_change(current_sales, previous_sales)
        for current_sales, previous_sales in zip(
            perf["current_sales"], perf["previous_sales"]
        )
    ]
    return perf.reset_index()


def _ranking_fill(table: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Bar width = value / largest value in this table * 100, with a 4% floor."""
    table = table.copy()
    largest = float(table[metric].abs().max()) if not table.empty else 0.0
    table["fill"] = 4.0
    if largest > 0:
        table["fill"] = (table[metric].abs() / largest * 100).clip(lower=4.0)
    return table


def ranking_tables(
    performance: pd.DataFrame, limit: int = 5
) -> dict[str, pd.DataFrame]:
    """Build the four ranking modes shared by products, categories and locations.

    Top and bottom by sales use current revenue and do not apply MIN_VOLUME.
    Increase and decrease use revenue change and only include rows with at least
    MIN_VOLUME current orders. Rows with zero comparison sales are excluded from
    both change modes; they show as "new" in the other modes but cannot rank as
    an increase or a decrease.
    """
    top_sales = performance.sort_values(
        "current_sales", ascending=False
    ).head(limit).copy()
    bottom_sales = performance.sort_values(
        "current_sales", ascending=True
    ).head(limit).copy()

    eligible = performance[
        (performance["current_orders"] >= MIN_VOLUME)
        & (performance["previous_sales"] > 0)
    ].copy()
    top_increase = (
        eligible[eligible["sales_change"] > 0]
        .sort_values("sales_change", ascending=False)
        .head(limit)
        .copy()
    )
    bottom_decrease = (
        eligible[eligible["sales_change"] < 0]
        .sort_values("sales_change", ascending=True)
        .head(limit)
        .copy()
    )

    return {
        RANKING_MODES[0]: _ranking_fill(top_sales, "current_sales"),
        RANKING_MODES[1]: _ranking_fill(bottom_sales, "current_sales"),
        RANKING_MODES[2]: _ranking_fill(top_increase, "sales_change"),
        RANKING_MODES[3]: _ranking_fill(bottom_decrease, "sales_change"),
    }


def _add_sales_comparison(
    current: pd.DataFrame, previous_sales: pd.DataFrame, keys: list[str]
) -> pd.DataFrame:
    """Attach comparison sales, revenue change and PoP to a current ranking."""
    if previous_sales.empty:
        previous_sales = pd.DataFrame(columns=keys + ["previous_sales"])
    frame = current.merge(previous_sales, on=keys, how="left")
    frame["previous_sales"] = pd.to_numeric(
        frame["previous_sales"], errors="coerce"
    ).fillna(0.0)
    frame["sales_change"] = frame["current_sales"] - frame["previous_sales"]
    frame["pop"] = [
        pct_change(current_sales, previous_sales)
        for current_sales, previous_sales in zip(
            frame["current_sales"], frame["previous_sales"]
        )
    ]
    return frame


def category_performance(sales: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """Current sales and comparison sales by product category."""
    keys = ["product_category_english"]
    current = sales.groupby(keys).agg(
        current_sales=("price", "sum"),
        current_orders=("order_id", "nunique"),
    ).reset_index()
    if previous.empty:
        previous_sales = pd.DataFrame(columns=keys + ["previous_sales"])
    else:
        previous_sales = (
            previous.groupby(keys)["price"]
            .sum()
            .rename("previous_sales")
            .reset_index()
        )
    return _add_sales_comparison(current, previous_sales, keys)


def percentile_eligible(
    performance: pd.DataFrame, metric: str
) -> tuple[pd.DataFrame, str]:
    """Rows and value column a percentile ranking can use.

    Growth needs the same floor as the ranking tables: at least MIN_VOLUME
    orders in the period and a nonzero comparison window, so a single order
    cannot win on a large percentage. Sales ranks every category sold.
    """
    if metric == "Growth":
        frame = performance[
            (performance["current_orders"] >= MIN_VOLUME)
            & (performance["previous_sales"] > 0)
        ].copy()
        column = "pop"
    else:
        frame = performance.copy()
        column = "current_sales"
    frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame[frame[column].notna()].copy()
    return frame, column


def percentile_categories(
    performance: pd.DataFrame,
    metric: str,
    low: float,
    high: float,
) -> pd.DataFrame:
    """Categories whose rank percentile falls inside [low, high].

    Percentile 1.0 is the highest value, so 0.90 to 1.00 keeps the top decile.
    Ties share the highest rank among equals, so a group tied at the cutoff is
    kept together instead of being split alphabetically.
    """
    if low > high:
        low, high = high, low
    frame, column = percentile_eligible(performance, metric)
    if frame.empty:
        frame["percentile"] = pd.Series(dtype=float)
        return frame

    frame = frame.sort_values(
        [column, "product_category_english"], ascending=[False, True]
    ).reset_index(drop=True)
    frame["percentile"] = frame[column].rank(method="max", pct=True)
    chosen = frame[
        (frame["percentile"] >= low) & (frame["percentile"] <= high)
    ]
    return chosen.reset_index(drop=True)


def location_performance(
    sales: pd.DataFrame, previous: pd.DataFrame, view: str
) -> pd.DataFrame:
    """Current sales and comparison sales by customer state or city."""
    if view == "States":
        keys = ["customer_state"]
    else:
        keys = ["customer_city", "customer_state"]

    current = sales.groupby(keys).agg(
        current_sales=("price", "sum"),
        current_orders=("order_id", "nunique"),
    ).reset_index()

    if previous.empty:
        previous_sales = pd.DataFrame(columns=keys + ["previous_sales"])
    else:
        previous_sales = (
            previous.groupby(keys)["price"]
            .sum()
            .rename("previous_sales")
            .reset_index()
        )

    performance = _add_sales_comparison(current, previous_sales, keys)
    if view == "States":
        performance = performance.rename(columns={"customer_state": "state"})
        performance["city"] = None
    else:
        performance = performance.rename(
            columns={"customer_city": "city", "customer_state": "state"}
        )
    return performance


def _bubble_sizes(values: pd.Series) -> pd.Series:
    """Bubble size from 8 to 44, using a square-root scale."""
    largest = float(values.max()) if not values.empty else 0.0
    if largest <= 0:
        return pd.Series(8.0, index=values.index)
    return 8.0 + (values / largest).pow(0.5) * 36.0


def state_map_points(
    map_sales: pd.DataFrame,
    map_previous: pd.DataFrame,
    state_centroids: pd.DataFrame,
) -> pd.DataFrame:
    """Bubble points by state, using the existing state centroids."""
    performance = location_performance(map_sales, map_previous, "States")
    centers = state_centroids.rename(columns={"customer_state": "state"})
    points = performance.merge(centers, on="state", how="left")
    points["size_sales"] = _bubble_sizes(points["current_sales"])
    points["size_change"] = _bubble_sizes(points["sales_change"].abs())
    return points


def city_map_points(
    map_sales: pd.DataFrame,
    map_previous: pd.DataFrame,
    city_centroids: pd.DataFrame,
    state_centroids: pd.DataFrame,
    limit: int = 50,
) -> tuple[pd.DataFrame, int, bool]:
    """Top city bubbles plus a state-centroid fallback count.

    City coordinates come from load_city_centroids. Any city missing there uses
    its state centroid. Returns points, fallback count and whether the top-50
    cap was applied.
    """
    performance = location_performance(map_sales, map_previous, "Cities")
    performance = performance.sort_values("current_sales", ascending=False)
    capped = len(performance) > limit
    points = performance.head(limit).copy()

    points = points.merge(city_centroids, on=["city", "state"], how="left")
    state_centers = state_centroids.rename(
        columns={
            "customer_state": "state",
            "latitude": "state_latitude",
            "longitude": "state_longitude",
        }
    )
    points = points.merge(state_centers, on="state", how="left")

    missing = points["latitude"].isna() | points["longitude"].isna()
    fallback_count = int(missing.sum())
    points["latitude"] = points["latitude"].fillna(points["state_latitude"])
    points["longitude"] = points["longitude"].fillna(points["state_longitude"])

    points["size_sales"] = _bubble_sizes(points["current_sales"])
    points["size_change"] = _bubble_sizes(points["sales_change"].abs())
    return points, fallback_count, capped


# --------------------------------------------------------------------------------------
# Sellers
# --------------------------------------------------------------------------------------


def seller_base(df: pd.DataFrame) -> pd.DataFrame:
    """One row per seller with revenue, order count, rating and delivery averages.

    Ratings and delivery dates belong to the order, so line items are collapsed
    to one row per seller/order before averaging. Revenue still sums every item.
    """
    line_items = df.dropna(subset=["seller_id"]).copy()

    # Revenue = sum of item prices for the seller.
    revenue = line_items.groupby("seller_id")["price"].sum().rename("revenue")

    # One row per seller/order, so a multi-item order counts once.
    orders = line_items.drop_duplicates(subset=["seller_id", "order_id"]).copy()
    orders["is_late"] = orders["delay_days"] > 0

    metrics = orders.groupby("seller_id").agg(
        orders=("order_id", "nunique"),
        avg_rating=("review_score", "mean"),
        rated_orders=("review_score", "count"),
        avg_delivery_days=("delivery_days", "mean"),
        delivered_orders=("delivery_days", "count"),
        avg_delay_days=("delay_days", "mean"),
        delay_orders=("delay_days", "count"),
        late_orders=("is_late", "sum"),
    )

    sellers = pd.concat([revenue, metrics], axis=1).reset_index()
    sellers["late_share"] = sellers["late_orders"] / sellers["delay_orders"].where(
        sellers["delay_orders"] > 0
    )

    # Share = seller revenue / total revenue in the current sales window.
    total_revenue = float(df["price"].sum())
    sellers["share"] = 0.0
    if total_revenue > 0:
        sellers["share"] = sellers["revenue"] / total_revenue * 100
    return sellers


def seller_performance(sales: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """Seller metrics, their top category and revenue change.

    Top category is the one that gives the seller the most revenue in the
    current window. Change compares revenue with the comparison window.
    """
    sellers = seller_base(sales)

    line_items = sales.dropna(subset=["seller_id"])
    focused = (
        line_items.groupby(["seller_id", "product_category_english"])["price"]
        .sum()
        .reset_index()
        .sort_values(
            ["seller_id", "price", "product_category_english"],
            ascending=[True, False, True],
        )
        .drop_duplicates("seller_id")
    )
    sellers = sellers.merge(
        focused[["seller_id", "product_category_english"]],
        on="seller_id",
        how="left",
    )

    if previous.empty:
        sellers["previous_revenue"] = 0.0
        sellers["change"] = None
        return sellers

    previous_revenue = (
        previous.dropna(subset=["seller_id"])
        .groupby("seller_id")["price"]
        .sum()
        .rename("previous_revenue")
        .reset_index()
    )
    sellers = sellers.merge(previous_revenue, on="seller_id", how="left")
    sellers["previous_revenue"] = sellers["previous_revenue"].fillna(0.0)
    sellers["change"] = [
        pct_change(current, prior)
        for current, prior in zip(sellers["revenue"], sellers["previous_revenue"])
    ]
    return sellers


def seller_overall(df: pd.DataFrame) -> dict[str, float]:
    """Dashboard totals for the seller card, counted once per order."""
    orders = df.drop_duplicates(subset=["order_id"]).copy()
    delays = orders["delay_days"].dropna()
    late_orders = int((delays > 0).sum())
    return {
        "avg_rating": orders["review_score"].mean(),
        "rated_orders": int(orders["review_score"].count()),
        "avg_delivery_days": orders["delivery_days"].mean(),
        "delivered_orders": int(orders["delivery_days"].count()),
        "avg_delay_days": orders["delay_days"].mean(),
        "delay_orders": int(len(delays)),
        "late_orders": late_orders,
        "late_share": float(late_orders / len(delays)) if len(delays) else None,
        "min_orders": MIN_VOLUME,
        "sellers": int(df["seller_id"].nunique()),
    }


def seller_split(
    items: pd.DataFrame, min_stars: int
) -> tuple[tuple[str, ...] | None, tuple[str, ...]]:
    """Seller IDs kept and excluded by a whole-star rating floor.

    Sellers with fewer than MIN_VOLUME rated orders are unclassified and stay
    in, so one bad review cannot condemn a new seller.
    """
    if not min_stars:
        return None, ()
    quality = seller_base(items)
    classified = quality["rated_orders"] >= MIN_VOLUME
    excluded = quality.loc[
        classified & (quality["avg_rating"] < min_stars), "seller_id"
    ]
    allowed = quality.loc[~quality["seller_id"].isin(excluded), "seller_id"]
    return tuple(sorted(allowed)), tuple(sorted(excluded))


BAND_LABELS = ("5.0", "4.0–4.9", "3.0–3.9", "below 3.0", "unrated")


def seller_band_frame(items: pd.DataFrame) -> pd.DataFrame:
    """All-time rating band for every seller, plus the counts behind it."""
    quality = seller_base(items)

    def band(row: pd.Series) -> str:
        if row["rated_orders"] < MIN_VOLUME or pd.isna(row["avg_rating"]):
            return "unrated"
        if row["avg_rating"] >= 5.0:
            return "5.0"
        if row["avg_rating"] >= 4.0:
            return "4.0–4.9"
        if row["avg_rating"] >= 3.0:
            return "3.0–3.9"
        return "below 3.0"

    quality["band"] = quality.apply(band, axis=1)
    return quality[["seller_id", "avg_rating", "rated_orders", "band"]]


def seller_split_from_quality(
    quality: pd.DataFrame, min_stars: int
) -> tuple[tuple[str, ...] | None, tuple[str, ...]]:
    """Seller IDs kept and excluded by a whole-star rating floor."""
    if not min_stars:
        return None, ()
    classified = quality["rated_orders"] >= MIN_VOLUME
    excluded = quality.loc[
        classified & (quality["avg_rating"] < min_stars), "seller_id"
    ]
    allowed = quality.loc[~quality["seller_id"].isin(excluded), "seller_id"]
    return tuple(sorted(allowed)), tuple(sorted(excluded))


def seller_split(
    items: pd.DataFrame, min_stars: int
) -> tuple[tuple[str, ...] | None, tuple[str, ...]]:
    """Seller IDs kept and excluded by a whole-star rating floor.

    Sellers with fewer than MIN_VOLUME rated orders are unclassified and stay
    in, so one bad review cannot condemn a new seller.
    """
    return seller_split_from_quality(seller_band_frame(items), min_stars)


def seller_rating_bands(
    items: pd.DataFrame, sales: pd.DataFrame, quality: pd.DataFrame | None = None
) -> dict:
    """Share of the window GMV by the seller's all-time rating band."""
    quality = seller_band_frame(items) if quality is None else quality
    revenue = (
        sales.dropna(subset=["seller_id"])
        .groupby("seller_id")["price"]
        .sum()
        .reset_index()
        .merge(quality[["seller_id", "band"]], on="seller_id", how="left")
    )
    revenue["band"] = revenue["band"].fillna("unrated")
    total = float(revenue["price"].sum())
    bands = []
    for label in BAND_LABELS:
        gmv = float(revenue.loc[revenue["band"] == label, "price"].sum())
        bands.append(
            {"label": label, "gmv": gmv, "share": gmv / total if total else 0.0}
        )
    return {"bands": bands, "total": total}


def scenario_focus(
    items: pd.DataFrame,
    allowed: tuple[str, ...],
    excluded: tuple[str, ...],
    sales_start: date,
    sales_end: date,
    comparison_mode: str,
    minimum_date: date,
    maximum_date: date,
    states: list[str],
    categories: list[str],
) -> dict:
    """Where the excluded sellers' sales sit, and whether the good ones grow there."""
    allowed_items = items[items["seller_id"].isin(allowed)]
    allowed_sales, allowed_previous, _, _ = select_windows(
        allowed_items,
        sales_start,
        sales_end,
        comparison_mode,
        minimum_date,
        maximum_date,
        states,
        categories,
    )
    excluded_items = items[items["seller_id"].isin(excluded)]
    excluded_sales = select_window(
        excluded_items, sales_start, sales_end, states, categories
    )

    category_gap = (
        excluded_sales.groupby("product_category_english")["price"]
        .sum()
        .sort_values(ascending=False)
    )
    category_perf = category_performance(allowed_sales, allowed_previous).set_index(
        "product_category_english"
    )
    category_rows = [
        {
            "name": category,
            "gmv": float(gmv),
            "growth": category_perf["pop"].get(category) if category in category_perf.index else None,
        }
        for category, gmv in category_gap.items()
    ]

    state_gap = (
        excluded_sales.groupby("customer_state")["price"]
        .sum()
        .sort_values(ascending=False)
    )
    state_perf = location_performance(allowed_sales, allowed_previous, "States").set_index(
        "state"
    )
    state_rows = [
        {
            "name": state,
            "gmv": float(gmv),
            "growth": state_perf["pop"].get(state) if state in state_perf.index else None,
        }
        for state, gmv in state_gap.items()
    ]

    return {"categories": category_rows, "states": state_rows}


def market_focus(
    items: pd.DataFrame,
    sales_start: date,
    sales_end: date,
    comparison_mode: str,
    minimum_date: date,
    maximum_date: date,
    states: list[str],
    categories: list[str],
) -> dict:
    """Market sales and growth by category and state, with no seller cut.

    The Where to find sellers section shows this before a rating scenario is
    chosen, so the table is never empty. Once a scenario is active the section
    swaps to excluded revenue, which is the recruiting view.
    """
    sales, previous, _, _ = select_windows(
        items,
        sales_start,
        sales_end,
        comparison_mode,
        minimum_date,
        maximum_date,
        states,
        categories,
    )
    category_rows = [
        {
            "name": row.product_category_english,
            "gmv": float(row.current_sales),
            "growth": row.pop,
        }
        for row in category_performance(sales, previous).itertuples()
    ]
    state_rows = [
        {
            "name": row.state,
            "gmv": float(row.current_sales),
            "growth": row.pop,
        }
        for row in location_performance(sales, previous, "States").itertuples()
    ]
    return {"categories": category_rows, "states": state_rows}


def seller_table(
    sellers: pd.DataFrame,
    mode: str = "Top by revenue",
    band: str | None = None,
    limit: int = 5,
) -> pd.DataFrame:
    """Top sellers for the selected mode and optional all-time rating band.

    Top by revenue has no volume floor. Both rating modes require MIN_VOLUME.
    """
    table = sellers
    if band and band != "all":
        table = table[table["band"] == band]
    if mode == SELLER_MODES[0]:
        return table.sort_values("revenue", ascending=False).head(limit).copy()

    eligible = table[
        (table["orders"] >= MIN_VOLUME) & table["avg_rating"].notna()
    ].copy()
    ascending = mode == SELLER_MODES[2]
    return eligible.sort_values(
        ["avg_rating", "revenue"], ascending=[ascending, False]
    ).head(limit).copy()


# --------------------------------------------------------------------------------------
# Dashboard bundle
# --------------------------------------------------------------------------------------


def build_dashboard(
    df: pd.DataFrame,
    sales_start: date,
    sales_end: date,
    comparison_mode: str,
    minimum_date: date,
    maximum_date: date,
    states: list[str],
    categories: list[str],
    centroids: pd.DataFrame,
    city_centroids: pd.DataFrame,
) -> dict[str, Any]:
    """Compute every value the dashboard displays for the selected filters."""
    # 1. The two windows, with the same state and category filters.
    sales, previous, comparison_start, comparison_end = select_windows(
        df,
        sales_start,
        sales_end,
        comparison_mode,
        minimum_date,
        maximum_date,
        states,
        categories,
    )
    if sales.empty:
        raise NoDataError("No delivered orders match the sales window and filters.")

    # 2. KPI totals and growth percentages.
    current = summarize(sales)
    previous_summary = summarize(previous)
    has_comparison = not previous.empty

    deltas = {}
    for key in ("gmv", "orders", "customers", "aov"):
        deltas[key] = (
            pct_change(current[key], previous_summary[key]) if has_comparison else None
        )

    # 3. Window lengths.
    period_days = (sales_end - sales_start).days + 1
    comparison_days = (comparison_end - comparison_start).days + 1

    # 4. Chart and KPI series, current vs comparison aligned by day index.
    chart, granularity = chart_frame(
        sales, previous, sales_start, sales_end, comparison_start, comparison_end
    )

    # 5. The bubble map.
    # The map now follows the region filter too, so it shows exactly the same
    # states as the location table beside it.
    map_sales = select_window(df, sales_start, sales_end, states, categories)
    map_previous = select_window(df, comparison_start, comparison_end, states, categories)
    state_points = state_map_points(map_sales, map_previous, centroids)
    city_points, city_fallback, city_capped = city_map_points(
        map_sales, map_previous, city_centroids, centroids
    )
    maps = {
        "States": {"points": state_points, "fallback": 0, "capped": False},
        "Cities": {
            "points": city_points,
            "fallback": city_fallback,
            "capped": city_capped,
        },
    }

    category_tables = ranking_tables(category_performance(sales, previous))

    location_tables = {}
    for view in LOCATION_VIEWS:
        location_tables[view] = ranking_tables(
            location_performance(sales, previous, view)
        )

    product_perf = product_performance(sales, previous)
    product_tables = ranking_tables(product_perf)

    # 6. Sellers.
    sellers = seller_performance(sales, previous)
    quality = seller_band_frame(df)
    sellers = sellers.merge(
        quality[["seller_id", "band"]], on="seller_id", how="left"
    )
    sellers["band"] = sellers["band"].fillna("unrated")
    seller_totals = seller_overall(sales)
    seller_bands = seller_rating_bands(df, sales, quality)

    return {
        "sales_start": sales_start,
        "sales_end": sales_end,
        "comparison_start": comparison_start,
        "comparison_end": comparison_end,
        "period_days": period_days,
        "comparison_days": comparison_days,
        "length_mismatch": abs(period_days - comparison_days) > 2,
        "sales": current,
        "comparison": previous_summary,
        "deltas": deltas,
        "has_comparison": has_comparison,
        "chart": chart,
        "granularity": granularity,
        "product_tables": product_tables,
        "category_tables": category_tables,
        "location_tables": location_tables,
        "maps": maps,
        "sellers": sellers,
        "seller_overall": seller_totals,
        "seller_bands": seller_bands,
        "min_volume": MIN_VOLUME,
    }
