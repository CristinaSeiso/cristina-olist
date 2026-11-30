"""Forecast panel for the Olist dashboard.

Rendering only: this module receives a finished result dict from
data_forecast.forecast_all and draws it. No loading, no aggregation.
"""

from __future__ import annotations

import math

import streamlit as st

ACCENT = "#5B3FD1"
FORECAST = "#7C5CFF"
PROVISIONAL = "#94A3B8"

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


def _chart_option(result: dict, forecast: dict) -> dict:
    """ECharts option: stacked order value by status, plus the forecast."""
    history = result["history"]
    statuses = result.get("statuses")

    # One date axis: complete history, the provisional tail, then the forecast.
    axis = list(history["dates"])
    seen = set(axis)
    for day in history["provisional_dates"] + forecast["dates"]:
        if day not in seen:
            axis.append(day)
            seen.add(day)
    axis.sort()
    labels = [day.strftime("%d %b") for day in axis]

    series = []
    if forecast["lower_80"] is not None:
        series += _band_series(
            "80% band",
            forecast["lower_80"],
            forecast["upper_80"],
            forecast["dates"],
            axis,
            "rgba(91, 63, 209, 0.10)",
        )

    start_index = axis.index(forecast["dates"][0])
    # Open on the last stretch of history plus the whole forecast; the slider
    # reaches the full history.
    total = len(axis)
    zoom_start = max(0, total - 240)

    # Order value per status, stacked so the top edge is total order value.
    if statuses:
        mark_area = None
        if history["provisional_dates"]:
            first_provisional = axis.index(history["provisional_dates"][0])
            last_provisional = axis.index(history["provisional_dates"][-1])
            mark_area = {
                "silent": True,
                "itemStyle": {"color": "rgba(148, 163, 184, 0.18)"},
                "label": {
                    "show": True,
                    "position": "insideTop",
                    "color": "#7C8299",
                    "fontSize": 9.5,
                    "formatter": "provisional",
                },
                "data": [[{"xAxis": first_provisional}, {"xAxis": last_provisional}]],
                "z": 0,
            }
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
            if name == "Delivered" and mark_area is not None:
                entry["markArea"] = mark_area
            series.append(entry)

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
                "lineStyle": {"color": PROVISIONAL, "type": "dashed", "width": 1},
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
            "data": [*LAYER_NAMES, "Forecast"],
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


def _score_rows(result: dict) -> list[dict]:
    rows = []
    for rank, row in enumerate(result["scores"], start=1):
        rows.append(
            {
                "Rank": rank,
                "Model": row["model"],
                "Recent WAPE": _percent(row["wape"]),
                "Sep-Nov 2017 WAPE": _percent(row["annual_wape"]),
                "MAE": f"R$ {row['mae']:,.2f}",
            }
        )
    return rows


def _render_details(result: dict, selected_row: dict | None = None) -> None:
    """Caveats, run notes and method descriptions, folded into one expander."""
    provisional = len(result["history"]["provisional_values"])
    statuses = result.get("statuses")
    lines = [
        f"The last {provisional} days are provisional: delivery lag means recent orders were still arriving, so they are shown in grey and excluded from training.",
        "Backtest error is not a guarantee of future accuracy.",
        "Olist has no return status. Canceled and unavailable are the lost orders; pending orders older than 30 days are counted as unsolved, not as still in transit.",
    ]
    if statuses:
        lines.append(
            "Order value is the sum of item prices. Orders with no item rows fall back "
            "to their payment value, which includes freight."
        )
    lines.extend(result["notes"])
    if selected_row is not None:
        lines.append(
            f"Selected method: {selected_row['model']}. {selected_row['description']}"
        )
    st.markdown("\n".join(f"- {line}" for line in lines))
    st.markdown("**How each method works**")
    for row in result["scores"]:
        st.markdown(f"- {row['model']}: {row['description']}")


def render_forecast(result: dict) -> None:
    """Draw the forecast result: title, method picker, scores, chart and notes."""
    history = result["history"]
    statuses = result.get("statuses")
    default_forecast = result.get("forecast")
    st.subheader("Sales forecast")
    if default_forecast:
        st.caption(
            f"Actuals to {history['data_end']:%d %b %Y} · "
            f"{len(history['values'])} complete days · "
            f"{len(history['provisional_values'])} provisional days held out · "
            f"forecast {default_forecast['dates'][0]:%d %b} – "
            f"{default_forecast['dates'][-1]:%d %b %Y}"
        )
    else:
        st.caption(f"Actuals to {history['data_end'] or 'n/a'}")

    names = [row["model"] for row in result["scores"]]
    default = result.get("default_model") or result.get("winner")
    if default not in names:
        default = names[0] if names else None
    if names and st.session_state.get("forecast_model") not in names:
        st.session_state["forecast_model"] = default
    selected = (
        st.selectbox(
            "Forecast method",
            options=names,
            key="forecast_model",
            help=(
                "Recent WAPE is the error on the last complete days at the 30-day "
                "horizon. Sep-Nov 2017 WAPE is the only annual holdout, so it is n/a "
                "for models that need a prior year."
            ),
        )
        if names
        else None
    )

    st.caption(
        "Lower is better. **Recent WAPE** scores the last complete days at a "
        "30-day horizon. **Sep-Nov 2017 WAPE** trains through Aug 2017 and tests "
        "the one November in the data; a model can win one column and lose the other."
    )
    st.dataframe(
        _score_rows(result),
        hide_index=True,
        width="stretch",
        column_config={
            "Rank": st.column_config.NumberColumn("Rank", format="%d", width="small"),
            "Model": st.column_config.TextColumn("Model", width="medium"),
            "Recent WAPE": st.column_config.TextColumn("Recent WAPE"),
            "Sep-Nov 2017 WAPE": st.column_config.TextColumn("Sep-Nov 2017 WAPE"),
            "MAE": st.column_config.TextColumn("MAE"),
        },
    )

    selected_row = next((row for row in result["scores"] if row["model"] == selected), None)
    if selected_row is not None:
        st.caption(
            f"Selected: **{selected_row['model']}** · recent WAPE "
            f"{_percent(selected_row['wape'])} · Sep-Nov 2017 WAPE "
            f"{_percent(selected_row['annual_wape'])} · MAE "
            f"R$ {selected_row['mae']:,.2f}"
        )

    forecast = result["forecasts"].get(selected) or result["forecast"]
    if forecast is None:
        st.warning("No forecast: not enough data for a backtest.")
        with st.expander("Notes and method details"):
            _render_details(result, selected_row)
        return

    st.echarts_chart(
        _chart_option(result, forecast),
        height=470,
        alt=(
            "Stacked daily order value by status, split into delivered, unsolved, "
            "unavailable, canceled and processing, plus a 30-day revenue forecast "
            "with an 80% band"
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

    with st.expander("Notes and method details"):
        _render_details(result, selected_row)
