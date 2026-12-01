"""Zero-shot TimesFM 3 challenger forecasts for the daily GMV series.

Runs four variants on the same expanding-window folds and annual holdout as
`data_forecast`, then writes `timesfm_results.json`. The dashboard reads that
artifact and never imports TimesFM or loads the 330M model.

The weights are non-commercial/non-production. Run offline with:

    python timesfm_forecast.py --database Queries.sqlite --out timesfm_results.json

No Streamlit import.
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import sqlite3
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

import data_forecast

CHECKPOINT = "google/timesfm-3.0-pytorch"
LICENSE = (
    "TimesFM 3.0 weights are non-commercial/non-production; commercial use "
    "requires BigQuery ML or TimesFM 2.5."
)

VARIANTS = {
    "timesfm_u": {
        "past_future": False,
        "past_only": False,
        "description": "TimesFM 3 zero-shot univariate: total GMV only.",
    },
    "timesfm_cal": {
        "past_future": True,
        "past_only": False,
        "description": "TimesFM 3 zero-shot with weekday, holiday, event-window and annual calendar covariates.",
    },
    "timesfm_drivers": {
        "past_future": False,
        "past_only": True,
        "description": "TimesFM 3 zero-shot with daily item count and average item price as past-only covariates.",
    },
    "timesfm_cal_drivers": {
        "past_future": True,
        "past_only": True,
        "description": "TimesFM 3 zero-shot with calendar and volume/price covariates.",
    },
}

CALENDAR_CHANNELS = (
    "weekday_tue",
    "weekday_wed",
    "weekday_thu",
    "weekday_fri",
    "weekday_sat",
    "weekday_sun",
    "holiday",
    "mothers_day_window",
    "fathers_day_window",
    "childrens_day_window",
    "black_friday_week",
    "black_friday_day",
    "annual_sin",
    "annual_cos",
)

# Brazil national holidays for the only years in the extract. Moveable feasts
# are derived from Easter in `_holiday_days`.
FIXED_HOLIDAYS = {
    date(2017, 1, 1),
    date(2017, 4, 21),
    date(2017, 5, 1),
    date(2017, 9, 7),
    date(2017, 10, 12),
    date(2017, 11, 2),
    date(2017, 11, 15),
    date(2017, 12, 25),
    date(2018, 1, 1),
    date(2018, 4, 21),
    date(2018, 5, 1),
    date(2018, 9, 7),
    date(2018, 10, 12),
    date(2018, 11, 2),
    date(2018, 11, 15),
    date(2018, 12, 25),
}
EASTER = {2017: date(2017, 4, 16), 2018: date(2018, 4, 1)}


# --------------------------------------------------------------------------------------
# Calendar covariates (Tier 1)
# --------------------------------------------------------------------------------------


def _nth_weekday(year: int, month: int, weekday: int, count: int) -> date:
    """`count`-th `weekday` (Monday=0) of the month."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (count - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    """Last `weekday` (Monday=0) of the month."""
    last = date(year, month, calendar.monthrange(year, month)[1])
    return last - timedelta(days=(last.weekday() - weekday) % 7)


@lru_cache(maxsize=4)
def _event_days(year: int) -> dict[str, frozenset[date]]:
    """Calendar-event day sets for one year; the extract only has 2017-2018."""
    if year not in EASTER:
        raise ValueError(f"no holiday table for {year}; extend FIXED_HOLIDAYS/EASTER")
    easter = EASTER[year]
    mothers_day = _nth_weekday(year, 5, 6, 2)
    fathers_day = _nth_weekday(year, 8, 6, 2)
    black_friday = _last_weekday(year, 11, 4)
    holidays = {day for day in FIXED_HOLIDAYS if day.year == year}
    holidays.update(
        {
            easter - timedelta(days=48),  # Carnival Monday
            easter - timedelta(days=47),  # Carnival Tuesday
            easter - timedelta(days=2),  # Good Friday
            easter + timedelta(days=60),  # Corpus Christi
        }
    )
    return {
        "holiday": frozenset(holidays),
        "mothers_day_window": frozenset(
            mothers_day - timedelta(days=offset) for offset in range(14)
        ),
        "fathers_day_window": frozenset(
            fathers_day - timedelta(days=offset) for offset in range(14)
        ),
        "childrens_day_window": frozenset(
            date(year, 10, 5) + timedelta(days=offset) for offset in range(8)
        ),
        "black_friday_week": frozenset(
            black_friday + timedelta(days=offset) for offset in range(-7, 2)
        ),
        "black_friday_day": frozenset({black_friday}),
    }


def calendar_covariates(dates: pd.DatetimeIndex) -> np.ndarray:
    """Tier 1 covariates, `float32` of shape `(len(CALENDAR_CHANNELS), len(dates))`.

    Raises for any year without a holiday table, so a future extract cannot
    silently receive the wrong holidays.
    """
    index = pd.DatetimeIndex(dates)
    years = {stamp.year for stamp in index}
    for year in years:
        if year not in EASTER:
            raise ValueError(f"no holiday table for {year}; extend FIXED_HOLIDAYS/EASTER")

    channels = np.zeros((len(CALENDAR_CHANNELS), len(index)), dtype=np.float32)
    positions = {name: row for row, name in enumerate(CALENDAR_CHANNELS)}
    events = {year: _event_days(year) for year in years}

    for column, stamp in enumerate(index):
        day = stamp.date()
        weekday = day.weekday()
        # Monday is the omitted weekday baseline.
        if weekday >= 1:
            channels[positions[f"weekday_{('tue', 'wed', 'thu', 'fri', 'sat', 'sun')[weekday - 1]}"]][column] = 1.0
        year_events = events[day.year]
        for name in (
            "holiday",
            "mothers_day_window",
            "fathers_day_window",
            "childrens_day_window",
            "black_friday_week",
            "black_friday_day",
        ):
            if day in year_events[name]:
                channels[positions[name]][column] = 1.0
        angle = 2.0 * np.pi * stamp.dayofyear / 365.25
        channels[positions["annual_sin"]][column] = np.sin(angle)
        channels[positions["annual_cos"]][column] = np.cos(angle)
    return channels


# --------------------------------------------------------------------------------------
# Daily volume/price features (Tier 2)
# --------------------------------------------------------------------------------------


def build_daily_features(database_path: str | Path) -> pd.DataFrame:
    """Daily GMV, item-row count and average item price on the canonical index.

    `items` is the item-row count, so `gmv == items * avg_item_price` holds by
    construction; order counts would make `gmv / orders` circular.
    """
    series = data_forecast.build_sales_series(database_path)
    values = series["values"]
    kept_start = series["kept_start"]
    data_end = series["data_end"]
    if not values:
        raise ValueError("no usable history for daily features")

    query = """
        SELECT date(o.order_purchase_timestamp) AS day,
               COUNT(oi.price) AS items,
               AVG(CAST(oi.price AS REAL)) AS avg_item_price
        FROM Raw_orders o
        JOIN Raw_order_item oi ON oi.order_id = o.order_id
        WHERE o.order_purchase_timestamp >= ? AND o.order_purchase_timestamp < ?
        GROUP BY 1
        ORDER BY 1
    """
    params = [
        f"{kept_start} 00:00:00",
        f"{data_end + timedelta(days=1)} 00:00:00",
    ]
    with sqlite3.connect(database_path) as connection:
        frame = pd.read_sql_query(query, connection, params=params, parse_dates=["day"])

    canonical_index = pd.date_range(kept_start, periods=len(values), freq="D")
    frame = frame.set_index("day").reindex(canonical_index)
    items = frame["items"].fillna(0.0).astype(float)
    price = (
        frame["avg_item_price"]
        .astype(float)
        .interpolate(method="linear")
        .bfill()
        .ffill()
    )
    if price.isna().any():
        raise ValueError("avg_item_price is empty")

    features = pd.DataFrame(
        {
            "gmv": np.asarray(values, dtype=float),
            "items": items.to_numpy(dtype=float),
            "avg_item_price": price.to_numpy(dtype=float),
        },
        index=canonical_index,
    )
    assert len(features) == len(values)
    assert features.index.equals(canonical_index)
    return features


# --------------------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def load_model(device: str):
    """Load the 330M checkpoint once; cached per device."""
    try:
        from timesfm3 import TimesFM3Forecaster
    except ImportError as exc:
        raise SystemExit(
            'TimesFM 3 is not installed. Run: pip install "timesfm[torch]"'
        ) from exc
    return TimesFM3Forecaster.from_pretrained(
        CHECKPOINT,
        device=device,
        per_core_batch_size=1,
    )


def predict_variant(model, target, horizon, past_only, past_future) -> np.ndarray:
    """One zero-shot forecast; the median quantile, clipped at zero."""
    out = model.predict(
        np.asarray(target, dtype=np.float32),
        horizon=horizon,
        past_only_covariates=past_only,
        past_future_covariates=past_future,
        return_quantiles=False,
        make_positive=True,
        use_znorm=False,
    )
    point = np.asarray(out.forecast, dtype=float)
    if point.shape != (horizon,):
        raise ValueError(f"expected ({horizon},), got {point.shape}")
    if not np.isfinite(point).all():
        raise ValueError("TimesFM returned non-finite values")
    return np.clip(point, 0.0, None)


# --------------------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------------------


def _covariates(features: pd.DataFrame, index: pd.DatetimeIndex, config: dict, future):
    past_only = (
        features.loc[index, ["items", "avg_item_price"]].to_numpy(np.float32).T
        if config["past_only"]
        else None
    )
    past_future = (
        calendar_covariates(index.append(future)) if config["past_future"] else None
    )
    return past_only, past_future


def evaluate_variants(features, folds, horizon, model, variants=None) -> dict:
    """Score each variant on the same expanding-window folds."""
    variants = VARIANTS if variants is None else variants
    actual = np.concatenate([fold["actual"] for fold in folds])
    results: dict[str, dict] = {}
    for name, config in variants.items():
        fold_predictions = []
        for fold in folds:
            train = fold["train"]
            future = pd.date_range(
                train.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D"
            )
            past_only, past_future = _covariates(features, train.index, config, future)
            fold_predictions.append(
                predict_variant(
                    model,
                    train.to_numpy(np.float32),
                    horizon,
                    past_only,
                    past_future,
                )
            )
        predicted = np.concatenate(fold_predictions)
        results[name] = {
            "predictions": fold_predictions,
            "wape": data_forecast.wape(actual, predicted),
            "mae": data_forecast.mae(actual, predicted),
            "bias": float(np.sum(predicted - actual) / np.sum(actual)),
        }
    return results


def annual_variant_scores(features, history, model, variants=None) -> dict:
    """Score each variant on Sep-Nov 2017, trained through Aug 2017."""
    variants = VARIANTS if variants is None else variants
    train = history[history.index <= pd.Timestamp(data_forecast.ANNUAL_TRAIN_END)]
    test = history[
        (history.index >= pd.Timestamp(data_forecast.ANNUAL_TEST_START))
        & (history.index <= pd.Timestamp(data_forecast.ANNUAL_TEST_END))
    ]
    if len(train) < data_forecast.MIN_TRAIN_DAYS or len(test) < data_forecast.MIN_FOLD_DAYS:
        return {}
    horizon = len(test)
    actual = test.to_numpy(dtype=float)
    september = test.index.month == 9
    scores: dict[str, dict] = {}
    for name, config in variants.items():
        past_only, past_future = _covariates(features, train.index, config, test.index)
        point = predict_variant(
            model, train.to_numpy(np.float32), horizon, past_only, past_future
        )
        scores[name] = {
            "annual_wape": data_forecast.wape(actual, point),
            "annual_september_wape": data_forecast.wape(actual[september], point[september]),
        }
    return scores


def final_variant_forecasts(features, history, horizon, model, variants=None) -> dict:
    """Forecast the 41 days after the last complete day for each variant."""
    variants = VARIANTS if variants is None else variants
    future = pd.date_range(
        history.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D"
    )
    forecasts: dict[str, dict] = {}
    for name, config in variants.items():
        past_only, past_future = _covariates(features, history.index, config, future)
        point = predict_variant(
            model,
            history.to_numpy(np.float32),
            horizon,
            past_only,
            past_future,
        )
        forecasts[name] = {
            "dates": [stamp.date().isoformat() for stamp in future],
            "values": point.tolist(),
            "september_total": float(
                sum(value for stamp, value in zip(future, point) if stamp.month == 9)
            ),
        }
    return forecasts


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", default="Queries.sqlite")
    parser.add_argument(
        "--out", default=str(Path(__file__).with_name("timesfm_results.json"))
    )
    parser.add_argument("--device", default="cpu")
    parser.add_argument(
        "--variants",
        default=",".join(VARIANTS),
        help="comma-separated subset of: " + ", ".join(VARIANTS),
    )
    args = parser.parse_args(argv)

    names = [name.strip() for name in args.variants.split(",") if name.strip()]
    unknown = [name for name in names if name not in VARIANTS]
    if unknown:
        parser.error(f"unknown variant(s): {', '.join(unknown)}")
    variants = {name: VARIANTS[name] for name in names}

    series = data_forecast.build_sales_series(args.database)
    if not series["values"]:
        raise SystemExit("no usable history after trimming")
    history = pd.Series(
        series["values"],
        index=pd.date_range(series["kept_start"], periods=len(series["values"]), freq="D"),
    )

    split = data_forecast.backtest_folds(history, data_forecast.HORIZON)
    if split is None:
        raise SystemExit("not enough data for the expanding-window backtest")
    if split["horizon"] != data_forecast.HORIZON:
        raise SystemExit(
            f"backtest horizon {split['horizon']} != data_forecast.HORIZON "
            f"{data_forecast.HORIZON}"
        )

    features = build_daily_features(args.database)
    if not features.index.equals(history.index):
        raise SystemExit("daily features are not aligned with the GMV history")

    model = load_model(args.device)
    recent = evaluate_variants(features, split["folds"], split["horizon"], model, variants)
    annual = annual_variant_scores(features, history, model, variants)
    final = final_variant_forecasts(features, history, data_forecast.HORIZON, model, variants)

    payload = {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "checkpoint": CHECKPOINT,
        "package": f"timesfm=={version('timesfm')}",
        "license": LICENSE,
        "database_mtime": round(os.path.getmtime(args.database), 3),
        "history_start": series["kept_start"].isoformat(),
        "history_end": series["data_end"].isoformat(),
        "n_days": len(history),
        "horizon": data_forecast.HORIZON,
        "variants": {
            name: {
                "description": VARIANTS[name]["description"],
                "config": {
                    "past_future": VARIANTS[name]["past_future"],
                    "past_only": VARIANTS[name]["past_only"],
                },
                "predictions": [point.tolist() for point in recent[name]["predictions"]],
                "wape": recent[name]["wape"],
                "mae": recent[name]["mae"],
                "bias": recent[name]["bias"],
                "annual_wape": annual.get(name, {}).get("annual_wape"),
                "annual_september_wape": annual.get(name, {}).get("annual_september_wape"),
                "forecast": final[name],
            }
            for name in variants
        },
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    print(f"checkpoint: {CHECKPOINT} ({payload['package']})")
    print(f"license: {LICENSE}")
    print(
        f"{'variant':<22} {'recent':>7} {'MAE':>12} {'bias':>7} "
        f"{'Sep-Nov 2017':>12} {'Sep 2017':>9} {'Sep 2018 total':>15}"
    )
    for name in variants:
        item = payload["variants"][name]
        annual_wape = item["annual_wape"]
        september_wape = item["annual_september_wape"]
        annual_text = "n/a" if annual_wape is None else f"{annual_wape * 100:.1f}%"
        september_text = "n/a" if september_wape is None else f"{september_wape * 100:.1f}%"
        print(
            f"{name:<22} {item['wape'] * 100:6.1f}% {item['mae']:>12,.2f} "
            f"{item['bias'] * 100:6.1f}% {annual_text:>12} {september_text:>9} "
            f"{item['forecast']['september_total']:>15,.0f}"
        )
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
