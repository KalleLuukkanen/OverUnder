"""
Teammate absences (v2): who counts as out in a team game, for how long, and with what numbers.
Team 1's players: 1 = a star who misses games, 2 = a starter who always plays (his rows are read),
3 = a bench player (10 min a game) who misses games too.
"""

import pandas as pd
import pytest

from ml.features import ABSENCE_FEATURES, AVG_COLS, add_absence_features
from ml.predict import next_game_absence
from tests.factory import frame, next_game, player, rows_of, schedule

STAR, STARTER, BENCH = 1, 2, 3


def missing_count(df: pd.DataFrame, player_id: int) -> list[float]:
    return rows_of(df, player_id)["missing_count"].tolist()


def test_a_rotation_player_who_misses_games_is_out_for_his_teammates():
    dates = schedule(15)
    df = add_absence_features(frame(
        player(STAR, dates, [*range(0, 6), *range(9, 15)], minutes=34, pts=30, fga=22, ast=7, reb=8),
        player(STARTER, dates, minutes=30),
        player(BENCH, dates, [*range(0, 6), *range(9, 15)], minutes=10),
    ))

    # out in games 6-8, the ones before he played again; the bench player (under 20 min) never counts
    assert missing_count(df, STARTER) == [0] * 6 + [1] * 3 + [0] * 6
    # what he leaves behind: his averages over his last 10 games
    star_out = rows_of(df, STARTER).iloc[6]
    assert star_out["missing_min"] == pytest.approx(34)
    assert (star_out["missing_pts"], star_out["missing_fga"], star_out["missing_ast"], star_out["missing_reb"]) == (30, 22, 7, 8)


def test_the_absent_player_has_no_rows_of_his_own_while_out():
    dates = schedule(15)
    df = add_absence_features(frame(
        player(STAR, dates, [*range(0, 6), *range(9, 15)], minutes=34),
        player(STARTER, dates),
    ))
    # his game back (9) isn't an absence: he played it
    assert missing_count(df, STAR) == [0] * 12


def test_an_absence_counts_for_10_team_games_then_drops_off():
    dates = schedule(20)
    df = add_absence_features(frame(
        player(STAR, dates, [*range(0, 6), 18, 19], minutes=34),
        player(STARTER, dates),
    ))
    # missed games 6-17: counted in the first 10 (6-15), after that it's in the teammates' own recent numbers
    assert missing_count(df, STARTER) == [0] * 6 + [1] * 10 + [0] * 4


def test_a_player_needs_3_games_to_have_averages():
    dates = schedule(10)
    df = add_absence_features(frame(
        player(STAR, dates, [0, 1], minutes=34),   # 2 games, then gone: no 10-game average to count
        player(STARTER, dates),
    ))
    assert missing_count(df, STARTER) == [0] * 10


def test_an_absence_does_not_carry_over_to_the_next_season():
    season1, season2 = schedule(10, "2024-10-22"), schedule(5, "2025-10-21")
    df = add_absence_features(frame(
        player(STAR, season1, minutes=34, season="2024-25"),   # played all of last season, then left
        player(STARTER, season1, season="2024-25"),
        player(STARTER, season2, season="2025-26"),
    ))
    assert missing_count(df, STARTER) == [0] * 15


def test_the_next_game_counts_only_those_who_missed_the_latest_game():
    dates = schedule(11)   # 10 played, the 11th is the next game
    played = dates[:10]
    df = add_absence_features(frame(
        player(STAR, played, minutes=34),               # played the latest game: expected to play
        player(4, played, range(0, 8), minutes=28),     # missed the last 2: still out
        player(STARTER, played),
        next_game(STAR, dates[10]), next_game(4, dates[10]), next_game(STARTER, dates[10]),
    ))
    starter = rows_of(df, STARTER)
    assert starter["missing_count"].tolist() == [0] * 8 + [1, 1, 1]
    assert starter.iloc[-1]["missing_min"] == pytest.approx(28)


def test_the_next_game_never_counts_a_player_as_missing_in_his_own_row():
    avg = {c: 0.0 for c in AVG_COLS} | {"avg_minutes": 34.0, "avg_pts": 30.0}
    rows = pd.DataFrame({
        "player_id": [STAR, STARTER, 9], "team_id": [1, 1, 5],
        **{f: [99.0] * 3 for f in ABSENCE_FEATURES},   # add_absence_features' team-wide numbers, replaced
    })
    rotation = pd.DataFrame([
        {"team_id": 1, "player_id": STAR, "out": True, **avg},       # missed the latest game
        {"team_id": 1, "player_id": STARTER, "out": False, **avg},
    ])
    result = next_game_absence(rows, rotation).set_index("player_id")

    assert result.loc[STARTER, "missing_count"] == 1
    assert result.loc[STARTER, "missing_pts"] == 30
    assert result.loc[STAR, "missing_count"] == 0    # out himself: not missing in his own row
    assert result.loc[9, "missing_count"] == 0       # another team: nobody out
