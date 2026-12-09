"""
Teammates back from a long absence (v3), and each team's rotation for its next game (the who's-out toggle).
Team 1's players: 1 = a star who is out for a long time and comes back, 2 = a starter who always plays.
"""

import pandas as pd
import pytest

from ml.features import add_return_features, next_game_rotation
from tests.factory import frame, next_game, player, rows_of, schedule

STAR, STARTER = 1, 2


def back_count(df: pd.DataFrame, player_id: int) -> list[float]:
    return rows_of(df, player_id)["back_count"].tolist()


def test_a_player_back_from_10_missed_games_counts_as_back_for_10_team_games():
    dates = schedule(30)
    df = add_return_features(frame(
        # 30 points a game before the injury, 10 after it: the team gets back what he was before
        player(STAR, dates, range(0, 6), minutes=34, pts=30),
        player(STAR, dates, range(16, 30), minutes=34, pts=10),
        player(STARTER, dates),
    ))

    # missed games 6-15 (10), back in game 16: counts in games 16-25
    assert back_count(df, STARTER) == [0] * 16 + [1] * 10 + [0] * 4
    assert rows_of(df, STARTER).iloc[16]["back_pts"] == 30   # his averages from before the absence
    # never in his own rows: only teammates' roles change when he's back
    assert back_count(df, STAR) == [0] * 20


def test_9_missed_games_is_not_a_long_absence():
    dates = schedule(25)
    df = add_return_features(frame(
        player(STAR, dates, [*range(0, 6), *range(15, 25)], minutes=34),   # missed 6-14 (9)
        player(STARTER, dates),
    ))
    assert back_count(df, STARTER) == [0] * 25


def test_a_bench_player_coming_back_does_not_count():
    dates = schedule(25)
    df = add_return_features(frame(
        player(STAR, dates, [*range(0, 6), *range(16, 25)], minutes=12),   # 12 min a game before: not rotation
        player(STARTER, dates),
    ))
    assert back_count(df, STARTER) == [0] * 25


def test_the_next_game_counts_a_returned_player_who_played_the_latest_game():
    dates = schedule(21)   # 20 played, the 21st is the next game
    played = dates[:20]
    df = add_return_features(frame(
        player(STAR, played, [*range(0, 6), *range(16, 20)], minutes=34, pts=30),
        player(STARTER, played),
        next_game(STAR, dates[20]), next_game(STARTER, dates[20]),
    ))
    # back in game 16, the next game is the 5th since: still back
    assert rows_of(df, STARTER).iloc[-1]["back_count"] == 1
    assert rows_of(df, STAR).iloc[-1]["back_count"] == 0


def test_next_game_rotation_sorts_out_who_is_playing_out_long_out_and_back():
    dates = schedule(21)
    played = dates[:20]
    df = frame(
        player(STARTER, played, minutes=30),                                  # played everything
        player(3, played, minutes=10),                                        # bench: not in the rotation
        player(4, played, range(0, 18), minutes=28),                          # missed the last 2
        player(5, played, range(0, 6), minutes=34, pts=25),                   # out since game 6 (14 games)
        player(6, played, range(0, 5), minutes=34, pts=30),                   # missed 5-14, back from 15
        player(6, played, range(15, 20), minutes=34, pts=12),
        *[next_game(p, dates[20]) for p in (STARTER, 3, 4, 5, 6)],
    )
    rot = next_game_rotation(df).set_index("player_id")

    assert sorted(rot.index) == [STARTER, 4, 5, 6]
    flags = rot[["out", "long_out", "back", "games_out"]].astype(int).to_dict("index")
    assert flags[STARTER] == {"out": 0, "long_out": 0, "back": 0, "games_out": 0}
    assert flags[4] == {"out": 1, "long_out": 0, "back": 0, "games_out": 2}
    assert flags[5] == {"out": 0, "long_out": 1, "back": 0, "games_out": 14}
    assert flags[6] == {"out": 0, "long_out": 0, "back": 1, "games_out": 0}
    # what the team gets back: the returned player's numbers from before, the long-out player's latest ones
    assert rot.loc[6, "pre_avg_pts"] == 30
    assert rot.loc[6, "avg_pts"] == pytest.approx((30 * 5 + 12 * 5) / 10)
    assert rot.loc[5, "pre_avg_pts"] == 25
