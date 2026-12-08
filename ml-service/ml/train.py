"""
Step 4: one LightGBM model per stat (combos included), scored against the season average.
Saves the models to ml-service/models/{stat}.txt for the API later.

    python -m ml.train            # every stat
    python -m ml.train fgm ftm    # only these, the other models stay as they are
    python -m ml.train --v2       # lgbm-v2 (+ teammate absences) into models/v2, v1 stays live
"""

import sys
from pathlib import Path

import lightgbm as lgb
import pandas as pd

from ml.baseline import mae, split
from ml.features import ABSENCE_FEATURES, COMBOS, FEATURE_STATS, WINDOWS, build_features

# the stats a model is trained for: every stat the prop checker offers, combos included
TARGETS = ["pts", "reb", "ast", "fg3m", "fgm", "ftm", "stl", "blk", "tov", *COMBOS]

# trained and in the accuracy report, but not answered live (the API) or logged: ftm tied with the hit rates
# on 2025-26 (Brier 0.2222 vs 0.2230) and was 2-3.5 points too confident in every bucket, which would show
# value in the odds that isn't there. Hit rates answer for these until a calibration step fixes them
NOT_LIVE = {"ftm"}
LIVE_TARGETS = [t for t in TARGETS if t not in NOT_LIVE]

# step 3 showed recent seasons train better than all of them (the game has changed too much)
TRAIN_FROM = "2018-19"

# loaded from one season before TRAIN_FROM: the first 2018-19 games' last 20 / rest days need it,
# and all 30 seasons don't fit in WSL's memory. Nearly the same features: only a player with under 20 games
# in 2017-18 loses a few older games from his first 2018-19 averages
LOAD_FROM = "2017-18"

MODEL_DIR = Path(__file__).resolve().parent.parent / "models"

# saved with every answer and report, like blend-v1 for the old estimator, so they can be told apart when it changes
MODEL_NAME = "lgbm-v1"

# every model gets every feature: a tree picks what helps by itself,
# e.g. fga_last10 can help pts and opp_reb_allowed can help pra
FEATURES = [
    *[f"{s}_last{w}" for s in FEATURE_STATS for w in WINDOWS],
    *[f"{s}_season" for s in FEATURE_STATS],
    *[f"opp_{s}_allowed" for s in FEATURE_STATS],
    *[f"min_last{w}" for w in WINDOWS],
    "rest_days",
    "is_home",
]

# lgbm-v2: the same + who's out on the player's team (ml.compare scores it against v1 before it goes live)
FEATURES_V2 = [*FEATURES, *ABSENCE_FEATURES]
V2_DIR = MODEL_DIR / "v2"

# LightGBM settings, sensible defaults for ~100k rows
PARAMS = {
    "objective": "regression",  # aim at the average outcome (squared error), same as Ridge
    "learning_rate": 0.05,      # how much each new tree corrects the earlier ones, small = careful
    "num_leaves": 31,           # how detailed one tree can get
    "min_data_in_leaf": 200,    # a rule must cover at least 200 games, stops it memorizing flukes
    "feature_fraction": 0.8,    # each tree sees a random 80% of the features...
    "bagging_fraction": 0.8,    # ...and a random 80% of the rows, so the trees don't all learn the same thing
    "bagging_freq": 1,
    "num_threads": 4,
    "verbose": -1,
}


# trains one model: adds trees until the valid score stops improving (early stopping)
def train_one(train: pd.DataFrame, valid: pd.DataFrame, target: str, features: list[str] = FEATURES) -> lgb.Booster:
    dtrain = lgb.Dataset(train[features], train[target])
    dvalid = lgb.Dataset(valid[features], valid[target], reference=dtrain)
    return lgb.train(
        PARAMS,
        dtrain,
        num_boost_round=2000,  # upper limit, early stopping ends it much sooner
        valid_sets=[dvalid],
        # stop when 50 trees in a row didn't improve valid, keep the best round
        callbacks=[lgb.early_stopping(50, verbose=False)],
    )


if __name__ == "__main__":
    # --v2 = the version with teammate absences, into its own folder; stats named on the command line, or all
    v2 = "--v2" in sys.argv
    features, out_dir = (FEATURES_V2, V2_DIR) if v2 else (FEATURES, MODEL_DIR)
    targets = [a for a in sys.argv[1:] if a != "--v2"] or TARGETS
    unknown = set(targets) - set(TARGETS)
    if unknown:
        sys.exit(f"no such target: {', '.join(sorted(unknown))}, expected some of {', '.join(TARGETS)}")

    df = build_features(LOAD_FROM)
    train, valid, _ = split(df)  # test stays untouched
    train = train[train["season"].astype(str) >= TRAIN_FROM]
    del df  # the full frame isn't needed anymore, frees memory for training
    print(f"train {len(train)}  valid {len(valid)}  features {len(features)}")

    out_dir.mkdir(exist_ok=True)
    rows = []
    for t in targets:
        model = train_one(train, valid, t, features)
        model.save_model(out_dir / f"{t}.txt", num_iteration=model.best_iteration)

        # scored on rows with a season average, so both are graded on the same games
        va = valid[valid[f"{t}_season"].notna()]
        pred = model.predict(va[features], num_iteration=model.best_iteration)
        rows.append({
            "target": t,
            "lgbm": mae(va[t], pred),
            "season_avg": mae(va[t], va[f"{t}_season"]),
            "trees": model.best_iteration,
        })

        # which features the pts model leaned on most (gain = how much they improved the fit)
        if t == "pts":
            gain = pd.Series(model.feature_importance("gain"), index=features)
            print("\npts top features:")
            print((gain / gain.sum()).sort_values(ascending=False).head(10).round(3))

    result = pd.DataFrame(rows)
    result["gain"] = result["season_avg"] - result["lgbm"]  # positive = model beats the average
    print()
    print(result.round(3))
