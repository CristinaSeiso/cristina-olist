"""Olist sales dashboard entry point.

Run with: streamlit run app.py

This file owns the page config, inputs, caching and session state. Data loading
and formulas live in data.py; drawing lives in view.py.
"""

from __future__ import annotations

import os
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
    )


def refresh_data() -> None:
    st.cache_data.clear()
    st.rerun()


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

    # Visible category list. The checkbox keys are the source of truth.
    for category in options["categories"]:
        st.session_state.setdefault(
            f"cat_{category}",
            category in st.session_state.get("category_filter", []),
        )
    selected_categories = [
        category
        for category in options["categories"]
        if st.session_state[f"cat_{category}"]
    ]
    st.session_state["category_filter"] = selected_categories

    states, categories = st.columns([1.3, 1.7], gap="medium", vertical_alignment="bottom")
    selected_states = states.multiselect(
        "Regions (states)",
        options=options["states"],
        key="state_filter",
        placeholder="All regions",
        format_func=lambda code: f"{view.state_name(code)} ({code})",
        help="Filters every section. Selected states stay highlighted on the map.",
    )
    summary = (
        "All categories"
        if not selected_categories
        else f"{len(selected_categories)} selected"
    )
    with categories, st.popover(f"Product categories · {summary}", width="stretch"):
        with st.container(key="category_panel"):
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
                    column.checkbox(view.category_label(category), key=f"cat_{category}")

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

view.render_comparison_line(
    bundle["sales_start"],
    bundle["sales_end"],
    bundle["comparison_start"],
    bundle["comparison_end"],
)
view.render_kpis(bundle)

sales_column, products_column = st.columns([2.05, 1], gap="medium")
with sales_column:
    view.render_sales_panel(bundle)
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
        view.render_product_note(bundle["min_volume"])

growth_column, locations_column = st.columns(2, gap="medium")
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
        view.render_category_note(bundle["min_volume"])
with locations_column:
    with st.container(key="panel_locations"):
        view.render_panel_header(
            "Locations", "Sales and PoP change", "5 rows", compact=True
        )
        level_column, mode_column = st.columns(
            [1.0, 1.6], gap="small", vertical_alignment="bottom"
        )
        with level_column:
            location_view = st.segmented_control(
                "Location level",
                options=list(data.LOCATION_VIEWS),
                key="location_view",
                required=True,
                label_visibility="collapsed",
                format_func=lambda value: "Provinces" if value == "States" else "Cities",
            ) or ("Cities" if options["city_complete"] else "States")
        with mode_column:
            location_mode = st.selectbox(
                "Location ranking",
                options=list(data.RANKING_MODES),
                key="location_mode",
                label_visibility="collapsed",
            )
        view.render_location_table(
            bundle["location_tables"][location_view][location_mode], location_view
        )
        view.render_location_note(bundle["min_volume"])

with st.container(key="panel_map"):
    map_header, map_control = st.columns([3.4, 1], vertical_alignment="center")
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
            "Fixed Brazil view",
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
    view.render_seller_table(data.seller_table(bundle["sellers"], seller_mode))
    view.render_seller_note(bundle["min_volume"])

with st.expander("Detailed tables and downloads"):
    view.render_data_notes(options)
    view.render_details(bundle)
    st.download_button(
        "Download filtered sales (CSV)",
        data=bundle["download"]["data"],
        file_name=bundle["download"]["file_name"],
        mime="text/csv",
        key="download_sales",
    )
    st.button("Refresh data", key="refresh_data", on_click=refresh_data)

st.divider()
if st.toggle("Show sales forecast", key="show_forecast"):
    result = data_forecast.forecast_all(
        items,
        selected_states,
        selected_categories,
        str(DATABASE_PATH),
    )
    view_forecast.render_forecast(result)
