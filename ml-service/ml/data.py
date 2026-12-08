"""
Loads the training data from Postgres into pandas.

    python -m ml.data   # quick check: prints the first rows and the column types
"""

import io
import re

import pandas as pd
import psycopg

# one row per player per game played, oldest first for each player
# minutes > 0 also drops NULL minutes (DNPs), their zeros would drag the averages down
PLAYER_GAMES_SQL = """
    SELECT pg.player_id, pg.team_id, pg.opponent_id, pg.is_home,
        g.game_date, g.season, pg.minutes,
        pg.pts, pg.reb, pg.ast, pg.stl, pg.blk, pg.tov,
        pg.fgm, pg.fga, pg.fg3m, pg.fg3a, pg.ftm, pg.fta
    FROM nba_player_game pg
    JOIN nba_game g ON g.id = pg.game_id
    WHERE pg.minutes > 0 {since}
    ORDER BY pg.player_id, g.game_date
"""

# the box score stats the models predict (combos like pra are sums of these)
STATS = ["pts", "reb", "ast", "stl", "blk", "tov", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta"]
IDS = ["player_id", "team_id", "opponent_id"]


# column types for read_csv: small numbers keep the frame light in memory
# int16 goes to 32767 (plenty for a box score), ids go up to ~1.6 billion so they need int32
# season has ~30 distinct values: category stores each text once and the rows point to it
DTYPES = {
    **{s: "int16" for s in STATS},
    **{i: "int32" for i in IDS},
    "minutes": "float32",
    "season": "category",
}


# runs a query and returns the result as a DataFrame
# Postgres writes the result as CSV (COPY) and pandas parses it straight into typed columns.
# fetchall() would first build millions of Python objects, which needs over a gigabyte at peak.
# connection details come from the PG* env vars (project.env via compose)
def read_sql(sql: str, dtype: dict | None = None, parse_dates: list[str] | None = None) -> pd.DataFrame:
    buffer = io.BytesIO()
    with psycopg.connect() as conn:
        with conn.cursor() as cur:
            with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv, HEADER)") as copy:
                for chunk in copy:
                    buffer.write(chunk)
    buffer.seek(0)  # back to the start so read_csv reads from the beginning
    # CSV booleans are "t" / "f"
    return pd.read_csv(buffer, dtype=dtype, parse_dates=parse_dates, true_values=["t"], false_values=["f"])


# games played, oldest first for each player, None = all games
# since_days = only the latest days' games (the live API needs just the recent history)
# from_season = only that season and later, e.g. '2016-17' (the evaluation, to fit in memory)
def load_player_games(since_days: int | None = None, from_season: str | None = None) -> pd.DataFrame:
    since = ""
    if since_days:
        since = f"AND g.game_date >= current_date - {int(since_days)}"
    if from_season:
        # checked before it goes into the SQL text: only the '2016-17' format gets through
        if not re.fullmatch(r"\d{4}-\d{2}", from_season):
            raise ValueError(f"invalid season {from_season!r}")
        since += f" AND g.season >= '{from_season}'"
    return read_sql(PLAYER_GAMES_SQL.format(since=since), dtype=DTYPES, parse_dates=["game_date"])


if __name__ == "__main__":
    df = load_player_games()
    print(df.head())
    print(df.dtypes)
    print(f"{df.memory_usage(deep=True).sum() / 1e6:.0f} MB")
