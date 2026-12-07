"""
Step 3: time split + simple baselines.
A real model is only worth it if it beats "he'll do his recent average", so this measures how wrong that is.

    python -m ml.baseline
"""

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from ml.features import WINDOWS, build_features
from sklearn.linear_model import Ridge

# stats the baselines are scored for
TARGETS = ["pts", "reb", "ast", "fg3m"]

# split by season, never randomly: a random split lets the model learn from games after the ones it's tested on
VALID_FROM = "2023-24"  # train = seasons before this
TEST_FROM = "2025-26"   # valid = VALID_FROM up to this, test = this and later (looked at only at the very end)


# splits the rows into train / valid / test by season
def split(df: pd.DataFrame):
    # category -> plain strings so they can be compared, "2022-23" < "2023-24" works because the format is fixed
    season = df["season"].astype(str)

    # boolean masks: True/False per row, df[mask] keeps the True rows
    is_train = season < VALID_FROM
    is_valid = (season >= VALID_FROM) & (season < TEST_FROM)
    is_test = season >= TEST_FROM

    return df[is_train], df[is_valid], df[is_test]


# mean absolute error: how much the prediction misses on average, in the stat's own units
def mae(actual, predicted) -> float:
    return float(np.mean(np.abs(actual - predicted)))


# MAE of each "predict the player's earlier average" baseline, per target stat
def baseline_table(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for t in TARGETS:
        cols = [f"{t}_last5", f"{t}_last10", f"{t}_last20", f"{t}_season"]
        # only rows where every baseline exists, so all of them are graded on the same games
        # (last20 is NaN more often than last5, without this they'd be scored on different rows)
        sub = df[df[cols].notna().all(axis=1)]
        for col in cols:
            # actual stat vs the baseline's guess, both as columns
            rows.append({"target": t, "baseline": col, "mae": mae(sub[t], sub[col]), "rows": len(sub)})
    return pd.DataFrame(rows)


# the inputs Ridge gets for one target stat: its own averages, what the opponent allows of it,
# plus minutes and rest which matter for every stat
def feature_cols(t: str) -> list[str]:
    return [
        *[f"{t}_last{w}" for w in WINDOWS],
        f"{t}_season",
        f"opp_{t}_allowed",
        *[f"min_last{w}" for w in WINDOWS],
        "rest_days",
    ]


# fits one Ridge model per target on train, scores it on valid next to the season average
# train_from: only train on seasons from this one on (None = all), to test if old eras hurt
def ridge_table(train: pd.DataFrame, valid: pd.DataFrame, train_from: str | None = None) -> pd.DataFrame:
    if train_from:
        train = train[train["season"].astype(str) >= train_from]

    rows = []
    for t in TARGETS:
        cols = feature_cols(t)
        # Ridge can't take NaN, so only rows with every feature (LightGBM in step 4 won't need this)
        tr = train[train[cols].notna().all(axis=1)]
        va = valid[valid[cols].notna().all(axis=1)]

        # alpha = how strongly the weights are pulled toward 0, keeps them from overreacting to noise
        model = Ridge(alpha=1.0)
        model.fit(tr[cols], tr[t])      # learn the weights from the train seasons
        pred = model.predict(va[cols])  # guess the valid games it has never seen

        rows.append({
            "target": t,
            "ridge": mae(va[t], pred),
            # season average on these exact rows, the rows differ a bit from baseline_table's
            "season_avg": mae(va[t], va[f"{t}_season"]),
            "train_rows": len(tr),
        })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    df = build_features()
    train, valid, test = split(df)
    print(f"train {len(train)}  valid {len(valid)}  test {len(test)}")

    # scored on valid only, test stays untouched until the final comparison
    print(baseline_table(valid).round(3))

    # same model trained on all seasons vs only recent ones: does old-era data help or hurt?
    for train_from in [None, "2013-14", "2018-19", "2020-21"]:
        print(f"\nridge, train from {train_from or 'all seasons'}")
        print(ridge_table(train, valid, train_from).round(3))

