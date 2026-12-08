"""
Step 5: turns the models' predicted numbers into over chances and scores them against blend-v1 with the Brier score.
The bets are made like server/scripts/backtestEstimate.ts makes them, and blend-v1 is recomputed here
on the exact same bets, so both are graded on identical games and lines.

    python -m ml.evaluate   # needs the models from python -m ml.train
"""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd
import psycopg
from psycopg.types.json import Jsonb
from scipy.stats import nbinom

from ml.baseline import split
from ml.features import build_features
from ml.train import FEATURES, MODEL_DIR, MODEL_NAME, TARGETS, TRAIN_FROM

# same rules as the blend-v1 backtest: rotation players (20+ min a game in the last 10)
# with 10+ games before the game this season and last
MIN_MINUTES = 20
MIN_GAMES = 10

# the season the two are compared on: the newest finished one, the first test season
COMPARE_SEASON = "2025-26"

# the oldest season loaded: the bets start in 2023-24, and the furthest any of them looks back is
# blend-v1's last 10 games vs the opponent (~4-5 seasons); all 30 seasons don't fit in WSL's memory
LOAD_FROM = "2016-17"

# overdispersion values tried per stat (0 would be a Poisson distribution, bigger = wider spread)
# up to 1.5 so a lumpy stat's best spread isn't cut off by the grid (ftm, which comes in bunches, settles at 0.5)
ALPHAS = [0.001, 0.005, 0.01, 0.02, 0.03, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5]


# how many games the player has before each row in this season and last (the backtest's window)
def games_in_window(df: pd.DataFrame, start_year: pd.Series) -> np.ndarray:
    keys = [df["player_id"], start_year]
    this_season = df.groupby(keys).cumcount().to_numpy()
    # games per player per season, looked up for the season before each row (0 if they didn't play)
    per_season = df.groupby(keys).size()
    last_season = per_season.reindex(pd.MultiIndex.from_arrays([df["player_id"], start_year - 1])).fillna(0)
    return this_season + last_season.to_numpy(dtype=int)


# the tested lines for each last 20 average: rounded down to x.5, and one step below and above it
# step = 20% of the average, at least 1 (pts 22 -> 21.5 / 17.5 / 25.5); shape (averages, 3)
# the backtest and the live prediction log (ml.log) both use it
def bet_lines(avg: np.ndarray) -> np.ndarray:
    step = np.maximum(1, np.floor(avg * 0.2 + 0.5))  # floor(x + 0.5) = JS Math.round, numpy's round goes to even
    base = np.floor(avg) + 0.5
    return np.stack([base - step, base, base + step], axis=1)


# the tested bets of one stat: bet_lines for each row, lines under 0.5 left out
# returns one row per bet: the df row it's for, the line and whether it went over
def make_bets(df: pd.DataFrame, rows: np.ndarray, t: str) -> pd.DataFrame:
    lines = bet_lines(df[f"{t}_last20"].to_numpy()[rows])

    bets = pd.DataFrame({"row": np.repeat(rows, 3), "line": lines.ravel()})
    bets = bets[bets["line"] >= 0.5].reset_index(drop=True)
    bets["hit"] = df[t].to_numpy()[bets["row"]] > bets["line"]
    return bets


# blend-v1 (server/estimate.ts) for every bet: 40% last 10 games, 40% this season, 20% last 10 vs this opponent,
# each hit rate pulled toward 50% with 1 extra hit + 1 extra miss, missing samples left out
# done player by player with matrices: rows = the player's bets, columns = all their games
def blend_v1(df: pd.DataFrame, bets: pd.DataFrame, t: str, start_year: np.ndarray) -> np.ndarray:
    values = df[t].to_numpy()
    opponent = df["opponent_id"].to_numpy()
    player = df["player_id"].to_numpy()
    rows = bets["row"].to_numpy()
    lines = bets["line"].to_numpy()

    # where each player's games start and end (df is sorted by player, then date)
    starts = np.flatnonzero(np.r_[True, player[1:] != player[:-1]])
    ends = np.r_[starts[1:], len(df)]
    # the bets are sorted by row too, so each player's bets are one slice of them
    bet_from = np.searchsorted(rows, starts)
    bet_to = np.searchsorted(rows, ends)

    chance = np.empty(len(bets))
    for a, b, bf, bt in zip(starts, ends, bet_from, bet_to):
        if bf == bt:
            continue  # no bets for this player
        v, s, o = values[a:b], start_year[a:b], opponent[a:b]
        r = rows[bf:bt] - a  # bet rows as positions in this player's games
        games = np.arange(b - a)

        # True where game j comes before the bet's game (only earlier games count)
        before = games[None, :] < r[:, None]
        hit = v[None, :] > lines[bf:bt, None]  # did game j go over this bet's line
        last10 = before & (games[None, :] >= r[:, None] - 10)
        season = before & (s[None, :] == s[r][:, None])
        vs = before & (o[None, :] == o[r][:, None])
        # only the 10 latest meetings: count them from the newest backwards and keep the first 10
        vs &= np.cumsum(vs[:, ::-1], axis=1)[:, ::-1] <= 10

        weighted = np.zeros(len(r))
        total_weight = np.zeros(len(r))
        for mask, weight in ((last10, 0.4), (season, 0.4), (vs, 0.2)):
            n = mask.sum(axis=1)
            hits = (mask & hit).sum(axis=1)
            has = n > 0  # a sample with no games is left out and the other weights scale up
            weighted += np.where(has, (hits + 1) / (n + 2) * weight, 0)
            total_weight += np.where(has, weight, 0)
        chance[bf:bt] = weighted / total_weight
    return chance


# the fitted alphas are saved next to the models, the API reads them from here
ALPHAS_FILE = MODEL_DIR / "alphas.json"


# the predicted average (mu) and spread (alpha) as a negative binomial distribution's n and p
# a Poisson-like count distribution with an extra spread fitted per stat, works for skewed stats with many zeros
def nbinom_params(mu, alpha: float):
    mu = np.maximum(mu, 0.05)  # the distribution needs a positive average
    n = 1 / alpha
    return n, n / (n + mu)


# the model's chance of going over: the predicted average as the middle of the distribution
def model_chance(mu: np.ndarray, lines: np.ndarray, alpha: float) -> np.ndarray:
    n, p = nbinom_params(mu, alpha)
    # sf(k) = P(X > k), and "over 21.5" means X > 21
    return nbinom.sf(np.floor(lines), n, p)


# Brier = average (chance - result)^2, lower is better, always saying 50% gives 0.25
def brier(chance: np.ndarray, hit: np.ndarray) -> float:
    return float(np.mean((chance - hit) ** 2))


# how often the side we'd bet (the one at 50%+) went in, like picks_hit on the accuracy page
def picks_hit(chance: np.ndarray, hit: np.ndarray) -> float:
    return float(np.mean((chance >= 0.5) == hit))


# calibration: bets grouped by the chance of the side we'd bet, said vs actually happened per bucket
def calibration(chance: np.ndarray, hit: np.ndarray) -> pd.DataFrame:
    pick = np.where(chance >= 0.5, chance, 1 - chance)
    pick_hit = np.where(chance >= 0.5, hit, ~hit)
    bucket = np.minimum(np.floor((pick - 0.5) / 0.05), 9) * 5 + 50  # 50, 55, ... 95 (%)
    table = pd.DataFrame({"bucket": bucket, "said": pick, "hit": pick_hit}).groupby("bucket")
    return table.agg(bets=("hit", "size"), said=("said", "mean"), hit=("hit", "mean")).round(3)


# Brier, picks hit and 5% buckets, the same numbers and shape as Scorer.score() in server/calibration.ts
# so the accuracy page shows the model's report with the components it already has
def score(chance: np.ndarray, hit: np.ndarray) -> dict:
    pick = np.where(chance >= 0.5, chance, 1 - chance)      # chance of the side we'd bet
    pick_hit = np.where(chance >= 0.5, hit, ~hit)
    bucket = np.minimum(np.floor((pick - 0.5) / 0.05), 9).astype(int)  # 0 = 50-55%, ... 9 = 95-100%
    buckets = []
    for i in range(10):
        inside = bucket == i
        if inside.any():
            buckets.append({
                "from": round(0.5 + i * 0.05, 4),
                "to": round(0.55 + i * 0.05, 4),
                "count": int(inside.sum()),
                "predicted": round(float(pick[inside].mean()), 4),
                "actual": round(float(pick_hit[inside].mean()), 4),
            })
    return {
        "samples": int(len(chance)),
        "brier": round(brier(chance, hit), 4),
        "picks_hit": round(picks_hit(chance, hit), 4),
        "buckets": buckets,
    }


# saves the comparison to estimate_backtest like the blend-v1 backtest, under the model's name
# the accuracy page shows the newest one (connection details from the PG* env vars, like data.py)
def save_report(report: dict) -> None:
    with psycopg.connect() as conn:
        conn.execute(
            "INSERT INTO estimate_backtest (model, report) VALUES (%s, %s)",
            (MODEL_NAME, Jsonb(report)),
        )


# the rows that get bets: rotation players with enough games before, in the given seasons
def eligible_rows(df: pd.DataFrame, seasons: pd.Series, window_games: np.ndarray) -> np.ndarray:
    ok = seasons & (window_games >= MIN_GAMES) & (df["min_last10"] >= MIN_MINUTES)
    return np.flatnonzero(ok.to_numpy())


if __name__ == "__main__":
    # positional index 0..n-1, so rows can be used as array positions everywhere
    df = build_features(LOAD_FROM).reset_index(drop=True)
    start_year = df["season"].astype(str).str[:4].astype(int)
    window_games = games_in_window(df, start_year)
    start_year = start_year.to_numpy()

    season = df["season"].astype(str)
    _, valid, _ = split(df)
    valid_rows = eligible_rows(df, season.isin(valid["season"].astype(str).unique()), window_games)
    test_rows = eligible_rows(df, season == COMPARE_SEASON, window_games)
    print(f"bet rows: valid {len(valid_rows)}  {COMPARE_SEASON} {len(test_rows)}")

    results = []
    groups = []  # per stat for the report: both scored on the same bets
    all_model, all_blend, all_hit = [], [], []
    for t in TARGETS:
        model = lgb.Booster(model_file=str(MODEL_DIR / f"{t}.txt"))

        # 1) fit the spread on the valid seasons: the alpha whose chances score best there
        vb = make_bets(df, valid_rows, t)
        v_mu = model.predict(df.loc[vb["row"], FEATURES])
        alpha = min(ALPHAS, key=lambda a: brier(model_chance(v_mu, vb["line"].to_numpy(), a), vb["hit"].to_numpy()))

        # 2) score both on the compare season, which neither has seen
        tb = make_bets(df, test_rows, t)
        mu = model.predict(df.loc[tb["row"], FEATURES])
        ours = model_chance(mu, tb["line"].to_numpy(), alpha)
        blend = blend_v1(df, tb, t, start_year)
        hit = tb["hit"].to_numpy()

        results.append({
            "stat": t,
            "bets": len(tb),
            "alpha": alpha,
            "model": brier(ours, hit),
            "blend_v1": brier(blend, hit),
            "model_picks": picks_hit(ours, hit),
            "blend_picks": picks_hit(blend, hit),
        })
        groups.append({"key": t, "alpha": alpha, "model": score(ours, hit), "blend": score(blend, hit)})
        all_model.append(ours)
        all_blend.append(blend)
        all_hit.append(hit)
        print(f"  {t} done")

    ALPHAS_FILE.write_text(json.dumps({r["stat"]: r["alpha"] for r in results}, indent=2))
    print(f"alphas saved to {ALPHAS_FILE}")

    table = pd.DataFrame(results)
    table["better"] = table["blend_v1"] - table["model"]  # positive = the model's Brier is lower
    print()
    print(table.round(4).to_string(index=False))

    ours, blend, hit = np.concatenate(all_model), np.concatenate(all_blend), np.concatenate(all_hit)
    print(f"\nall bets: model Brier {brier(ours, hit):.4f}  blend-v1 {brier(blend, hit):.4f}  coin flip 0.25")
    print(f"picks hit: model {picks_hit(ours, hit):.3f}  blend-v1 {picks_hit(blend, hit):.3f}")
    print("\nmodel calibration (chance of the side we'd bet):")
    print(calibration(ours, hit))
    print("\nblend-v1 calibration:")
    print(calibration(blend, hit))

    save_report({
        "model": {"name": MODEL_NAME, "train_from": TRAIN_FROM, "alphas": {g["key"]: g["alpha"] for g in groups}},
        "compare_to": "blend-v1",
        "seasons": [COMPARE_SEASON],
        "line_rule": "Average of the last 20 games rounded to x.5, and one step below and above it. "
                     f"Rotation players ({MIN_MINUTES}+ min a game in the last 10) with {MIN_GAMES}+ games before. "
                     "Over side, under is the same bet turned around.",
        "total": {"key": "player", "model": score(ours, hit), "blend": score(blend, hit)},
        "groups": groups,
    })
    print(f"report saved to estimate_backtest as {MODEL_NAME}")
