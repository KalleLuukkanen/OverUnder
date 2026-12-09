"""
Step 7: the model's own misses as a correction, player by player.
The model sees averages, so a player who keeps beating them (a young one getting better, a new role)
looks like a hot streak to it, and it stays too low on him game after game (and the other way around).
Before each game the player's earlier misses (actual - predicted) are averaged and part of that is added:

    correction = sum of misses / (games + k)      = average miss * games / (games + k)

k = how many games' worth of doubt: with few games the correction stays small, with many it nears the full
average miss. k (and the spread, which may change with it) is picked per stat on the valid seasons,
which the model never trained on (they only told it when to stop), and the result is scored on the test seasons.

Result (2026-12-09): not used. Every stat picked the biggest k tried (160) or no correction at all, i.e.
as little correction as possible. Brier 2025-26: 0.2054 -> 0.2053, 2026-27 so far: 0.2039 -> 0.2040.
For nearly every player the misses are noise, and a correction big enough for the rare real case
(Wembanyama 2026-27: predicted 26.8, actual 31.6 a game) hurts the rest. The misses by age or season
in the league showed no pattern either (young players are, if anything, predicted a bit high),
so an age feature wouldn't fix it. Kept as a record of what was tried.

    python -m ml.correct   # the backtest: picks the window and k, prints the scores
"""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.baseline import split
from ml.evaluate import ALPHAS, ALPHAS_FILE, brier, eligible_rows, games_in_window, make_bets, model_chance, picks_hit
from ml.features import build_features
from ml.train import FEATURES, LIVE_TARGETS, MODEL_DIR, MODEL_NAME

# which earlier games' misses count: this season's, or the latest N games whatever the season
WINDOWS = {"season": None, "last20": 20, "last40": 40}
# the k values tried; None = no correction (the model as it is), so the correction has to beat that
KS = [2, 5, 10, 20, 40, 80, 160, None]

# loaded from here: the valid seasons start in 2023-24, a season before that warms up the features
# and one more the last-40 window (fits in memory next to the running app, unlike ml.evaluate's 2016-17)
LOAD_FROM = "2021-22"
# the misses are counted from here on (the model's predictions are made for these rows)
MISSES_FROM = "2022-23"
# the test seasons, scored separately: last season and this one so far, both unseen by the model and the picking
TEST_SEASONS = ["2025-26", "2026-27"]


# for every row, the sum and count of the player's misses in his earlier games (never the row's own game)
# df is sorted by player, then date; miss = actual - predicted per row (NaN = not counted)
def miss_sums(df: pd.DataFrame, miss: np.ndarray, window: str) -> tuple[np.ndarray, np.ndarray]:
    m = pd.Series(miss, index=df.index)
    has = m.notna().astype("float64")
    m = m.fillna(0.0)
    size = WINDOWS[window]
    if size is None:
        # this season's games before the row: the running total minus the row itself
        keys = [df["player_id"], df["season"].astype(str)]
        total = m.groupby(keys).cumsum() - m
        count = has.groupby(keys).cumsum() - has
    else:
        # the latest `size` games before the row: shifted by one so the row's own game is left out
        player = df["player_id"]
        total = m.groupby(player).transform(lambda s: s.shift(1).rolling(size, min_periods=1).sum()).fillna(0.0)
        count = has.groupby(player).transform(lambda s: s.shift(1).rolling(size, min_periods=1).sum()).fillna(0.0)
    return total.to_numpy(), count.to_numpy()


# the correction to add to the predicted average; k None = no correction
def correction(total: np.ndarray, count: np.ndarray, k: float | None) -> np.ndarray:
    if k is None:
        return np.zeros(len(total))
    return total / (count + k)


# the spread that scores best for these averages on these bets, and its Brier
def best_alpha(mu: np.ndarray, bets: pd.DataFrame) -> tuple[float, float]:
    lines, hit = bets["line"].to_numpy(), bets["hit"].to_numpy()
    scores = {a: brier(model_chance(mu, lines, a), hit) for a in ALPHAS}
    alpha = min(scores, key=scores.get)
    return alpha, scores[alpha]


if __name__ == "__main__":
    df = build_features(LOAD_FROM).reset_index(drop=True)
    season = df["season"].astype(str)
    start_year = df["season"].astype(str).str[:4].astype(int)
    window_games = games_in_window(df, start_year)

    _, valid, _ = split(df)
    valid_rows = eligible_rows(df, season.isin(valid["season"].astype(str).unique()), window_games)
    test_rows = {s: eligible_rows(df, season == s, window_games) for s in TEST_SEASONS}
    counted = (season >= MISSES_FROM).to_numpy()
    print(f"rows {len(df)}, bet rows: valid {len(valid_rows)}, " +
          ", ".join(f"{s} {len(r)}" for s, r in test_rows.items()))
    live_alphas = json.loads(ALPHAS_FILE.read_text())

    # per stat: the predictions, and the misses' sums for every window (shared by the picking and the scoring)
    per_stat = {}
    for t in LIVE_TARGETS:
        model = lgb.Booster(model_file=str(MODEL_DIR / f"{t}.txt"))
        mu = np.full(len(df), np.nan)
        mu[counted] = model.predict(df.loc[counted, FEATURES])
        miss = df[t].to_numpy(dtype="float64") - mu   # NaN before MISSES_FROM: not counted
        sums = {w: miss_sums(df, miss, w) for w in WINDOWS}
        per_stat[t] = (mu, sums)
        print(f"  {t} predicted")

    # 1) on the valid seasons: for each window, the best k (and spread) per stat
    picked = {}   # window -> stat -> (k, alpha, valid brier)
    for w in WINDOWS:
        picked[w] = {}
        for t in LIVE_TARGETS:
            mu, sums = per_stat[t]
            vb = make_bets(df, valid_rows, t)
            r = vb["row"].to_numpy()
            options = {}
            for k in KS:
                adjusted = mu[r] + correction(sums[w][0][r], sums[w][1][r], k)
                options[k] = best_alpha(adjusted, vb)
            k = min(options, key=lambda key: options[key][1])
            picked[w][t] = (k, *options[k])
        print(f"  window {w}: k " + ", ".join(f"{t} {picked[w][t][0]}" for t in LIVE_TARGETS))

    # the window with the lowest valid Brier over all the stats' bets together
    def valid_total(w: str) -> float:
        n = {t: len(make_bets(df, valid_rows, t)) for t in LIVE_TARGETS}
        return sum(picked[w][t][2] * n[t] for t in LIVE_TARGETS) / sum(n.values())
    window = min(WINDOWS, key=valid_total)
    print("\nvalid Brier per window: " + ", ".join(f"{w} {valid_total(w):.5f}" for w in WINDOWS) + f" -> {window}")

    # 2) on the test seasons: the model as it is (live spreads) against the model + correction
    for s, rows in test_rows.items():
        table = []
        every = {"old": [], "new": [], "hit": [], "big": []}
        for t in LIVE_TARGETS:
            mu, sums = per_stat[t]
            k, alpha, _ = picked[window][t]
            tb = make_bets(df, rows, t)
            r, lines, hit = tb["row"].to_numpy(), tb["line"].to_numpy(), tb["hit"].to_numpy()
            fix = correction(sums[window][0][r], sums[window][1][r], k)
            old = model_chance(mu[r], lines, live_alphas[t])
            new = model_chance(mu[r] + fix, lines, alpha)
            # the bets with a big correction: over 10% of the predicted average (where it makes the difference)
            big = np.abs(fix) > 0.1 * np.maximum(mu[r], 0.5)
            table.append({"stat": t, "k": k, "bets": len(tb), "big_share": big.mean(),
                          "old": brier(old, hit), "new": brier(new, hit),
                          "old_big": brier(old[big], hit[big]) if big.any() else np.nan,
                          "new_big": brier(new[big], hit[big]) if big.any() else np.nan})
            for key, v in (("old", old), ("new", new), ("hit", hit), ("big", big)):
                every[key].append(v)
        table = pd.DataFrame(table)
        table["better"] = table["old"] - table["new"]          # positive = the correction's Brier is lower
        table["better_big"] = table["old_big"] - table["new_big"]
        old, new, hit, big = (np.concatenate(every[key]) for key in ("old", "new", "hit", "big"))
        print(f"\n{s}:")
        print(table.round(4).to_string(index=False))
        print(f"all bets ({len(hit)}): {MODEL_NAME} {brier(old, hit):.4f}  corrected {brier(new, hit):.4f}"
              f"  picks hit {picks_hit(old, hit):.4f} -> {picks_hit(new, hit):.4f}")
        print(f"big corrections ({big.sum()} bets, {big.mean():.0%}): {brier(old[big], hit[big]):.4f} -> {brier(new[big], hit[big]):.4f}")

    # the check by hand: Wembanyama's points this season, predicted, corrected and actual
    mu, sums = per_stat["pts"]
    k = picked[window]["pts"][0]
    wemby = ((df["player_id"] == 1641705) & (season == TEST_SEASONS[-1])).to_numpy()
    fix = correction(sums[window][0][wemby], sums[window][1][wemby], k)
    print(f"\nWembanyama {TEST_SEASONS[-1]} pts: predicted {np.mean(mu[wemby]):.1f}, "
          f"corrected {np.mean(mu[wemby] + fix):.1f}, actual {df.loc[wemby, 'pts'].mean():.1f}")
