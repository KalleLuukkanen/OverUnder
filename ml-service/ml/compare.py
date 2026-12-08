"""
lgbm-v2 (+ teammate absences) against lgbm-v1 and blend-v1, on the same 2025-26 bets as ml.evaluate.
v2's spreads (alphas) are fitted on the valid seasons like v1's, and saved to models/v2/alphas.json.
Also scored on the bets where a teammate was out, where v2 should make the difference.

    python -m ml.compare   # needs both versions trained (python -m ml.train --version lgbm-v1 / lgbm-v2)
"""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.baseline import split
from ml.evaluate import (ALPHAS, COMPARE_SEASON, LOAD_FROM, blend_v1, brier, eligible_rows,
                         games_in_window, make_bets, model_chance, picks_hit)
from ml.features import build_features
from ml.train import LIVE_TARGETS, VERSIONS


# the spread that scores best on the valid bets (like ml.evaluate)
def fit_alpha(mu: np.ndarray, bets: pd.DataFrame) -> float:
    return min(ALPHAS, key=lambda a: brier(model_chance(mu, bets["line"].to_numpy(), a), bets["hit"].to_numpy()))


# the two versions compared: features and folder of each
FEATURES_V1, V1_DIR = VERSIONS["lgbm-v1"]
FEATURES_V2, V2_DIR = VERSIONS["lgbm-v2"]


if __name__ == "__main__":
    df = build_features(LOAD_FROM).reset_index(drop=True)
    start_year = df["season"].astype(str).str[:4].astype(int)
    window_games = games_in_window(df, start_year)
    start_year = start_year.to_numpy()

    season = df["season"].astype(str)
    _, valid, _ = split(df)
    valid_rows = eligible_rows(df, season.isin(valid["season"].astype(str).unique()), window_games)
    test_rows = eligible_rows(df, season == COMPARE_SEASON, window_games)

    v1_alphas = json.loads((V1_DIR / "alphas.json").read_text())
    v2_alphas = {}
    rows = []
    every = {"v1": [], "v2": [], "blend": [], "hit": [], "out": []}
    for t in LIVE_TARGETS:
        v1 = lgb.Booster(model_file=str(V1_DIR / f"{t}.txt"))
        v2 = lgb.Booster(model_file=str(V2_DIR / f"{t}.txt"))

        vb = make_bets(df, valid_rows, t)
        v2_alphas[t] = fit_alpha(v2.predict(df.loc[vb["row"], FEATURES_V2]), vb)

        tb = make_bets(df, test_rows, t)
        x = df.loc[tb["row"]]
        lines, hit = tb["line"].to_numpy(), tb["hit"].to_numpy()
        c1 = model_chance(v1.predict(x[FEATURES_V1]), lines, v1_alphas[t])
        c2 = model_chance(v2.predict(x[FEATURES_V2]), lines, v2_alphas[t])
        cb = blend_v1(df, tb, t, start_year)
        out = x["missing_count"].to_numpy() > 0  # a rotation teammate was out

        rows.append({
            "stat": t, "bets": len(tb), "out_share": out.mean(),
            "v1": brier(c1, hit), "v2": brier(c2, hit), "blend": brier(cb, hit),
            "v1_out": brier(c1[out], hit[out]), "v2_out": brier(c2[out], hit[out]),
        })
        for k, v in (("v1", c1), ("v2", c2), ("blend", cb), ("hit", hit), ("out", out)):
            every[k].append(v)
        print(f"  {t} done")

    (V2_DIR / "alphas.json").write_text(json.dumps(v2_alphas, indent=2))

    table = pd.DataFrame(rows)
    table["v2_better"] = table["v1"] - table["v2"]            # positive = v2's Brier is lower
    table["v2_better_out"] = table["v1_out"] - table["v2_out"]
    print()
    print(table.round(4).to_string(index=False))

    c1, c2, cb, hit, out = (np.concatenate(every[k]) for k in ("v1", "v2", "blend", "hit", "out"))
    print(f"\nall bets ({len(hit)}): v1 {brier(c1, hit):.4f}  v2 {brier(c2, hit):.4f}  blend-v1 {brier(cb, hit):.4f}")
    print(f"picks hit: v1 {picks_hit(c1, hit):.4f}  v2 {picks_hit(c2, hit):.4f}  blend-v1 {picks_hit(cb, hit):.4f}")
    print(f"teammate out ({out.sum()} bets, {out.mean():.0%}): v1 {brier(c1[out], hit[out]):.4f}  v2 {brier(c2[out], hit[out]):.4f}")
    print(f"nobody out: v1 {brier(c1[~out], hit[~out]):.4f}  v2 {brier(c2[~out], hit[~out]):.4f}")
