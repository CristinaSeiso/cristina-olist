# The TimesFM 3 challenger experiment

Four zero-shot **TimesFM 3** forecasts were added as challengers to the daily
GMV dashboard. They are evaluated on the same 3 expanding-window folds and the
same Sep-Nov 2017 annual holdout as the classical models. They are **not**
defaults: the `ensemble` remains the dashboard default, and no challenger wins.

| Item | Value |
|---|---|
| Checkpoint | `google/timesfm-3.0-pytorch` |
| Package | `timesfm==3.0.2` (module `timesfm3`) |
| License | Weights are non-commercial/non-production; commercial use requires BigQuery ML or TimesFM 2.5 |
| Device | CPU, `per_core_batch_size=1` |
| Artifact | `timesfm_results.json`, schema version 1 |
| Generated | 2026-12-01T07:12:28Z |
| Database | `Queries.sqlite`, mtime `1795663914.0` |

## Data and target

The target is the canonical daily GMV series from
`data_forecast.build_sales_series`: item price by purchase date, every order
status, incomplete extract tail removed. It has **593 complete days**,
2017-01-05 through 2018-08-20. The forecast horizon is **41 days**,
2018-08-21 through 2018-09-30, so calendar September is fully covered.

No variant changes the target. There is no fine-tuning, no category/state
panel, and no weather, economic, or FX covariate in this experiment.

## The four variants

| Name | Past-only covariates | Past-future covariates | Description |
|---|---|---|---|
| `timesfm_u` | none | none | Univariate: total GMV only |
| `timesfm_cal` | none | 14 calendar channels | Weekday, holiday, event windows, annual harmonics |
| `timesfm_drivers` | 2 channels | none | Daily item-row count and average item price |
| `timesfm_cal_drivers` | 2 channels | 14 calendar channels | Calendar plus volume/price |

Calendar channels, in order: `weekday_tue` … `weekday_sun` (Monday is the
baseline), `holiday`, `mothers_day_window`, `fathers_day_window`,
`childrens_day_window`, `black_friday_week`, `black_friday_day`,
`annual_sin`, `annual_cos`. Holidays cover the Brazilian national set plus the
Easter-derived Carnival Monday/Tuesday, Good Friday, and Corpus Christi, for
2017-2018 only; any other year raises instead of guessing.

The volume/price channels are the daily item-row count and the average item
price. `items` is a count of item rows, so `items * avg_item_price` is the
item-row revenue; the target GMV additionally includes the payment-imputed
value for orders that have no item rows. Order counts were not used, because
`gmv / orders` would be circular.

## How it is run

1. Build the canonical history exactly as `forecast_all` does.
2. Build the 3 expanding-window folds with a 41-day horizon.
3. For each variant, for each fold: train on the fold history, append the
   future dates to the calendar covariate window, and call
   `TimesFM3Forecaster.predict`.
4. Use the returned **median** (`q0.5`) point forecast, with
   `make_positive=True` and `use_znorm=False`; clip at zero. The median matches
   the L1 basis of WAPE/MAE, so quantiles are not averaged.
5. Score on the pooled fold predictions with the existing `wape` and `mae`.
6. Repeat once on the Sep-Nov 2017 annual holdout (train through 2017-08-31,
   test 2017-09-01 to 2017-11-30, horizon 91).
7. Refit on the full 593 days and forecast the 41 future days.

## Output

Recent backtest = 3 folds × 41 days, pooled. Bias is
`sum(predicted - actual) / sum(actual)`.

| Variant | Recent WAPE | MAE | Bias | Sep-Nov 2017 WAPE | Sep 2017 WAPE | Sep 2018 total |
|---|---:|---:|---:|---:|---:|---:|
| `timesfm_u` | 35.4% | R$ 11,170.13 | −23.6% | 30.2% | 18.1% | R$ 1,077,069 |
| `timesfm_cal` | 35.0% | R$ 11,053.90 | −22.7% | 30.4% | 17.8% | R$ 1,085,251 |
| `timesfm_drivers` | 35.3% | R$ 11,142.94 | −22.4% | 32.5% | 18.9% | R$ 1,091,276 |
| `timesfm_cal_drivers` | 36.3% | R$ 11,466.74 | −24.4% | 32.9% | 19.3% | R$ 1,065,262 |

The best challenger is `timesfm_cal` at 35.0% recent WAPE. Calendar
covariates improve on the univariate model by 0.4 points of WAPE; the
volume/price pair does not help, alone or combined with calendar.

All four models under-forecast the recent folds by 22–24% of actual GMV, and
under-forecast the annual holdout as well. This is a level bias, not a
weekday-shape failure.

## Comparison with the ensemble

The dashboard default is unchanged. Deltas are challenger minus ensemble.

| Model | Recent WAPE | Δ WAPE | MAE | Δ MAE | Sep-Nov 2017 WAPE | Sep 2018 total | Δ Sep total |
|---|---:|---:|---:|---:|---:|---:|---:|
| `ensemble` | 21.4% | — | R$ 6,745.97 | — | 24.1% | R$ 1,088,663 | — |
| `timesfm_u` | 35.4% | +14.0 pp | R$ 11,170.13 | +R$ 4,424.16 | 30.2% | R$ 1,077,069 | −R$ 11,594 (−1.1%) |
| `timesfm_cal` | 35.0% | +13.7 pp | R$ 11,053.90 | +R$ 4,307.93 | 30.4% | R$ 1,085,251 | −R$ 3,412 (−0.3%) |
| `timesfm_drivers` | 35.3% | +13.9 pp | R$ 11,142.94 | +R$ 4,396.97 | 32.5% | R$ 1,091,276 | +R$ 2,612 (+0.2%) |
| `timesfm_cal_drivers` | 36.3% | +15.0 pp | R$ 11,466.74 | +R$ 4,720.77 | 32.9% | R$ 1,065,262 | −R$ 23,401 (−2.2%) |

The ensemble beats every challenger on both the recent backtest and the annual
holdout. `timesfm_cal` is closest on both. The challengers land between
`seasonal_naive` (34.7%) and `holt_winters` (37.5%) on the recent ranking, so
they are mid-table, not competitive with the ensemble.

## Artifact and dashboard contract

`timesfm_results.json` is written offline by `timesfm_forecast.py` and read by
`data_forecast.forecast_all`. The Streamlit process never imports TimesFM and
never loads the 330M model.

Each variant entry stores `description`, `config`, three 41-day `predictions`
arrays, `wape`, `mae`, `bias`, `annual_wape`, `annual_september_wape`, and the
41-date `forecast` with `september_total`.

`forecast_all` validates the artifact before using it:

- schema version is 1;
- `database_mtime` matches the current database file;
- `history_start`, `history_end`, and `n_days` match the current extract;
- `horizon` matches the current backtest.

On any mismatch it ignores the artifact and appends a note telling the user to
rerun `python timesfm_forecast.py`. Forecast rows also get the artifact's
description, the recomputed WAPE/MAE (artifact scores are not trusted), and a
`challenger` flag. Score rows are sorted by WAPE, but `winner` and
`default_model` stay the pre-merge classical winner.

Forecast bands for every row, challengers included, are the pooled backtest
residuals added to the point forecast: 10th/90th percentiles for the 80% band
and 2.5th/97.5th percentiles for the 95% band, clipped at zero. The current
chart draws the 80% band; the 95% bounds are stored but not drawn.

## Reproduction

```bash
python -m pip install "timesfm[torch]"
python -m pytest tests/test_timesfm_features.py -q
python timesfm_forecast.py --database Queries.sqlite --out timesfm_results.json --device cpu
python data_forecast.py
streamlit run app.py
```

The first run also downloads about 1.3 GB of weights into the Hugging Face
cache. The full run (4 variants × 3 folds + annual holdout + final forecast)
completed in under two minutes on CPU.

## Limits

- The weights are non-commercial/non-production. If this dashboard ships
  commercially, do not ship the artifact; use BigQuery ML or TimesFM 2.5.
- The holiday table covers only 2017-2018. A future extract with another year
  stops with `ValueError` until `FIXED_HOLIDAYS` and `EASTER` are extended.
- `avg_item_price` is linearly interpolated and back/forward filled; a day with
  no item rows contributes `items = 0`. The current extract has no such day.
- The annual holdout is a single November (2017). The September 2018 total is a
  scenario, not a validated prediction.
- A challenger that wins on WAPE in a future run would still not become the
  default without an explicit decision; the ensemble default is deliberate.
