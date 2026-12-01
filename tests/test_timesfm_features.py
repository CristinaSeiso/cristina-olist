"""Tests for the TimesFM challengers: calendar channels, features, artifact."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import data_forecast
import timesfm_forecast

ROOT = Path(__file__).resolve().parents[1]


def _day_values(day: str) -> dict[str, float]:
    frame = timesfm_forecast.calendar_covariates(pd.DatetimeIndex([day]))
    return {
        name: float(frame[row, 0])
        for row, name in enumerate(timesfm_forecast.CALENDAR_CHANNELS)
    }


def test_calendar_shape_and_channels() -> None:
    dates = pd.date_range("2017-01-05", "2018-09-30", freq="D")
    frame = timesfm_forecast.calendar_covariates(dates)
    assert len(timesfm_forecast.CALENDAR_CHANNELS) == 14
    assert frame.shape == (14, len(dates))
    assert frame.dtype == np.float32


def test_calendar_events() -> None:
    # Mother's Day 2018 is the second Sunday of May; the window is 14 days.
    assert _day_values("2018-05-13")["mothers_day_window"] == 1.0
    assert _day_values("2018-04-30")["mothers_day_window"] == 1.0
    assert _day_values("2018-04-29")["mothers_day_window"] == 0.0

    # Father's Day 2018 is the second Sunday of August.
    assert _day_values("2018-08-12")["fathers_day_window"] == 1.0
    assert _day_values("2018-07-30")["fathers_day_window"] == 1.0
    assert _day_values("2018-07-29")["fathers_day_window"] == 0.0

    assert _day_values("2018-10-12")["childrens_day_window"] == 1.0
    assert _day_values("2018-10-05")["childrens_day_window"] == 1.0
    assert _day_values("2018-10-04")["childrens_day_window"] == 0.0

    # Black Friday 2017 was 24 November; the week runs 17 to 25 November.
    assert _day_values("2017-11-24")["black_friday_day"] == 1.0
    assert _day_values("2017-11-17")["black_friday_week"] == 1.0
    assert _day_values("2017-11-25")["black_friday_week"] == 1.0
    assert _day_values("2017-11-16")["black_friday_week"] == 0.0

    # Fixed and Easter-derived Brazilian holidays.
    assert _day_values("2018-09-07")["holiday"] == 1.0
    assert _day_values("2018-09-06")["holiday"] == 0.0
    assert _day_values("2018-02-12")["holiday"] == 1.0  # Carnival Monday
    assert _day_values("2018-02-13")["holiday"] == 1.0  # Carnival Tuesday
    assert _day_values("2018-03-30")["holiday"] == 1.0  # Good Friday
    assert _day_values("2018-05-31")["holiday"] == 1.0  # Corpus Christi

    # Monday is the omitted weekday baseline; Tuesday has its own channel.
    monday = _day_values("2018-08-20")
    assert all(
        monday[name] == 0.0
        for name in (
            "weekday_tue",
            "weekday_wed",
            "weekday_thu",
            "weekday_fri",
            "weekday_sat",
            "weekday_sun",
        )
    )
    assert _day_values("2018-08-21")["weekday_tue"] == 1.0


def test_calendar_rejects_out_of_range() -> None:
    with pytest.raises(ValueError):
        timesfm_forecast.calendar_covariates(pd.DatetimeIndex(["2019-01-01"]))


def test_daily_features_alignment() -> None:
    database = ROOT / "Queries.sqlite"
    if not database.exists():
        pytest.skip("Queries.sqlite is not available")
    features = timesfm_forecast.build_daily_features(database)
    series = data_forecast.build_sales_series(database)
    assert len(features) == 593
    assert features.index[0] == pd.Timestamp("2017-01-05")
    assert features.index[-1] == pd.Timestamp("2018-08-20")
    assert not features[["items", "avg_item_price"]].isna().any().any()
    assert features["items"].min() > 0
    assert np.allclose(features["gmv"], series["values"])


class _FakeModel:
    """Records the arguments `predict_variant` passes and returns ones."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def predict(
        self,
        context,
        horizon,
        past_only_covariates=None,
        past_future_covariates=None,
        **kwargs,
    ):
        self.calls.append(
            {
                "context": np.asarray(context),
                "horizon": horizon,
                "past_only": None
                if past_only_covariates is None
                else np.asarray(past_only_covariates),
                "past_future": None
                if past_future_covariates is None
                else np.asarray(past_future_covariates),
                "kwargs": kwargs,
            }
        )
        return SimpleNamespace(forecast=np.ones(horizon, dtype=np.float32))


def test_predict_variant_shapes() -> None:
    model = _FakeModel()
    target = np.arange(50, dtype=np.float32)
    past_only = np.ones((2, 50), dtype=np.float32)
    past_future = np.ones((14, 55), dtype=np.float32)

    cases = (
        (None, None),
        (past_only, None),
        (None, past_future),
        (past_only, past_future),
    )
    for only, future in cases:
        point = timesfm_forecast.predict_variant(model, target, 5, only, future)
        assert point.shape == (5,)
        assert np.isfinite(point).all()
        assert (point >= 0.0).all()

    assert model.calls[0]["past_only"] is None
    assert model.calls[0]["past_future"] is None
    assert model.calls[1]["past_only"].shape == (2, 50)
    assert model.calls[1]["past_future"] is None
    assert model.calls[2]["past_only"] is None
    assert model.calls[2]["past_future"].shape == (14, 55)
    assert model.calls[3]["past_only"].shape == (2, 50)
    assert model.calls[3]["past_future"].shape == (14, 55)
    for call in model.calls:
        assert call["context"].shape == (50,)
        assert call["horizon"] == 5
        assert call["kwargs"] == {
            "return_quantiles": False,
            "make_positive": True,
            "use_znorm": False,
        }


def test_stale_artifact(tmp_path: Path) -> None:
    database = tmp_path / "empty.sqlite"
    database.write_bytes(b"")
    artifact = tmp_path / "timesfm_results.json"
    artifact.write_text(
        json.dumps({"schema_version": 1, "database_mtime": -1.0}), encoding="utf-8"
    )
    history = pd.Series(
        np.ones(593), index=pd.date_range("2017-01-05", periods=593, freq="D")
    )
    series = {
        "kept_start": date(2017, 1, 5),
        "data_end": date(2018, 8, 20),
    }
    loaded, reason = data_forecast.load_timesfm_artifact(
        str(database), series, history, 41, artifact_path=artifact
    )
    assert loaded is None
    assert reason is not None
    assert "database" in reason
