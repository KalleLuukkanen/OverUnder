"""
The basic features: every one of them uses only games before the row's game (no leakage),
and the season averages start over each season.
"""

import numpy as np
import pandas as pd
import pytest

from ml.features import add_combos, add_opponent_features, add_rest_days, add_rolling_features, add_season_features
from tests.factory import OPPONENT, frame, player, rows_of, schedule


# one player scoring 0, 1, 2, ... points: an average shows exactly which games went into it
def counting_player(dates, season="2025-26") -> pd.DataFrame:
    return pd.concat([player(1, [d], pts=i, season=season) for i, d in enumerate(dates)], ignore_index=True)


def test_rolling_averages_use_only_earlier_games():
    df = add_rolling_features(add_combos(frame(counting_player(schedule(8)))))
    last5 = rows_of(df, 1)["pts_last5"].tolist()
    # NaN until 3 earlier games; game 3 sees 0-2, game 7 sees 2-6, never its own points
    assert np.isnan(last5[:3]).all()
    assert last5[3:] == [1.0, 1.5, 2.0, 3.0, 4.0]


def test_season_average_starts_over_each_season():
    df = frame(pd.concat([
        counting_player(schedule(3, "2024-10-22"), "2024-25"),
        counting_player(schedule(3, "2025-10-21"), "2025-26"),
    ], ignore_index=True))
    season = rows_of(add_season_features(add_combos(df)), 1)["pts_season"].tolist()
    # first game of each season NaN: last season never leaks into this one
    assert np.isnan(season[0]) and np.isnan(season[3])
    assert season[1:3] == [0.0, 0.5] and season[4:] == [0.0, 0.5]


def test_combos_are_sums_of_their_stats():
    df = add_combos(frame(player(1, schedule(1), pts=20, reb=10, ast=5, stl=2, blk=1)))
    assert df.loc[0, ["pra", "pr", "pa", "ra", "stocks"]].tolist() == [35, 30, 25, 15, 3]


def test_rest_days_are_the_days_since_the_last_game_capped_at_10():
    dates = [pd.Timestamp("2025-11-01"), pd.Timestamp("2025-11-02"), pd.Timestamp("2025-11-05"), pd.Timestamp("2025-12-01")]
    df = add_rest_days(frame(player(1, dates)))
    rest = df["rest_days"].tolist()
    assert np.isnan(rest[0]) and rest[1:] == [1, 3, 10]


def test_opponent_defense_uses_only_its_earlier_games():
    dates = schedule(5)
    # one player facing the same opponent every game, scoring 10, 20, 30, ...: the opponent allowed that much
    df = frame(pd.concat([player(1, [d], pts=10 * (i + 1)) for i, d in enumerate(dates)], ignore_index=True))
    df = add_opponent_features(add_combos(df))
    allowed = df["opp_pts_allowed"].tolist()
    assert df["opponent_id"].eq(OPPONENT).all()
    # NaN until the opponent has 3 earlier games; game 3 sees 10-30, game 4 sees 10-40
    assert np.isnan(allowed[:3]).all()
    assert allowed[3:] == [pytest.approx(20), pytest.approx(25)]
