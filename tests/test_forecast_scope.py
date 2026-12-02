"""Tests for the filtered forecast scopes: series, layers, volume tiers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import data
import data_forecast

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "Queries.sqlite"
needs_database = pytest.mark.skipif(
    not DATABASE.exists(), reason="Queries.sqlite is not available"
)


def _series(orders: list[int], value: float = 1.0) -> dict:
    return {"orders": orders, "values": [value] * len(orders)}


def test_scope_quality_tiers() -> None:
    assert data_forecast.scope_summary(_series([10] * 123))["quality"] == "solid"
    # Two orders a day is thin but not hopeless.
    assert data_forecast.scope_summary(_series([2] * 123))["quality"] == "thin"
    # Mostly-zero days are insufficient even at a few orders per day.
    assert data_forecast.scope_summary(_series([0] * 123))["quality"] == "insufficient"
    assert data_forecast.scope_summary(_series([0.5] * 123))["quality"] == "insufficient"
    # Alternating days: half the days are empty, so the tier drops to thin.
    assert data_forecast.scope_summary(_series([10, 0] * 61 + [10]))["quality"] == "thin"
    # 60% empty days crosses the insufficient line.
    assert data_forecast.scope_summary(_series([0] * 74 + [10] * 49))["quality"] == "insufficient"


def test_scope_uses_recent_window_only() -> None:
    # An old dead stretch must not condemn a scope that is healthy now.
    orders = [0] * 100 + [10] * 123
    scope = data_forecast.scope_summary(_series(orders))
    assert scope["quality"] == "solid"
    assert scope["window"] == 123


@needs_database
def test_filtered_series_keeps_canonical_window() -> None:
    full = data_forecast.build_sales_series(DATABASE)
    sp = data_forecast.build_sales_series(DATABASE, ("SP",))
    category = data_forecast.build_sales_series(DATABASE, (), ("health_beauty",))

    assert sp["kept_start"] == full["kept_start"]
    assert sp["data_end"] == full["data_end"]
    assert len(sp["values"]) == len(full["values"])
    assert len(sp["orders"]) == len(full["values"])
    assert 0 < sum(sp["values"]) < sum(full["values"])
    assert sum(sp["orders"]) < sum(full["orders"])

    assert category["kept_start"] == full["kept_start"]
    assert sum(category["values"]) < sum(full["values"])


@needs_database
def test_category_filter_matches_item_level_sum() -> None:
    category = "health_beauty"
    scoped = data_forecast.build_sales_series(DATABASE, (), (category,))
    with sqlite3.connect(DATABASE) as connection:
        expected = connection.execute(
            f"""
            SELECT SUM(CAST(oi.price AS REAL))
            FROM Raw_order_item oi
            JOIN Raw_orders o ON o.order_id = oi.order_id
            LEFT JOIN Raw_products p ON p.product_id = oi.product_id
            LEFT JOIN Raw_product_category pc
                ON pc.product_category_name = p.product_category_name
            WHERE {data_forecast.CATEGORY_ENGLISH_SQL} = ?
              AND o.order_purchase_timestamp >= '2017-01-05 00:00:00'
              AND o.order_purchase_timestamp < '2018-08-21 00:00:00'
            """,
            (category,),
        ).fetchone()[0]
    # The series must equal item prices only: no payment imputation is
    # attributed to a category, because payment-only orders have no category.
    assert abs(sum(scoped["values"]) - expected) < 1.0


@needs_database
def test_category_status_layers_sum_to_series() -> None:
    scoped = data_forecast.build_sales_series(DATABASE, (), ("health_beauty",))
    layers = data_forecast.status_layers(
        DATABASE, scoped["kept_start"], scoped["data_end"], (), ("health_beauty",)
    )
    assert abs(sum(layers["totals"].values()) - sum(scoped["values"])) < 1.0


@needs_database
def test_insufficient_scope_skips_forecast_and_timesfm() -> None:
    result = data_forecast.forecast_all(DATABASE, ("RR",), ("health_beauty",))
    assert result["scope"]["quality"] == "insufficient"
    assert result["scores"] == []
    assert result["forecast"] is None
    # The history is still there for the chart.
    assert result["history"]["values"]
    assert any("not enough volume" in note for note in result["notes"])


@needs_database
def test_filtered_scope_hides_timesfm_rows() -> None:
    result = data_forecast.forecast_all(DATABASE, ("SP",))
    assert result["scope"]["quality"] == "solid"
    assert result["scores"]
    assert not any(row["model"].startswith("timesfm") for row in result["scores"])
    assert any("hidden while region or category filters" in note for note in result["notes"])


@needs_database
def test_scores_only_contain_the_ensemble_composition() -> None:
    result = data_forecast.forecast_all(DATABASE)
    members = result["ensemble_members"]
    assert len(members) == 3
    assert len(set(members)) == 3
    assert "ensemble" not in members
    assert all(not name.startswith("timesfm") for name in members)
    assert all(name in result["forecasts"] for name in members)

    names = {row["model"] for row in result["scores"]}
    timesfm = {name for name in names if name.startswith("timesfm")}
    assert names == set(members) | {"ensemble"} | timesfm
    assert result["default_model"] == "ensemble"
    assert np.isfinite(result["baseline_wape"])


def test_annual_holdout_needs_selling_days() -> None:
    index = pd.date_range("2017-01-01", "2017-11-30", freq="D")
    values = np.where(index < pd.Timestamp("2017-09-01"), 100.0, 0.0)
    history = pd.Series(values, index=index)
    assert data_forecast.annual_holdout_scores(history) == {}


def _performance(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _sales_rows(count: int) -> list[dict]:
    return [
        {
            "product_category_english": f"category_{value:02d}",
            "current_sales": float(value),
            "current_orders": 100,
            "previous_sales": 50.0,
            "pop": value / 50.0 - 1.0,
        }
        for value in range(1, count + 1)
    ]


def test_percentile_sales_top_decile() -> None:
    frame = _performance(_sales_rows(10))
    chosen = data.percentile_categories(frame, "Sales", 0.90, 1.00)
    # Rank 10 is percentile 1.0 and rank 9 is 0.9, both inside the range.
    assert chosen["product_category_english"].tolist() == [
        "category_10",
        "category_09",
    ]
    assert chosen["percentile"].tolist() == [1.0, 0.9]


def test_percentile_range_is_order_independent() -> None:
    frame = _performance(_sales_rows(10))
    forward = data.percentile_categories(frame, "Sales", 0.90, 1.00)
    backward = data.percentile_categories(frame, "Sales", 1.00, 0.90)
    assert forward["product_category_english"].tolist() == backward[
        "product_category_english"
    ].tolist()


def test_percentile_ties_are_kept_together() -> None:
    rows = [
        {
            "product_category_english": f"tied_{letter}",
            "current_sales": 5.0,
            "current_orders": 100,
            "previous_sales": 5.0,
            "pop": 0.0,
        }
        for letter in ("a", "b", "c", "d", "e")
    ]
    chosen = data.percentile_categories(_performance(rows), "Sales", 0.90, 1.00)
    # Every tied row shares the maximum rank, so the whole group is kept.
    assert len(chosen) == 5


def test_growth_floor_excludes_thin_and_new_categories() -> None:
    rows = [
        {
            "product_category_english": "thin",
            "current_sales": 10.0,
            "current_orders": data.MIN_VOLUME - 1,
            "previous_sales": 1.0,
            "pop": 9.0,
        },
        {
            "product_category_english": "new",
            "current_sales": 500.0,
            "current_orders": 40,
            "previous_sales": 0.0,
            "pop": None,
        },
        {
            "product_category_english": "solid",
            "current_sales": 1000.0,
            "current_orders": 50,
            "previous_sales": 500.0,
            "pop": 1.0,
        },
    ]
    frame = _performance(rows)
    eligible, column = data.percentile_eligible(frame, "Growth")
    assert column == "pop"
    assert eligible["product_category_english"].tolist() == ["solid"]
    chosen = data.percentile_categories(frame, "Growth", 0.00, 1.00)
    assert chosen["product_category_english"].tolist() == ["solid"]


def test_growth_percentile_with_no_eligible_category() -> None:
    rows = [
        {
            "product_category_english": "only",
            "current_sales": 10.0,
            "current_orders": 2,
            "previous_sales": 1.0,
            "pop": 9.0,
        }
    ]
    chosen = data.percentile_categories(_performance(rows), "Growth", 0.00, 1.00)
    assert chosen.empty
