"""Tests for the presentation flow: month periods, seller scenario, bands."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import data
import data_forecast
import view_forecast

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "Queries.sqlite"
needs_database = pytest.mark.skipif(
    not DATABASE.exists(), reason="Queries.sqlite is not available"
)


@needs_database
def test_complete_months_exclude_the_partial_tail() -> None:
    items = data.build(DATABASE)
    months = data.complete_months(items)
    assert months[0] == date(2016, 10, 1)
    assert months[-1] == date(2018, 7, 1)
    start, end = data.default_periods(months)
    assert start == date(2018, 2, 1)
    assert end == date(2018, 7, 31)
    assert data.month_end(date(2018, 2, 1)) == date(2018, 2, 28)


@needs_database
def test_previous_period_uses_whole_months() -> None:
    items = data.build(DATABASE)
    minimum = items["purchase_date"].min().date()
    maximum = items["purchase_date"].max().date()
    _, _, comparison_start, comparison_end = data.select_windows(
        items,
        date(2018, 2, 1),
        date(2018, 7, 31),
        data.PREVIOUS_PERIOD,
        minimum,
        maximum,
        [],
        [],
    )
    assert comparison_start == date(2017, 8, 1)
    assert comparison_end == date(2018, 1, 31)


@needs_database
def test_seller_split_is_consistent() -> None:
    items = data.build(DATABASE)
    allowed, excluded = data.seller_split(items, 4)
    assert allowed is not None
    assert not set(allowed) & set(excluded)
    quality = data.seller_band_frame(items)
    allowed_again, excluded_again = data.seller_split_from_quality(quality, 4)
    assert allowed_again == allowed
    assert excluded_again == excluded
    excluded_rows = quality[quality["seller_id"].isin(excluded)]
    assert (excluded_rows["rated_orders"] >= data.MIN_VOLUME).all()
    assert (excluded_rows["avg_rating"] < 4).all()
    # Every seller is either kept or excluded.
    assert len(allowed) + len(excluded) == len(quality)
    assert set(quality["band"]).issubset(set(data.BAND_LABELS))


def test_seller_table_filters_by_band() -> None:
    sellers = pd.DataFrame(
        {
            "seller_id": ["a", "b", "c"],
            "revenue": [10.0, 20.0, 30.0],
            "orders": [50, 50, 50],
            "avg_rating": [4.2, 3.5, 4.8],
            "band": ["4.0–4.9", "3.0–3.9", "4.0–4.9"],
        }
    )
    table = data.seller_table(
        sellers, data.SELLER_MODES[0], "4.0–4.9", limit=10
    )
    assert set(table["seller_id"]) == {"a", "c"}
    assert table["seller_id"].tolist() == ["c", "a"]


@needs_database
def test_filtered_forecast_is_below_all_sellers() -> None:
    items = data.build(DATABASE)
    allowed, _ = data.seller_split(items, 4)
    all_result = data_forecast.forecast_all(DATABASE)
    filtered = data_forecast.forecast_all(DATABASE, seller_ids=allowed)
    assert filtered["scope"]["quality"] == "solid"
    assert filtered["forecast"] is not None
    assert filtered["forecast"]["september_total"] < all_result["forecast"]["september_total"]
    assert not any(row["model"].startswith("timesfm") for row in filtered["scores"])


@needs_database
def test_rating_bands_sum_to_the_window() -> None:
    items = data.build(DATABASE)
    window = data.select_window(
        items, date(2018, 2, 1), date(2018, 7, 31), [], []
    )
    bands = data.seller_rating_bands(items, window)
    assert np.isclose(sum(band["share"] for band in bands["bands"]), 1.0)
    assert all(band["gmv"] >= 0 for band in bands["bands"])


@needs_database
def test_scenario_focus_returns_ranked_rows() -> None:
    items = data.build(DATABASE)
    minimum = items["purchase_date"].min().date()
    maximum = items["purchase_date"].max().date()
    allowed, excluded = data.seller_split(items, 4)
    focus = data.scenario_focus(
        items,
        allowed,
        excluded,
        date(2018, 2, 1),
        date(2018, 7, 31),
        data.PREVIOUS_PERIOD,
        minimum,
        maximum,
        [],
        [],
    )
    assert focus["categories"]
    assert focus["states"]
    assert focus["categories"][0]["gmv"] >= focus["categories"][-1]["gmv"]
    assert focus["states"][0]["gmv"] >= focus["states"][-1]["gmv"]


def test_market_focus_covers_the_whole_market() -> None:
    items = data.build(DATABASE)
    minimum = items["purchase_date"].min().date()
    maximum = items["purchase_date"].max().date()
    start, end = date(2018, 1, 1), date(2018, 7, 31)
    focus = data.market_focus(
        items,
        start,
        end,
        data.YEAR_OVER_YEAR,
        minimum,
        maximum,
        [],
        [],
    )
    sales, _, _, _ = data.select_windows(
        items, start, end, data.YEAR_OVER_YEAR, minimum, maximum, [], []
    )
    total = data.summarize(sales)["gmv"]
    assert focus["categories"]
    assert focus["states"]
    assert abs(sum(row["gmv"] for row in focus["categories"]) - total) < 1.0
    assert abs(sum(row["gmv"] for row in focus["states"]) - total) < 1.0
    assert any(row["growth"] is not None for row in focus["categories"])


def test_focus_ranking_stays_inside_the_largest_gaps() -> None:
    rows = [
        {"name": f"c{index}", "gmv": 100.0 - index, "growth": float(index)}
        for index in range(10)
    ]
    rows.append({"name": "tiny", "gmv": 1.0, "growth": 10000.0})

    growth = view_forecast._rank_focus(rows, "Fastest growth")
    assert "tiny" not in [row["name"] for row in growth]
    assert growth[0]["name"] == "c9"

    gap = view_forecast._rank_focus(rows, "Biggest gap")
    assert [row["name"] for row in gap][:2] == ["c0", "c1"]
