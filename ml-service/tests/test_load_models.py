"""
load_models: the API has to start on a fresh clone, where models/ is empty (it isn't in git),
and load only the stats that have both a model and a spread.
"""

import json

import lightgbm as lgb
import numpy as np

from ml.predict import load_models


# a tiny real model file, so loading goes through LightGBM like the live one
def save_model(path):
    rng = np.random.default_rng(0)
    x = rng.normal(size=(50, 2))
    data = lgb.Dataset(x, x[:, 0] * 2, params={"verbose": -1})
    lgb.train({"objective": "regression", "verbose": -1, "num_leaves": 4}, data, num_boost_round=2).save_model(str(path))


def test_nothing_trained_gives_empty_dicts_not_an_error(tmp_path):
    models, alphas = load_models(tmp_path, tmp_path / "alphas.json", ["pts", "reb"])
    assert models == {} and alphas == {}


def test_only_stats_with_a_model_and_a_spread_are_loaded(tmp_path):
    save_model(tmp_path / "pts.txt")
    save_model(tmp_path / "reb.txt")   # a model but no spread: can't give a chance
    (tmp_path / "alphas.json").write_text(json.dumps({"pts": 0.15, "ast": 0.1}))  # ast: a spread but no model

    models, alphas = load_models(tmp_path, tmp_path / "alphas.json", ["pts", "reb", "ast"])

    assert list(models) == ["pts"]
    assert alphas == {"pts": 0.15}
    assert isinstance(models["pts"], lgb.Booster)
