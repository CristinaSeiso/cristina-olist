import numpy as np
import pandas as pd

import data_forecast
from timesfm_forecast import load_model, CHECKPOINT

series = data_forecast.build_sales_series("Queries.sqlite")
history = pd.Series(
    series["values"],
    index=pd.date_range(series["kept_start"], periods=len(series["values"]), freq="D"),
)
folds = data_forecast.backtest_folds(history, 41)["folds"]
model = load_model("cpu")

def run(context, horizon, **kw):
    out = model.predict(
        np.asarray(context, dtype=np.float32),
        horizon=horizon,
        return_quantiles=True,
        make_positive=True,
        **kw,
    )
    q = np.asarray(out.quantiles, dtype=float)
    return q

for fold_id in (1, 2):
    train = folds[fold_id]["train"]
    actual = folds[fold_id]["actual"]
    print(f"\nfold {fold_id}: train ends {train.index[-1].date()}, actual mean {actual.mean():,.0f}")
    for label, ctx in (
        ("full", train),
        ("last365", train.iloc[-365:]),
        ("last180", train.iloc[-180:]),
    ):
        for znorm in (False, True):
            q = run(ctx, 41, use_znorm=znorm)
            med = q[:, 4]
            print(
                f"  {label:8s} znorm={znorm!s:5s} median mean {med.mean():9,.0f} "
                f"q10 {q[:,0].mean():9,.0f} q90 {q[:,8].mean():9,.0f} "
                f"ratio_to_actual {med.mean()/actual.mean():.3f}"
            )
