"""
Step 4: one LightGBM model per stat (combos included), scored against the season average.
Saves the models to ml-service/models/{stat}.txt for the API later.

    python -m ml.train            # every stat
    python -m ml.train fgm ftm    # only these, the other models stay as they are
    python -m ml.train --version lgbm-v1   # another version than the live one (MODEL_NAME)
"""

import sys
from pathlib import Path

import lightgbm as lgb
import pandas as pd

from ml.baseline import mae, split
from ml.features import ABSENCE_FEATURES, COMBOS, RETURN_FEATURES, FEATURE_STATS, WINDOWS, build_features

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

MODELS_ROOT = Path(__file__).resolve().parent.parent / "models"

# lgbm-v1's features. Every model gets every feature: a tree picks what helps by itself,
# e.g. fga_last10 can help pts and opp_reb_allowed can help pra
FEATURES_V1 = [
    *[f"{s}_last{w}" for s in FEATURE_STATS for w in WINDOWS],
    *[f"{s}_season" for s in FEATURE_STATS],
    *[f"opp_{s}_allowed" for s in FEATURE_STATS],
    *[f"min_last{w}" for w in WINDOWS],
    "rest_days",
    "is_home",
]

# lgbm-v2: the same + who's out on the player's team. Beat v1 on 2025-26 (Brier 0.2071 -> 0.2055, ml.compare)
FEATURES_V2 = [*FEATURES_V1, *ABSENCE_FEATURES]

# lgbm-v3: the same + teammates back from a long absence (their recent numbers were made without him)
# a small gain over v2 on 2025-26 (Brier 0.2055 -> 0.2054, on bets with a teammate back 0.2023 -> 0.2018, ml.compare)
# and it lets the who's-out toggle mark a long-injured teammate back
FEATURES_V3 = [*FEATURES_V2, *RETURN_FEATURES]

# every version's features and folder (each folder has its models and alphas.json)
VERSIONS = {
    "lgbm-v1": (FEATURES_V1, MODELS_ROOT),
    "lgbm-v2": (FEATURES_V2, MODELS_ROOT / "v2"),
    "lgbm-v3": (FEATURES_V3, MODELS_ROOT / "v3"),
}

# the live model: the API, the prediction log, the evaluation report and training without --version use it
# saved with every answer and report, like blend-v1 for the old estimator, so they can be told apart
MODEL_NAME = "lgbm-v3"
FEATURES, MODEL_DIR = VERSIONS[MODEL_NAME]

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
    # --version <name> = another version than the live one; stats named on the command line, or all
    args = sys.argv[1:]
    version = MODEL_NAME
    if "--version" in args:
        i = args.index("--version")
        version = args[i + 1]
        args = args[:i] + args[i + 2:]
    if version not in VERSIONS:
        sys.exit(f"no such version: {version}, expected one of {', '.join(VERSIONS)}")
    features, out_dir = VERSIONS[version]
    targets = args or TARGETS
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
