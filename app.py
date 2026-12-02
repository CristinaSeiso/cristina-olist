"""Olist sales dashboard entry point.

Run with: streamlit run app.py

This file owns the page config, inputs, caching and session state. Data loading
and formulas live in data.py; drawing lives in view.py.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

import data
import data_forecast
import view
import view_forecast

st.set_page_config(page_title="Olist sales dashboard", page_icon=":material/storefront:", layout="wide")

DATABASE_PATH = Path(__file__).with_name("Queries.sqlite")
GEOJSON_PATH = Path(__file__).with_name("brazil_states.geojson")


@st.cache_data(show_spinner="Loading Olist data…")
def get_data(path: str, modified: float) -> pd.DataFrame:
    """Cache the built frame; modified is part of the cache key."""
    return data.build(path)


@st.cache_data(show_spinner=False)
def get_centroids(path: str, modified: float) -> pd.DataFrame:
    return data.load_state_centroids(path)


@st.cache_data(show_spinner=False)
def get_city_centroids(path: str, modified: float) -> pd.DataFrame:
    return data.load_city_centroids(path)


@st.cache_data(show_spinner=False)
def get_geojson(path: str, modified: float) -> dict:
    return data.load_geojson(path)


@st.cache_data(show_spinner=False)
def get_category_scope(
    path: str,
    modified: float,
    start: date,
    end: date,
    comparison_mode: str,
    custom_start: date,
    custom_end: date,
    minimum_date: date,
    maximum_date: date,
    metric: str,
    low: float,
    high: float,
) -> dict:
    """Resolve the percentile category list for one sales period.

    The ranking ignores the category and region filters on purpose: it is the
    definition of the segment, so selecting a region must not change which
    categories the percentile names.
    """
    items = get_data(path, modified)
    sales, previous, _, _ = data.select_windows(
        items,
        start,
        end,
        comparison_mode,
        custom_start,
        custom_end,
        minimum_date,
        maximum_date,
        [],
        [],
    )
    performance = data.category_performance(sales, previous)
    eligible, _ = data.percentile_eligible(performance, metric)
    chosen = data.percentile_categories(performance, metric, low, high)
    return {
        "categories": chosen["product_category_english"].tolist(),
        "chosen": int(len(chosen)),
        "ranked": int(len(eligible)),
    }


try:
    database_mtime = os.path.getmtime(DATABASE_PATH)
    items = get_data(str(DATABASE_PATH), database_mtime)
    centroids = get_centroids(str(DATABASE_PATH), database_mtime)
    city_centroids = get_city_centroids(str(DATABASE_PATH), database_mtime)
    geojson = get_geojson(str(GEOJSON_PATH), os.path.getmtime(GEOJSON_PATH))
except Exception as error:  # noqa: BLE001 - surface any source problem in the UI
    st.error(f"Could not load the Olist database: {error}")
    st.stop()

view.render_styles()
options = data.options(items)
DEFAULT_SALES, DEFAULT_COMPARISON = data.default_periods(options["maximum_date"])
for key, value in (
    ("sales_period", DEFAULT_SALES),
    ("comparison_period", DEFAULT_COMPARISON),
    ("comparison_mode", data.PREVIOUS_PERIOD),
    ("state_filter", []),
    ("category_filter", []),
    ("location_view", "Cities" if options["city_complete"] else "States"),
    ("location_mode", data.RANKING_MODES[0]),
    ("category_mode", data.RANKING_MODES[0]),
    ("map_mode", data.MAP_MODES[0]),
    ("seller_mode", data.SELLER_MODES[0]),
    ("product_mode", data.RANKING_MODES[0]),
):
    st.session_state.setdefault(key, value)


def select_all_categories() -> None:
    for category in options["categories"]:
        st.session_state[f"cat_{category}"] = True
    st.session_state["category_filter"] = list(options["categories"])


def clear_all_categories() -> None:
    for category in options["categories"]:
        st.session_state[f"cat_{category}"] = False
    st.session_state["category_filter"] = []


def reset_filters() -> None:
    for category in options["categories"]:
        st.session_state[f"cat_{category}"] = False
    st.session_state.update(
        sales_period=DEFAULT_SALES,
        comparison_period=DEFAULT_COMPARISON,
        comparison_mode=data.PREVIOUS_PERIOD,
        state_filter=[],
        category_filter=[],
        category_search="",
        category_source=data.CATEGORY_SOURCES[0],
        percentile_metric=data.PERCENTILE_METRICS[0],
        percentile_range=data.PERCENTILE_DEFAULT_RANGE,
    )


view.render_page_header(options["minimum_date"], options["maximum_date"])

with st.container(key="filter_bar"):
    period, comparison, reset = st.columns(
        [1.6, 1.6, 0.42], gap="medium", vertical_alignment="bottom"
    )
    sales_range = period.date_input(
        "Sales period",
        key="sales_period",
        min_value=options["minimum_date"],
        max_value=options["maximum_date"],
        format="DD/MM/YYYY",
        help="Every panel below is limited to this window.",
    )

    # The mode selector replaces the always-on comparison date input.
    if isinstance(sales_range, (tuple, list)) and len(sales_range) == 2:
        preview_start, preview_end = sales_range
    else:
        preview_start, preview_end = st.session_state["sales_period"]
    available_modes = data.comparison_modes(
        preview_start, preview_end, options["minimum_date"], options["maximum_date"]
    )
    if st.session_state.get("comparison_mode") not in available_modes:
        st.session_state["comparison_mode"] = data.PREVIOUS_PERIOD
    comparison_mode = comparison.selectbox(
        "Comparison mode",
        options=available_modes,
        key="comparison_mode",
        help=(
            "Previous period uses the same number of days immediately before the "
            "sales period. Year over year shifts it back one year. Custom reveals "
            "the comparison date picker."
        ),
    )
    reset.button("Reset", key="reset_filters", on_click=reset_filters, width="stretch")

    # Custom is the only place the comparison date picker appears.
    if comparison_mode == data.CUSTOM:
        custom_column, _ = st.columns([1.05, 4.4], gap="medium")
        custom_range = custom_column.date_input(
            "Comparison period",
            key="comparison_period",
            min_value=options["minimum_date"],
            max_value=options["maximum_date"],
            format="DD/MM/YYYY",
            help="Used only in Custom mode.",
        )
    else:
        custom_range = None

    # Visible category list. The checkbox keys are the source of truth in
    # manual mode; percentile mode derives its own list for the period.
    for category in options["categories"]:
        st.session_state.setdefault(
            f"cat_{category}",
            category in st.session_state.get("category_filter", []),
        )
    manual_categories = [
        category
        for category in options["categories"]
        if st.session_state[f"cat_{category}"]
    ]
    st.session_state["category_filter"] = manual_categories

    # The percentile widgets live in the popover below, but their state from
    # the previous run is needed here to resolve the list before the summary.
    category_source = st.session_state.get(
        "category_source", data.CATEGORY_SOURCES[0]
    )
    percentile_metric = st.session_state.get(
        "percentile_metric", data.PERCENTILE_METRICS[0]
    )
    percentile_range = st.session_state.get(
        "percentile_range", data.PERCENTILE_DEFAULT_RANGE
    )
    if (
        comparison_mode == data.CUSTOM
        and isinstance(custom_range, (tuple, list))
        and len(custom_range) == 2
    ):
        comparison_custom_start, comparison_custom_end = custom_range
    else:
        stored_comparison = st.session_state.get(
            "comparison_period", DEFAULT_COMPARISON
        )
        if isinstance(stored_comparison, (tuple, list)) and len(stored_comparison) == 2:
            comparison_custom_start, comparison_custom_end = stored_comparison
        else:
            comparison_custom_start, comparison_custom_end = DEFAULT_COMPARISON

    percentile_scope = None
    if (
        category_source == data.PERCENTILE_SOURCE
        and isinstance(sales_range, (tuple, list))
        and len(sales_range) == 2
    ):
        percentile_scope = get_category_scope(
            str(DATABASE_PATH),
            database_mtime,
            preview_start,
            preview_end,
            comparison_mode,
            comparison_custom_start,
            comparison_custom_end,
            options["minimum_date"],
            options["maximum_date"],
            percentile_metric,
            float(percentile_range[0]),
            float(percentile_range[1]),
        )

    states, categories = st.columns([1.3, 1.7], gap="medium", vertical_alignment="bottom")
    selected_states = states.multiselect(
        "Regions (states)",
        options=options["states"],
        key="state_filter",
        placeholder="All regions",
        format_func=lambda code: f"{view.state_name(code)} ({code})",
        help="Filters every section. Selected states stay highlighted on the map.",
    )
    if category_source == data.PERCENTILE_SOURCE and percentile_scope is not None:
        summary = (
            f"{percentile_metric} percentile {percentile_range[0]:.2f}–"
            f"{percentile_range[1]:.2f} · {percentile_scope['chosen']} categories"
        )
    else:
        summary = (
            "All categories"
            if not manual_categories
            else f"{len(manual_categories)} selected"
        )
    with categories, st.popover(f"Product categories · {summary}", width="stretch"):
        with st.container(key="category_panel"):
            source = st.segmented_control(
                "Category filter source",
                options=list(data.CATEGORY_SOURCES),
                default=data.CATEGORY_SOURCES[0],
                key="category_source",
                required=True,
                label_visibility="collapsed",
            ) or data.CATEGORY_SOURCES[0]

            if source != st.session_state.get("category_source_previous"):
                if source == data.CATEGORY_SOURCES[0]:
                    # The manual checkboxes are not rendered in percentile
                    # mode, so restore their selection from category_filter
                    # when the source switches back.
                    for category in options["categories"]:
                        st.session_state[f"cat_{category}"] = category in (
                            st.session_state.get("category_filter", [])
                        )
                st.session_state["category_source_previous"] = source

            if source == data.CATEGORY_SOURCES[0]:
                title_column, all_column, none_column = st.columns(
                    [2.6, 0.5, 0.5], gap="small", vertical_alignment="bottom"
                )
                with title_column:
                    st.markdown("**Product categories**")
                with all_column:
                    st.button(
                        "All",
                        key="categories_all",
                        on_click=select_all_categories,
                        width="stretch",
                    )
                with none_column:
                    st.button(
                        "None",
                        key="categories_none",
                        on_click=clear_all_categories,
                        width="stretch",
                    )

                search = st.text_input(
                    "Search categories",
                    key="category_search",
                    placeholder="Search categories…",
                    label_visibility="collapsed",
                    live=True,
                )
                visible_categories = [
                    category
                    for category in sorted(options["categories"], key=view.category_label)
                    if search.lower() in view.category_label(category).lower()
                ]
                with st.container(height=260):
                    left, right = st.columns(2, gap="small")
                    if not visible_categories:
                        st.caption("No categories match this search.")
                    for index, category in enumerate(visible_categories):
                        column = left if index % 2 == 0 else right
                        column.checkbox(
                            view.category_label(category), key=f"cat_{category}"
                        )
            else:
                metric = st.radio(
                    "Rank categories by",
                    options=list(data.PERCENTILE_METRICS),
                    key="percentile_metric",
                    horizontal=True,
                    help=(
                        "Growth compares the selected period with the comparison "
                        "window chosen above."
                    ),
                )
                low, high = st.slider(
                    "Percentile range",
                    min_value=0.0,
                    max_value=1.0,
                    value=data.PERCENTILE_DEFAULT_RANGE,
                    step=0.05,
                    key="percentile_range",
                    format="%.2f",
                    help=(
                        "1.00 is the highest value. 0.90–1.00 keeps the top decile, "
                        "0.95–1.00 the top 5%."
                    ),
                )
                if percentile_scope is None:
                    st.caption("Pick a complete sales period to rank categories.")
                elif percentile_scope["chosen"] == 0:
                    st.caption("No categories fall inside this range for the period.")
                else:
                    names = [
                        view.category_label(category)
                        for category in percentile_scope["categories"]
                    ]
                    st.caption(
                        f"{percentile_scope['chosen']} of "
                        f"{percentile_scope['ranked']} ranked categories selected: "
                        + ", ".join(names[:10])
                        + ("…" if len(names) > 10 else "")
                    )

    if source == data.PERCENTILE_SOURCE:
        selected_categories = (
            list(percentile_scope["categories"]) if percentile_scope else []
        )
    else:
        selected_categories = manual_categories

if not isinstance(sales_range, (tuple, list)) or len(sales_range) != 2:
    st.info("Pick an end date for the sales period.")
    st.stop()
if comparison_mode == data.CUSTOM and (
    not isinstance(custom_range, (tuple, list)) or len(custom_range) != 2
):
    st.info("Pick an end date for the comparison period.")
    st.stop()

sales_start, sales_end = sales_range
if sales_start > sales_end:
    sales_start, sales_end = sales_end, sales_start

if source == data.PERCENTILE_SOURCE and not selected_categories:
    st.warning(
        "No categories fall inside this percentile range for the selected period. "
        "Widen the range or switch the ranking metric."
    )
    st.stop()

category_segment = None
if source == data.PERCENTILE_SOURCE and selected_categories:
    category_segment = {
        "metric": metric,
        "low": float(low),
        "high": float(high),
        "count": len(selected_categories),
        "reference": f"{sales_start:%d %b %Y} – {sales_end:%d %b %Y}",
        "comparison": comparison_mode,
    }

if comparison_mode == data.CUSTOM:
    custom_start, custom_end = custom_range
    if custom_start > custom_end:
        custom_start, custom_end = custom_end, custom_start
else:
    stored_comparison = st.session_state.get("comparison_period", DEFAULT_COMPARISON)
    if isinstance(stored_comparison, (tuple, list)) and len(stored_comparison) == 2:
        custom_start, custom_end = stored_comparison
    else:
        custom_start, custom_end = DEFAULT_COMPARISON

try:
    bundle = data.build_dashboard(
        items,
        sales_start,
        sales_end,
        comparison_mode,
        custom_start,
        custom_end,
        options["minimum_date"],
        options["maximum_date"],
        selected_states,
        selected_categories,
        centroids,
        city_centroids,
    )
except data.NoDataError:
    st.warning("No delivered orders match the sales period and filters. Try a wider window or clear the filters.")
    st.stop()

view.render_section_header(
    "Performance", "Period totals and the shape of daily sales"
)
view.render_comparison_line(
    bundle["sales_start"],
    bundle["sales_end"],
    bundle["comparison_start"],
    bundle["comparison_end"],
)
view.render_kpis(bundle)

# Sales progression gets the full page width.
view.render_sales_panel(bundle)

view.render_section_header(
    "Assortment", "Products and categories, ranked in the current window"
)
products_column, growth_column = st.columns(2, gap="medium")
with products_column:
    with st.container(key="panel_products"):
        view.render_panel_header(
            "Products", "Sales, change and rating", "5 rows", compact=True
        )
        product_mode = st.selectbox(
            "Product ranking",
            options=list(data.RANKING_MODES),
            key="product_mode",
            label_visibility="collapsed",
        )
        view.render_product_table(bundle["product_tables"][product_mode])
with growth_column:
    with st.container(key="panel_growth"):
        view.render_panel_header(
            "Categories", "Sales and PoP change", "5 rows", compact=True
        )
        category_mode = st.selectbox(
            "Category ranking",
            options=list(data.RANKING_MODES),
            key="category_mode",
            label_visibility="collapsed",
        )
        view.render_category_table(bundle["category_tables"][category_mode])

view.render_section_header("Geography", "Where the sales come from")
locations_column, map_column = st.columns([0.9, 1.1], gap="medium")
with locations_column:
    with st.container(key="panel_locations"):
        view.render_panel_header(
            "Locations", "Sales and PoP change", "5 rows", compact=True
        )
        location_view = st.segmented_control(
            "Location level",
            options=list(data.LOCATION_VIEWS),
            key="location_view",
            required=True,
            label_visibility="collapsed",
            format_func=lambda value: "Provinces" if value == "States" else "Cities",
        ) or ("Cities" if options["city_complete"] else "States")
        location_mode = st.selectbox(
            "Location ranking",
            options=list(data.RANKING_MODES),
            key="location_mode",
            label_visibility="collapsed",
        )
        view.render_location_table(
            bundle["location_tables"][location_view][location_mode], location_view
        )
with map_column:
    with st.container(key="panel_map"):
        map_header, map_control = st.columns([2.2, 1.1], vertical_alignment="center")
        current_map_mode = st.session_state.get("map_mode", data.MAP_MODES[0])
        level_label = "City view" if location_view == "Cities" else "State view"
        size_label = (
            "Bubble size: sales"
            if current_map_mode == "Sales"
            else "Bubble size: absolute change"
        )
        with map_header:
            view.render_panel_header(
                "Sales across Brazil",
                f"{size_label} · {level_label}",
                "",
                compact=True,
            )
        with map_control:
            map_mode = st.selectbox(
                "Map mode",
                options=list(data.MAP_MODES),
                key="map_mode",
                label_visibility="collapsed",
            )
        view.render_map(
            bundle["maps"][location_view],
            geojson,
            map_mode,
            location_view,
            selected_states,
        )

view.render_section_header(
    "Sellers", "Revenue, rating and delivery against the promise"
)
with st.container(key="panel_sellers"):
    seller_header, seller_mode_column = st.columns(
        [3.2, 1.2], vertical_alignment="center"
    )
    with seller_header:
        view.render_panel_header(
            "Seller performance",
            "Revenue, share and rating",
            "",
            compact=True,
        )
    with seller_mode_column:
        seller_mode = st.selectbox(
            "Seller ranking",
            options=list(data.SELLER_MODES),
            key="seller_mode",
            label_visibility="collapsed",
        )

    view.render_seller_summary(bundle["seller_overall"])
    view.render_seller_table(
        data.seller_table(bundle["sellers"], seller_mode), bundle["has_comparison"]
    )
    view.render_seller_note()

view.render_section_header("Forecast", "Ensemble and TimesFM 3")
# The forecast follows the region and category filters, never the date picker:
# the chart slider is its only time control. The national override resets when
# the scope changes, so a new selection never inherits an old fallback.
forecast_scope = (tuple(selected_states), tuple(selected_categories))
if st.session_state.get("forecast_scope") != forecast_scope:
    st.session_state["forecast_scope"] = forecast_scope
    st.session_state["forecast_fallback"] = False
st.session_state.setdefault("forecast_fallback", False)

if st.toggle("Show sales forecast", key="show_forecast"):
    use_national = bool(st.session_state["forecast_fallback"])
    with st.spinner("Fitting forecast models…"):
        if use_national:
            result = data_forecast.forecast_all(str(DATABASE_PATH))
        else:
            result = data_forecast.forecast_all(
                str(DATABASE_PATH), forecast_scope[0], forecast_scope[1]
            )
    view_forecast.render_forecast(
        result,
        requested={
            "states": list(forecast_scope[0]),
            "categories": list(forecast_scope[1]),
            "segment": category_segment,
        },
        fallback=use_national,
        on_fallback=lambda: st.session_state.update(forecast_fallback=True),
        on_clear_fallback=lambda: st.session_state.update(forecast_fallback=False),
    )
