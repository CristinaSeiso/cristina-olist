"""Forecast panel for the Olist dashboard.

Rendering only: this module receives a finished result dict from
data_forecast.forecast_all and draws it. No loading, no aggregation.
"""

from __future__ import annotations

import html
import math

import streamlit as st

ACCENT = "#5B3FD1"
FORECAST = "#7C5CFF"

# Stack order, bottom to top. Olist has no return status: canceled and
# unavailable are the lost orders, and a pending order older than 30 days is
# stale rather than in transit, so it is reported as unsolved.
LAYER_COLORS = {
    "Delivered": ACCENT,
    "Unsolved": "#6C7BA6",
    "Unavailable": "#E0A03C",
    "Canceled": "#D1495B",
    "Processing": "#2E9E8F",
}

LAYER_NAMES = ("Delivered", "Unsolved", "Unavailable", "Canceled", "Processing")


def _percent(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "n/a"
    return f"{value * 100:.1f}%"


def _aligned(days: list, values: list, axis: list) -> list:
    """Place values on the shared date axis, leaving gaps as None."""
    lookup = dict(zip(days, values))
    return [lookup.get(day) for day in axis]


def _band(lower: list, upper: list, days: list, axis: list) -> tuple[list, list]:
    """Stacked-area geometry: the lower bound and the band width."""
    low = dict(zip(days, lower))
    high = dict(zip(days, upper))
    base = [low.get(day) for day in axis]
    width = [None if day not in low else high[day] - low[day] for day in axis]
    return base, width


def _band_series(name: str, lower: list, upper: list, days: list, axis: list, color: str) -> list[dict]:
    """Two stacked series: an invisible base and a filled band above it."""
    base, width = _band(lower, upper, days, axis)
    return [
        {
            "name": f"{name} base",
            "type": "line",
            "data": base,
            "stack": name,
            "symbol": "none",
            "lineStyle": {"opacity": 0},
            "areaStyle": {"opacity": 0},
            "silent": True,
            "tooltip": {"show": False},
            "z": 1,
        },
        {
            "name": name,
            "type": "line",
            "data": width,
            "stack": name,
            "symbol": "none",
            "lineStyle": {"opacity": 0},
            "areaStyle": {"color": color},
            "silent": True,
            "tooltip": {"show": False},
            "z": 1,
        },
    ]


def _chart_option(result: dict, forecast: dict | None) -> dict:
    """ECharts option: stacked order value by status, plus the forecast.

    `forecast=None` draws the history alone, used when the scope has too little
    volume for a forecast.
    """
    history = result["history"]
    statuses = result.get("statuses")

    # One date axis: complete history, then the forecast.
    axis = list(history["dates"])
    if forecast is not None:
        seen = set(axis)
        for day in forecast["dates"]:
            if day not in seen:
                axis.append(day)
                seen.add(day)
        axis.sort()
    labels = [day.strftime("%d %b") for day in axis]

    series = []
    if forecast is not None and forecast["lower_80"] is not None:
        series += _band_series(
            "80% band",
            forecast["lower_80"],
            forecast["upper_80"],
            forecast["dates"],
            axis,
            "rgba(91, 63, 209, 0.10)",
        )

    start_index = axis.index(forecast["dates"][0]) if forecast is not None else None
    # Open on the last stretch of history plus the whole forecast; the slider
    # reaches the full history.
    total = len(axis)
    zoom_start = max(0, total - 240)

    # Order value per status, stacked so the top edge is total order value.
    if statuses:
        for name in LAYER_NAMES:
            values = statuses["layers"].get(name)
            if values is None:
                continue
            colour = LAYER_COLORS[name]
            entry = {
                "name": name,
                "type": "line",
                "stack": "order value",
                "data": _aligned(statuses["dates"], values, axis),
                "showSymbol": False,
                "connectNulls": False,
                "lineStyle": {"width": 1.8 if name == "Delivered" else 1.0, "color": colour},
                "itemStyle": {"color": colour},
                "areaStyle": {"color": colour, "opacity": 0.6},
                "z": 2,
            }
            series.append(entry)

    if forecast is not None:
        series.append(
            {
                "name": "Forecast",
                "type": "line",
                "data": _aligned(forecast["dates"], forecast["values"], axis),
                "showSymbol": False,
                "connectNulls": False,
                "lineStyle": {"width": 1.8, "color": FORECAST, "type": "dashed"},
                "itemStyle": {"color": FORECAST},
                "areaStyle": {"color": "rgba(124, 92, 255, 0.10)"},
                "z": 4,
                "markLine": {
                    "silent": True,
                    "symbol": "none",
                    "label": {"show": False},
                    "lineStyle": {"color": "#94A3B8", "type": "dashed", "width": 1},
                    "data": [{"xAxis": start_index}],
                },
            }
        )

    return {
        "grid": {"left": 16, "right": 26, "top": 30, "bottom": 76, "containLabel": True},
        "dataZoom": [
            {
                "type": "inside",
                "startValue": zoom_start,
                "endValue": total - 1,
                "minValueSpan": 7,
                "zoomOnMouseWheel": "ctrl",
                "moveOnMouseMove": True,
            },
            {
                "type": "slider",
                "startValue": zoom_start,
                "endValue": total - 1,
                "height": 20,
                "bottom": 4,
                "borderColor": "transparent",
                "backgroundColor": "#F4F5FA",
                "fillerColor": "rgba(91, 63, 209, 0.12)",
                "handleStyle": {"color": ACCENT},
                "dataBackground": {
                    "lineStyle": {"color": "#C7CBE0"},
                    "areaStyle": {"color": "#E7E9F4"},
                },
                "selectedDataBackground": {
                    "lineStyle": {"color": ACCENT},
                    "areaStyle": {"color": "rgba(91, 63, 209, 0.18)"},
                },
                "textStyle": {"color": "#8A91AA", "fontSize": 10},
            },
        ],
        "legend": {
            "data": [*LAYER_NAMES, *(["Forecast"] if forecast is not None else [])],
            "type": "scroll",
            "bottom": 32,
            "left": "center",
            "itemWidth": 10,
            "itemHeight": 10,
            "itemGap": 14,
            "icon": "roundRect",
            "textStyle": {"color": "#6B7392", "fontSize": 10.5},
        },
        "tooltip": {
            "trigger": "axis",
            "backgroundColor": "#FFFFFF",
            "borderColor": "#DDD6FE",
            "borderWidth": 1,
            "textStyle": {"color": "#171C33", "fontSize": 12},
            "valueFormatter": "compact",
        },
        "xAxis": {
            "type": "category",
            "boundaryGap": False,
            "data": labels,
            "axisLine": {"lineStyle": {"color": "#E2E5F0"}},
            "axisTick": {"show": False},
            "axisLabel": {"color": "#8A91AA", "fontSize": 10.5, "hideOverlap": True},
        },
        "yAxis": {
            "type": "value",
            "splitLine": {"lineStyle": {"color": "#EFF1F7"}},
            "axisLabel": {"color": "#8A91AA", "fontSize": 10.5, "formatter": "R$ {value}"},
        },
        "series": series,
    }


def _skill(value: float | None) -> str:
    """Percentage WAPE improvement over seasonal_naive; n/a when undefined."""
    if value is None or not math.isfinite(value):
        return "n/a"
    return f"{value * 100:+.1f}%"


def _money(value: float) -> str:
    if value >= 1_000_000:
        return f"R$ {value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"R$ {value / 1_000:.1f}k"
    return f"R$ {value:,.0f}"


def _rate(value: float) -> str:
    """Orders per day, keeping two decimals while the scope is very thin."""
    return f"{value:.2f}" if value < 1 else f"{value:.1f}"


def _scope_label(scope: dict) -> str:
    """Short description of a filter selection, e.g. 'SP, RJ · 5 categories'."""
    states = list(scope.get("states") or [])
    categories = list(scope.get("categories") or [])
    segment = scope.get("segment")
    locations = ", ".join(states) if states else "all regions"
    if segment:
        products = (
            f"{segment['metric']} {segment['low']:.2f}-{segment['high']:.2f} "
            f"({segment['count']} categories)"
        )
    elif not categories:
        products = "all categories"
    elif len(categories) == 1:
        products = categories[0].replace("_", " ").title()
    else:
        products = f"{len(categories)} categories"
    return f"{locations} · {products}"


def _score_rows(result: dict, models: list[str] | None = None) -> list[dict]:
    """Rows for the details table; `models` selects and orders the rows."""
    baseline = result.get("baseline_wape")
    lookup = {row["model"]: row for row in result["scores"]}
    selected = (
        list(result["scores"])
        if models is None
        else [lookup[name] for name in models if name in lookup]
    )
    rows = []
    for row in selected:
        skill = None
        if (
            baseline
            and math.isfinite(baseline)
            and baseline > 0
            and math.isfinite(row["wape"])
        ):
            skill = 1.0 - row["wape"] / baseline
        rows.append(
            {
                "Model": "Ensemble (average)"
                if row["model"] == "ensemble"
                else row["model"],
                "Recent WAPE": _percent(row["wape"]),
                "vs seasonal naive": _skill(skill),
                "Sep-Nov 2017 WAPE": _percent(row["annual_wape"]),
                "MAE": f"R$ {row['mae']:,.2f}",
            }
        )
    return rows


def _render_history_only(
    result: dict,
    scope: dict,
    requested: dict,
    fallback: bool,
    on_fallback,
) -> None:
    """History chart plus the reason this scope has no forecast."""
    if result["history"]["values"]:
        st.echarts_chart(
            _chart_option(result, None),
            height=470,
            alt=(
                "Stacked daily order value by status for the selected scope, with "
                "no forecast because the scope has too little volume"
            ),
        )
    if fallback:
        return
    st.info(
        "Not enough volume for a filtered forecast. This selection has "
        f"{_rate(scope.get('orders_per_day', 0.0))} orders per day over the last "
        f"{scope.get('window', 0)} days, and no sales on "
        f"{_percent(scope.get('zero_share'))} of them "
        f"({scope.get('total_orders', 0):,} orders in total)."
    )
    if on_fallback is not None:
        st.button(
            "Show the national forecast instead",
            key="forecast_use_national",
            on_click=on_fallback,
        )


def _render_gap_card(scenario: dict, requested: dict) -> None:
    all_total = scenario.get("all_total")
    scoped_total = scenario.get("scoped_total")
    gap = scenario.get("gap")
    share = scenario.get("gap_share")
    gap_text = "n/a" if gap is None else _money(gap)
    share_text = "" if share is None else f" · {share * 100:.1f}%"
    excluded = scenario.get("excluded")
    excluded_text = (
        f"{excluded:,} sellers excluded in this market" if excluded else ""
    )
    st.html(
        f"""
        <div class="gap-card">
          <div class="gap-head">September 2018 forecast · {html.escape(_scope_label(requested))}</div>
          <div class="gap-row">
            <div><span>All sellers</span><b>{_money(all_total) if all_total is not None else "n/a"}</b></div>
            <div><span>{scenario["cut"]}+ or unrated</span><b>{_money(scoped_total) if scoped_total is not None else "n/a"}</b></div>
            <div><span>Gap</span><b class="bad">{gap_text}{share_text}</b></div>
          </div>
          <div class="gap-note">{excluded_text} · Both scopes are refitted, so the gap is a forecast difference. Where to act shows the excluded sellers' actual revenue. Sellers with fewer than 10 reviews stay in.</div>
        </div>
        """
    )


def render_forecast(
    result: dict,
    requested: dict | None = None,
    fallback: bool = False,
    scenario: dict | None = None,
    on_fallback=None,
    on_clear_fallback=None,
) -> None:
    """Draw the forecast result: scenario, method picker, chart and details.

    `requested` is the filter bar selection, `fallback` says the result shown is
    the unfiltered one because that selection is too thin to forecast, and
    `scenario` carries the all-seller vs rating-cut gap.
    """
    history = result["history"]
    statuses = result.get("statuses")
    scope = result.get("scope") or {}
    requested = requested or {"states": [], "categories": []}
    default_forecast = result.get("forecast")

    st.subheader("Sales forecast")
    if fallback:
        st.warning(
            "Showing all regions and categories. Your selection "
            f"({_scope_label(requested)}) has too little data for a reliable forecast."
        )
        if on_clear_fallback is not None:
            st.button(
                "Back to my selection",
                key="forecast_back_to_scope",
                on_click=on_clear_fallback,
            )

    shown = {} if fallback else requested
    st.caption(
        f"Scope: {_scope_label(shown)} · "
        f"{_rate(scope.get('orders_per_day', 0.0))} orders/day · "
        f"{_money(scope.get('gmv_total', 0.0))} over {scope.get('days', 0)} days"
    )
    segment = requested.get("segment")
    if segment and not fallback:
        st.caption(
            f"Categories: {segment['count']} in the {segment['metric'].lower()} "
            f"percentile {segment['low']:.2f}-{segment['high']:.2f}, resolved on "
            f"{segment['reference']} against the {segment['comparison'].lower()}."
        )

    if default_forecast:
        st.caption(
            f"Actuals to {history['data_end']:%d %b %Y} · "
            f"{len(history['values'])} complete days · "
            f"forecast {default_forecast['dates'][0]:%d %b} – "
            f"{default_forecast['dates'][-1]:%d %b %Y}"
        )
    else:
        end = history["data_end"]
        st.caption(f"Actuals to {end:%d %b %Y}" if end else "Actuals to n/a")

    if scenario is not None:
        _render_gap_card(scenario, requested)
    elif not fallback:
        st.caption("Choose a seller rating scenario above to see the gap.")

    ensemble_key = "ensemble" if "ensemble" in result["forecasts"] else None
    timesfm_rows = [
        row for row in result["scores"] if row["model"].startswith("timesfm")
    ]
    timesfm_key = (
        min(timesfm_rows, key=lambda row: row["wape"])["model"]
        if timesfm_rows
        else None
    )
    method_keys = [key for key in (ensemble_key, timesfm_key) if key]
    if not method_keys:
        _render_history_only(result, scope, requested, fallback, on_fallback)
        return

    if scope.get("quality") == "thin":
        st.caption(
            f"Low volume: about {_rate(scope['orders_per_day'])} orders per day. "
            "Model differences are within noise; read the vs seasonal naive column."
        )

    if st.session_state.get("forecast_model") not in method_keys:
        st.session_state["forecast_model"] = method_keys[0]
    selected = st.selectbox(
        "Forecast method",
        options=method_keys,
        key="forecast_model",
        format_func=lambda name: "Ensemble" if name == "ensemble" else "TimesFM 3",
        help=(
            "Ensemble averages the three models with the lowest recent WAPE on "
            "this scope. TimesFM 3 is a zero-shot challenger trained on total GMV."
        ),
    )

    if timesfm_key is None:
        filters = result.get("filters") or {}
        if (
            filters.get("states")
            or filters.get("categories")
            or filters.get("sellers")
        ):
            st.caption(
                "TimesFM 3 is trained on total GMV, so it is hidden when a filter "
                "or rating scenario is applied."
            )
        else:
            st.caption("TimesFM 3 is not available for this run.")

    forecast = result["forecasts"].get(selected) or result["forecast"]
    if forecast is None:
        _render_history_only(result, scope, requested, fallback, on_fallback)
        return

    if forecast.get("september_total") is not None:
        st.metric(
            "September 2018 GMV",
            f"R$ {forecast['september_total']:,.0f}",
            help="Sum of the 1–30 September forecast days.",
        )

    st.echarts_chart(
        _chart_option(result, forecast),
        height=470,
        alt=(
            "Stacked daily order value by status, split into delivered, unsolved, "
            "unavailable, canceled and processing, plus a 41-day GMV forecast "
            "(21 Aug – 30 Sep) with an 80% band"
        ),
    )

    if statuses:
        totals = statuses["totals"]
        total = sum(totals.values())
        pending = totals["Unsolved"] + totals["Processing"]
        lost = totals["Canceled"] + totals["Unavailable"]
        if total > 0:
            st.caption(
                f"Actuals R$ {total / 1_000_000:.2f}M: "
                f"{totals['Delivered'] / total:.1%} delivered, "
                f"{pending / total:.1%} unsolved or processing, "
                f"{lost / total:.1%} canceled or unavailable."
            )

    with st.expander("Model details"):
        if selected == "ensemble":
            members = list(result.get("ensemble_members") or [])
            st.caption(
                "Equal-weight average of the three models with the lowest recent "
                f"WAPE on this scope: {', '.join(members) if members else 'n/a'}."
            )
            rows = _score_rows(result, [*members, "ensemble"])
        else:
            st.caption(
                f"Plotted: {selected}, the lowest recent WAPE of the four TimesFM 3 "
                "variants. The weights are zero-shot and non-commercial."
            )
            rows = _score_rows(result, [row["model"] for row in timesfm_rows])
        st.caption(
            "Lower is better. **Recent WAPE** scores the last complete days at a "
            "41-day horizon. **vs seasonal naive** is the error reduction against "
            "repeating last week."
        )
        st.dataframe(
            rows,
            hide_index=True,
            width="stretch",
            column_config={
                "Model": st.column_config.TextColumn("Model", width="medium"),
                "Recent WAPE": st.column_config.TextColumn("Recent WAPE"),
                "vs seasonal naive": st.column_config.TextColumn("vs seasonal naive"),
                "Sep-Nov 2017 WAPE": st.column_config.TextColumn("Sep-Nov 2017 WAPE"),
                "MAE": st.column_config.TextColumn("MAE"),
            },
        )


def _focus_growth(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return '<span class="chip flat">n/a</span>'
    if value > 0:
        return f'<span class="chip up">▲ {abs(value):.1f}%</span>'
    if value < 0:
        return f'<span class="chip down">▼ {abs(value):.1f}%</span>'
    return '<span class="chip flat">0.0%</span>'


def _focus_column(
    title: str,
    entity: str,
    rows: list[dict],
    label,
    value_label: str = "Excluded revenue",
    growth_label: str = "Good-seller growth",
    empty_text: str = "No excluded revenue in this scope.",
) -> str:
    if not rows:
        body = (
            '<div class="focus-row"><div class="focus-name">'
            f"{empty_text}</div></div>"
        )
    else:
        body = "".join(
            f'<div class="focus-row">'
            f'<div class="focus-name" title="{html.escape(label(row["name"]))}">'
            f'{html.escape(label(row["name"]))}</div>'
            f'<div class="focus-gmv">{_money(row["gmv"])}</div>'
            f'<div class="focus-growth">{_focus_growth(row["growth"])}</div>'
            f"</div>"
            for row in rows
        )
    return (
        f'<div class="focus-col"><div class="focus-title">{title}</div>'
        f'<div class="focus-head"><span>{entity}</span><span>{value_label}</span>'
        f"<span>{growth_label}</span></div>"
        f"{body}</div>"
    )


def _rank_focus(rows: list[dict], rank: str) -> list[dict]:
    """Top five among the ten largest rows, ranked by size or by growth.

    The ten-row shortlist keeps tiny categories with huge percentages out of
    the growth view. In the recruiting view the size is excluded revenue; in
    the market view it is the category or state's own sales.
    """
    shortlist = sorted(rows, key=lambda row: row["gmv"], reverse=True)[:10]
    if rank != "Fastest growth":
        return shortlist[:5]
    ordered = sorted(
        shortlist,
        key=lambda row: (
            row["growth"] is None,
            -(row["growth"] if row["growth"] is not None else 0.0),
            -row["gmv"],
        ),
    )
    return ordered[:5]


def render_focus(scenario: dict | None, market: dict | None = None) -> None:
    """Where to recruit sellers, ranked by growth or by the size of the gap.

    Without a seller scenario the section shows the whole market's sales and
    growth, so the table is useful before the audience picks a rating cut.
    """
    if scenario is None and market is None:
        st.caption("Pick a seller rating in the forecast to see where to act.")
        return
    recruiting = scenario is not None
    rows = scenario if recruiting else market
    key = "focus_rank" if recruiting else "focus_rank_market"
    options = (
        ["Fastest growth", "Biggest gap"]
        if recruiting
        else ["Fastest growth", "Largest market"]
    )
    rank = st.segmented_control(
        "Rank by",
        options=options,
        default="Fastest growth",
        key=key,
        label_visibility="collapsed",
    ) or "Fastest growth"
    categories = _focus_column(
        "Categories",
        "Category",
        _rank_focus(rows.get("categories") or [], rank),
        lambda name: name.replace("_", " ").title(),
        value_label="Excluded revenue" if recruiting else "Market sales",
        growth_label="Good-seller growth" if recruiting else "Market growth",
        empty_text=(
            "No excluded revenue in this scope."
            if recruiting
            else "No sales in this scope."
        ),
    )
    states = _focus_column(
        "Regions",
        "Region",
        _rank_focus(rows.get("states") or [], rank),
        lambda name: name,
        value_label="Excluded revenue" if recruiting else "Market sales",
        growth_label="Good-seller growth" if recruiting else "Market growth",
        empty_text=(
            "No excluded revenue in this scope."
            if recruiting
            else "No sales in this scope."
        ),
    )
    st.html(f'<div class="focus-grid">{categories}{states}</div>')
    if recruiting:
        st.caption(
            "Excluded revenue = actual sales of the removed sellers in these months. "
            "Growth = the sellers who stay, against the comparison months."
        )
        st.caption(
            "Among the ten largest gaps, recruit where the remaining sellers are "
            "growing and the excluded left room. Fix quality where the hole is big "
            "but the growth is weak."
        )
    else:
        st.caption(
            "Market sales = all sellers in these months. Growth = the market "
            "against the comparison months. Pick a seller rating above to add "
            "the revenue at risk."
        )
