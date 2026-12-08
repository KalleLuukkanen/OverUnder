"""
Two model versions against each other and blend-v1, on the same 2025-26 bets as ml.evaluate.
The new version's spreads (alphas) are fitted on the valid seasons like the old one's, and saved to its alphas.json.
Also scored on the bets where the new version's added features are non-zero (e.g. a teammate out / back),
where it should make the difference.

    python -m ml.compare lgbm-v2 lgbm-v3   # old, new; both trained (python -m ml.train --version ...)
"""

import json
import sys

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


if __name__ == "__main__":
    old_name, new_name = sys.argv[1:3] if len(sys.argv) >= 3 else ("lgbm-v2", "lgbm-v3")
    (old_features, old_dir), (new_features, new_dir) = VERSIONS[old_name], VERSIONS[new_name]
    added = [f for f in new_features if f not in old_features]  # what the new version adds
    print(f"{old_name} vs {new_name}, added: {', '.join(added)}")

    df = build_features(LOAD_FROM).reset_index(drop=True)
    start_year = df["season"].astype(str).str[:4].astype(int)
    window_games = games_in_window(df, start_year)
    start_year = start_year.to_numpy()

    season = df["season"].astype(str)
    _, valid, _ = split(df)
    valid_rows = eligible_rows(df, season.isin(valid["season"].astype(str).unique()), window_games)
    test_rows = eligible_rows(df, season == COMPARE_SEASON, window_games)

    old_alphas = json.loads((old_dir / "alphas.json").read_text())
    new_alphas = {}
    rows = []
    every = {"old": [], "new": [], "blend": [], "hit": [], "sub": []}
    for t in LIVE_TARGETS:
        old = lgb.Booster(model_file=str(old_dir / f"{t}.txt"))
        new = lgb.Booster(model_file=str(new_dir / f"{t}.txt"))

        vb = make_bets(df, valid_rows, t)
        new_alphas[t] = fit_alpha(new.predict(df.loc[vb["row"], new_features]), vb)

        tb = make_bets(df, test_rows, t)
        x = df.loc[tb["row"]]
        lines, hit = tb["line"].to_numpy(), tb["hit"].to_numpy()
        co = model_chance(old.predict(x[old_features]), lines, old_alphas[t])
        cn = model_chance(new.predict(x[new_features]), lines, new_alphas[t])
        cb = blend_v1(df, tb, t, start_year)
        sub = (x[added] > 0).any(axis=1).to_numpy()  # the bets the new features know something about

        rows.append({
            "stat": t, "bets": len(tb), "sub_share": sub.mean(),
            "old": brier(co, hit), "new": brier(cn, hit), "blend": brier(cb, hit),
            "old_sub": brier(co[sub], hit[sub]), "new_sub": brier(cn[sub], hit[sub]),
        })
        for k, v in (("old", co), ("new", cn), ("blend", cb), ("hit", hit), ("sub", sub)):
            every[k].append(v)
        print(f"  {t} done")

    (new_dir / "alphas.json").write_text(json.dumps(new_alphas, indent=2))

    table = pd.DataFrame(rows)
    table["better"] = table["old"] - table["new"]              # positive = the new version's Brier is lower
    table["better_sub"] = table["old_sub"] - table["new_sub"]
    print()
    print(table.round(4).to_string(index=False))

    co, cn, cb, hit, sub = (np.concatenate(every[k]) for k in ("old", "new", "blend", "hit", "sub"))
    print(f"\nall bets ({len(hit)}): {old_name} {brier(co, hit):.4f}  {new_name} {brier(cn, hit):.4f}  blend-v1 {brier(cb, hit):.4f}")
    print(f"picks hit: {old_name} {picks_hit(co, hit):.4f}  {new_name} {picks_hit(cn, hit):.4f}  blend-v1 {picks_hit(cb, hit):.4f}")
    print(f"added features non-zero ({sub.sum()} bets, {sub.mean():.0%}): {old_name} {brier(co[sub], hit[sub]):.4f}  {new_name} {brier(cn[sub], hit[sub]):.4f}")
    print(f"the rest: {old_name} {brier(co[~sub], hit[~sub]):.4f}  {new_name} {brier(cn[~sub], hit[~sub]):.4f}")
