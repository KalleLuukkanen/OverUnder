"""
Step 6: the model's inputs for every player's next game, for the live API.
The next game is added as one extra row after the player's played games, and the same add_features
as in training fills it in. Every feature uses shift(1), so that row sees exactly the games before it.

    python -m ml.predict   # prints a few players' next games and features to check by hand
"""

import json
from pathlib import Path

import lightgbm as lgb
import psycopg
import pandas as pd

from ml.data import read_sql, load_player_games
from ml.features import ABSENCE_FEATURES, absence_sums, add_features, next_game_rotation

# how far back the played games are loaded: the last 20 games, this season's average and
# the opponent's last 10 games all fit in it, also early in a new season (last season's end is in)
HISTORY_DAYS = 400

# each player's team's next game that hasn't been played (no score yet), same as the app's "next game"
# DISTINCT ON keeps the first row per player in the ORDER BY order = the earliest game
UPCOMING_SQL = """
    SELECT DISTINCT ON (p.id)
        p.id AS player_id, p.team_id, g.id AS game_id, g.game_date, g.start_time, g.season,
        g.home_team_id = p.team_id AS is_home,
        CASE WHEN g.home_team_id = p.team_id THEN g.away_team_id ELSE g.home_team_id END AS opponent_id
    FROM nba_player p
    JOIN nba_game g ON p.team_id IN (g.home_team_id, g.away_team_id)
    WHERE g.game_date >= current_date AND g.home_score IS NULL
    ORDER BY p.id, g.game_date, g.start_time
"""


# is the data up to date: games played at least 2 days ago (within 30 days) that have no box score yet
# yesterday's games are allowed to be missing, the daily sync may not have run yet
# and the newest date that has box scores, for the message
FRESHNESS_SQL = """
    SELECT
        (SELECT count(*) FROM nba_game g
            WHERE g.game_date BETWEEN current_date - 30 AND current_date - 2
                AND NOT EXISTS (SELECT 1 FROM nba_player_game pg WHERE pg.game_id = g.id)) AS missing,
        (SELECT max(g.game_date) FROM nba_game g
            WHERE g.game_date >= current_date - 400
                AND EXISTS (SELECT 1 FROM nba_player_game pg WHERE pg.game_id = g.id)) AS latest
"""


# the trained models and their spreads (alphas) for the given stats, as {stat: Booster} and {stat: alpha}
# only stats with both a model file and a spread are loaded: a model without its spread can't give a chance
# nothing trained yet (a fresh clone: models/ isn't in git) = two empty dicts, not an error,
# so the API can start and say the model isn't trained instead of crashing in a restart loop
def load_models(model_dir: Path, alphas_file: Path, targets: list[str]) -> tuple[dict, dict]:
    alphas = json.loads(alphas_file.read_text()) if alphas_file.exists() else {}
    models = {
        t: lgb.Booster(model_file=str(model_dir / f"{t}.txt"))
        for t in targets
        if (model_dir / f"{t}.txt").exists() and t in alphas
    }
    return models, {t: alphas[t] for t in models}


# how many recent games are missing their box scores, and the newest box score date (None if none)
# with games missing the features are wrong without any error: too many rest days, old averages
def data_freshness() -> dict:
    with psycopg.connect() as conn:
        missing, latest = conn.execute(FRESHNESS_SQL).fetchone()
    return {"missing_games": missing, "latest_box_score": latest}


# a fingerprint of everything the next-game features are built from, cheap to read (~50 ms):
# - games: the schedule from 30 days back on, with start times and scores (new games, results, moved games)
# - box_scores: how many box score rows those games have (the sync's new box scores)
# - rosters: every player's team (trades and signings change whose next game is whose)
# if none of these changed since the last build, building again would give the same table
DATA_VERSION_SQL = """
    SELECT
        (SELECT md5(string_agg(id || coalesce(start_time::text, '') || coalesce(home_score::text, ''), ',' ORDER BY id))
            FROM nba_game WHERE game_date >= current_date - 30) AS games,
        (SELECT count(*) FROM nba_player_game pg JOIN nba_game g ON g.id = pg.game_id
            WHERE g.game_date >= current_date - 30) AS box_scores,
        (SELECT md5(string_agg(id || ':' || coalesce(team_id::text, ''), ',' ORDER BY id))
            FROM nba_player) AS rosters
"""


# the data's fingerprint as a tuple, compared with the one of the last build
def data_version() -> tuple:
    with psycopg.connect() as conn:
        return tuple(conn.execute(DATA_VERSION_SQL).fetchone())


# the names for the who's-out toggle
NAMES_SQL = "SELECT id AS player_id, name FROM nba_player"


# the absence features of the next game from the rotation's out players, leaving out the player himself
# add_absence_features gives every player of a team the same numbers, so a player who missed the team's latest
# game would be counted as missing in his own row too; training never saw that (his row = a game he played)
def next_game_absence(rows: pd.DataFrame, rotation: pd.DataFrame) -> pd.DataFrame:
    # every next-game row paired with the out players of its team, then the player himself dropped
    pairs = rows[["player_id", "team_id"]].merge(rotation[rotation["out"]], on="team_id", suffixes=("", "_out"))
    pairs = pairs[pairs["player_id"] != pairs["player_id_out"]]
    sums = absence_sums(pairs, ["player_id"])
    rows = rows.drop(columns=ABSENCE_FEATURES).merge(sums, on="player_id", how="left")
    rows[ABSENCE_FEATURES] = rows[ABSENCE_FEATURES].fillna(0).astype("float32")  # nobody out = 0
    return rows


# one row per player with an upcoming game: the game's info + every model input, player_id as the index
# and each team's rotation for its next game (next_game_rotation + names), for the who's-out toggle
def next_game_features() -> tuple[pd.DataFrame, pd.DataFrame]:
    played = load_player_games(since_days=HISTORY_DAYS)
    upcoming = read_sql(
        UPCOMING_SQL,
        dtype={"player_id": "int32", "team_id": "int32", "opponent_id": "int32", "game_id": str, "season": str},
        parse_dates=["game_date", "start_time"],
    )
    # players without recent games have nothing to predict from
    upcoming = upcoming[upcoming["player_id"].isin(played["player_id"])]

    # the next game as a row with unknown stats (NaN), marked so it can be picked out afterwards
    next_rows = upcoming.drop(columns=["game_id", "start_time"]).assign(is_next=True)
    df = pd.concat([played.assign(is_next=False), next_rows], ignore_index=True)
    df["season"] = df["season"].astype(str)  # category + text would mix types

    # the features need each player's games in date order, the next game last
    # stable sort keeps the played games' order, and is_next sorts after a same-day played game
    df = df.sort_values(["player_id", "game_date", "is_next"], kind="stable").reset_index(drop=True)
    df = add_features(df)

    # the game's id and start time (UTC, NaT if not known yet) come back with the features
    rows = df[df["is_next"]].merge(upcoming[["player_id", "game_id", "start_time"]], on="player_id")

    rotation = next_game_rotation(df)
    rows = next_game_absence(rows, rotation)
    rotation = rotation.merge(read_sql(NAMES_SQL, dtype={"player_id": "int32"}), on="player_id", how="left")
    return rows.set_index("player_id"), rotation


if __name__ == "__main__":
    print(data_freshness())
    table, rotation = next_game_features()
    print(f"{len(table)} players with an upcoming game, {rotation['out'].sum()} rotation players out")
    # LeBron and a few others: pts_last10 / pts_season should look like their real numbers
    print(table[["game_id", "game_date", "opponent_id", "is_home", "pts_last10", "pts_season", "opp_pts_allowed", "rest_days"]].head(8))
