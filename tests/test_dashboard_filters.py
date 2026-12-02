"""Regression tests for the dashboard filter chain."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

import data

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "Queries.sqlite"
needs_database = pytest.mark.skipif(
    not DATABASE.exists(), reason="Queries.sqlite is not available"
)


@needs_database
def test_map_and_locations_follow_the_state_filter() -> None:
    items = data.build(DATABASE)
    minimum = items["purchase_date"].min().date()
    maximum = items["purchase_date"].max().date()
    start, end = date(2018, 3, 1), date(2018, 8, 29)
    centroids = data.load_state_centroids(DATABASE)
    city_centroids = data.load_city_centroids(DATABASE)

    bundle = data.build_dashboard(
        items,
        start,
        end,
        data.PREVIOUS_PERIOD,
        start,
        end,
        minimum,
        maximum,
        ["SP"],
        [],
        centroids,
        city_centroids,
    )

    points = bundle["maps"]["States"]["points"]
    assert set(points["state"]) == {"SP"}
    locations = bundle["location_tables"]["States"]["Top 5 by sales"]
    assert set(locations["state"]) == {"SP"}
    # The seller table is built from the same filtered frame.
    assert bundle["sellers"]["revenue"].sum() == pytest.approx(
        bundle["sales"]["gmv"]
    )
