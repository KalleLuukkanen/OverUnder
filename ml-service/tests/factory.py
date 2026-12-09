"""
Small made-up box scores for the tests: a schedule of team games and players who play some of them.
The rows look like ml.data.load_player_games' (one row per player per game played, sorted by player and date),
plus the live API's next-game rows (minutes and stats NaN) when asked for.
"""

import numpy as np
import pandas as pd

from ml.data import STATS

TEAM = 1
OPPONENT = 2


# n team game dates, every other day from the start
def schedule(n: int, start: str = "2025-10-21") -> list[pd.Timestamp]:
    return list(pd.date_range(start, periods=n, freq="2D"))


# one player's games: the given game numbers of the dates (None = all), with the same box score every game
# stats not given are 0, except pts / fga / ast / reb which get typical values
def player(player_id: int, dates: list[pd.Timestamp], played=None, *, minutes: float = 30, season: str = "2025-26",
           team_id: int = TEAM, **stats) -> pd.DataFrame:
    games = range(len(dates)) if played is None else played
    values = {"pts": 20, "fga": 15, "ast": 4, "reb": 6, **stats}
    rows = [{
        "player_id": player_id, "team_id": team_id, "opponent_id": OPPONENT, "is_home": True,
        "game_date": dates[i], "season": season, "minutes": float(minutes),
        **{s: float(values.get(s, 0)) for s in STATS},
    } for i in games]
    return pd.DataFrame(rows)


# the live API's row for a player's next (unplayed) game: nothing known but who, where and when
def next_game(player_id: int, date: pd.Timestamp, *, season: str = "2025-26", team_id: int = TEAM) -> pd.DataFrame:
    return pd.DataFrame([{
        "player_id": player_id, "team_id": team_id, "opponent_id": OPPONENT, "is_home": True,
        "game_date": date, "season": season, "minutes": np.nan, **{s: np.nan for s in STATS},
    }])


# the players' rows together, sorted like the real data (by player, then date)
def frame(*parts: pd.DataFrame) -> pd.DataFrame:
    df = pd.concat(parts, ignore_index=True)
    return df.sort_values(["player_id", "game_date"], kind="stable").reset_index(drop=True)


# one player's rows by game date, for reading a feature game by game
def rows_of(df: pd.DataFrame, player_id: int) -> pd.DataFrame:
    return df[df["player_id"] == player_id].set_index("game_date")
