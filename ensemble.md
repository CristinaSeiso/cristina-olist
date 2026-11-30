# The ensemble forecast method

The `ensemble` forecast is a **fixed equal-weight average** of three base models.
It is not a fitted meta-model: no weights are estimated and the member list is
chosen only by which three base models scored best on the shared backtest.

## How it is built

1. Build the daily GMV history (purchase date, item-price basis, all order
   statuses) and trim incomplete/provisional days at the end.
2. Split the history into 3 expanding-window folds with a 41-day test horizon.
3. Score every base model on the same folds with WAPE.
4. Take the three lowest-WAPE base models (the ensemble itself is not a
   candidate) and average their forecasts day-by-day with equal weights.
5. Re-fit each member on the full history, forecast 41 days, and average the
   daily points. No per-day or per-weekday weighting is applied.

Current members (from the live database and current code):

| Member | What it is | Recent WAPE | MAE |
|---|---|---|---|
| `seasonal_profile` | Last year's monthly shape applied to the recent level, split by weekday | 22.6% | R$ 7,128.92 |
| `ridge_annual` | Weekly ridge model plus annual harmonics (can lift into November) | 24.8% | R$ 7,818.72 |
| `year_over_year` | Same weekday last year, scaled by recent YoY growth | 25.8% | R$ 8,148.35 |
| **`ensemble`** | Mean of the above three | **21.4%** | **R$ 6,745.97** |

The ensemble beats every member on the recent backtest, which is why it is the
default forecast.

## What WAPE and MAE mean

Both are computed on the same out-of-sample backtest predictions, pooled across
all folds.

**WAPE — Weighted Absolute Percentage Error.** The sum of absolute errors
divided by the sum of actual values. It is an aggregate percentage error, so
large days carry more weight than small days. Lower is better; `0%` is perfect.

```text
WAPE = sum(|actual - predicted|) / sum(actual)
```

**MAE — Mean Absolute Error.** The average absolute error in reais per day.
It is in currency units, not a percentage, so it depends on the scale of daily
GMV. Lower is better.

```text
MAE = mean(|actual - predicted|)
```

A hard property of WAPE here: if the actual total is zero the function returns
`inf`, so a model cannot be ranked from a zero-actual fold.

## Related details

- `annual_ensemble` is a different method: it averages exactly
  `ridge_annual` + `seasonal_profile`, with equal weights, to avoid relying on
  one model's estimate of the November lift.
- The `Sep-Nov 2017 WAPE` column for `ensemble` is computed separately on that
  annual holdout by selecting that holdout's best three base models. It can
  therefore use a different trio from the recent backtest.
- Forecast bands are not the spread between members. They are the ensemble's
  pooled backtest residuals added to the point forecast:
  10th/90th percentiles for the 80% band and 2.5th/97.5th percentiles for the
  95% band, clipped at zero.
