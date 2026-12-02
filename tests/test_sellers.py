"""Tests for seller performance: top category, revenue change, star rating."""

from __future__ import annotations

import pandas as pd

import data
import view

COLUMNS = [
    "seller_id",
    "order_id",
    "price",
    "review_score",
    "delivery_days",
    "delay_days",
    "product_category_english",
]


def _frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=COLUMNS)


def _sales() -> pd.DataFrame:
    return _frame(
        [
            # Seller A earns more from health_beauty than from computers.
            {"seller_id": "A", "order_id": "o1", "price": 100.0, "review_score": 5.0,
             "delivery_days": 3.0, "delay_days": -1.0,
             "product_category_english": "health_beauty"},
            {"seller_id": "A", "order_id": "o2", "price": 50.0, "review_score": 4.0,
             "delivery_days": 4.0, "delay_days": -1.0,
             "product_category_english": "health_beauty"},
            {"seller_id": "A", "order_id": "o3", "price": 30.0, "review_score": 4.0,
             "delivery_days": 5.0, "delay_days": 0.0,
             "product_category_english": "computers"},
            {"seller_id": "B", "order_id": "o4", "price": 500.0, "review_score": 3.4,
             "delivery_days": 2.0, "delay_days": -2.0,
             "product_category_english": "computers"},
            {"seller_id": "C", "order_id": "o5", "price": 10.0, "review_score": 3.4,
             "delivery_days": 6.0, "delay_days": 2.0,
             "product_category_english": "toys"},
        ]
    )


def _previous() -> pd.DataFrame:
    return _frame(
        [
            {"seller_id": "A", "order_id": "p1", "price": 120.0, "review_score": 4.0,
             "delivery_days": 4.0, "delay_days": 0.0,
             "product_category_english": "health_beauty"},
            {"seller_id": "B", "order_id": "p2", "price": 400.0, "review_score": 4.0,
             "delivery_days": 3.0, "delay_days": -1.0,
             "product_category_english": "computers"},
        ]
    )


def test_top_category_is_highest_revenue_not_most_rows() -> None:
    performance = data.seller_performance(_sales(), _previous()).set_index("seller_id")
    # health_beauty has two rows and more revenue than computers for seller A.
    assert performance.loc["A", "product_category_english"] == "health_beauty"
    assert performance.loc["B", "product_category_english"] == "computers"
    assert performance.loc["C", "product_category_english"] == "toys"


def test_seller_change_uses_the_comparison_window() -> None:
    performance = data.seller_performance(_sales(), _previous()).set_index("seller_id")
    assert abs(performance.loc["A", "change"] - 50.0) < 1e-9
    assert abs(performance.loc["B", "change"] - 25.0) < 1e-9
    # Seller C has no previous revenue, so it is new rather than a percentage.
    assert performance.loc["C", "previous_revenue"] == 0.0
    assert pd.isna(performance.loc["C", "change"])


def test_seller_change_without_any_comparison() -> None:
    performance = data.seller_performance(_sales(), _sales().iloc[0:0])
    assert performance["change"].isna().all()
    assert (performance["previous_revenue"] == 0.0).all()


def test_seller_overall_late_share() -> None:
    overall = data.seller_overall(_sales())
    # o1, o2 and o4 are early, o3 is on time, o5 is late.
    assert overall["late_orders"] == 1
    assert overall["delay_orders"] == 5
    assert abs(overall["late_share"] - 0.2) < 1e-9


def test_star_rating_paints_half_stars() -> None:
    assert "width:70%" in view.star_rating(3.4)
    assert "3.40" in view.star_rating(3.4)
    assert "width:80%" in view.star_rating(4.0)
    assert "width:100%" in view.star_rating(5.0)
    assert "width:0%" in view.star_rating(0.0)
    assert "n/a" in view.star_rating(None)


def test_seller_change_chips() -> None:
    assert "n/a" in view._seller_change_chip(None, 0.0, False)
    assert "new" in view._seller_change_chip(None, 0.0, True)
    up = view._seller_change_chip(50.0, 120.0, True)
    assert "chip up" in up and "50.0%" in up
    down = view._seller_change_chip(-4.5, 100.0, True)
    assert "chip down" in down and "4.5%" in down


def test_seller_late_share_per_seller() -> None:
    performance = data.seller_performance(_sales(), _previous()).set_index("seller_id")
    # Seller A has three delivered orders, none after the promise.
    assert performance.loc["A", "late_share"] == 0.0
    # Seller C has one order and it is late.
    assert performance.loc["C", "late_share"] == 1.0


def test_seller_late_share_format() -> None:
    zero = view._seller_late_share(0.0)
    assert "good" in zero and "0.0%" in zero
    late = view._seller_late_share(0.64)
    assert "bad" in late and "64.0%" in late
    assert "n/a" in view._seller_late_share(None)
