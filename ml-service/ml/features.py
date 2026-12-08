"""
Builds the model's inputs (features) from the player games.
Every feature only uses games before the row's game, otherwise the model learns to cheat (data leakage).

    python -m ml.features   # prints one player's latest rows to check the numbers by hand
"""

import pandas as pd

from ml.data import STATS, load_player_games

# how many previous games the rolling averages look back
WINDOWS = [5, 10, 20]

# combo props are sums of box score stats, they get their own features and models like any stat
COMBOS = {
    "pra": ["pts", "reb", "ast"],
    "pr": ["pts", "reb"],
    "pa": ["pts", "ast"],
    "ra": ["reb", "ast"],
    "stocks": ["stl", "blk"],
}

# every stat that gets rolling / season / opponent features: the box score stats + the combos
FEATURE_STATS = STATS + list(COMBOS)


# adds the combo columns (pra = pts + reb + ast, ...) as if they were box score stats
def add_combos(df: pd.DataFrame) -> pd.DataFrame:
    for name, parts in COMBOS.items():
        df[name] = df[parts].sum(axis=1).astype("int16")
    return df


# averages of each stat and minutes over the player's previous 5, 10 and 20 games
# NaN until the player has 3 earlier games
def add_rolling_features(df: pd.DataFrame) -> pd.DataFrame:
    by_player = df.groupby("player_id")
    # shift(1) within each player: every row sees the previous game's numbers, never its own
    prev = by_player[FEATURE_STATS].shift(1)
    prev_min = by_player["minutes"].shift(1)

    for w in WINDOWS:
        # group again before rolling, shift() returns a plain frame and rolling would run across players
        # groupby().rolling() puts player_id in the index, reset_index drops it so rows line up with df
        rolled = prev.groupby(df["player_id"]).rolling(w, min_periods=3).mean()
        rolled = rolled.reset_index(level=0, drop=True)
        df[[f"{s}_last{w}" for s in FEATURE_STATS]] = rolled.astype("float32")

        rolled_min = prev_min.groupby(df["player_id"]).rolling(w, min_periods=3).mean()
        rolled_min = rolled_min.reset_index(level=0, drop=True)
        df[f"min_last{w}"] = rolled_min.astype("float32")

    return df


# each stat's average over the player's earlier games this season (pts_season, ...)
# NaN on the first game of a season, so last season's numbers never leak in
def add_season_features(df: pd.DataFrame) -> pd.DataFrame:
    # shift(1) within player + season: the first game of each season gets NaN
    by_season = df.groupby(["player_id", "season"], observed=True)
    prev = by_season[FEATURE_STATS].shift(1)

    # expanding() = a window that grows over every earlier row in the group
    season_avg = prev.groupby([df["player_id"], df["season"]], observed=True).expanding().mean()
    # drop the player_id and season index levels, sort_index puts rows back in df's order
    season_avg = season_avg.reset_index(level=[0, 1], drop=True).sort_index()

    df[[f"{s}_season" for s in FEATURE_STATS]] = season_avg.astype("float32")
    return df


# days since the player's previous game, capped at 10 (a long break is just "rested")
# NaN on the player's first game, so float32 instead of an int type
def add_rest_days(df: pd.DataFrame) -> pd.DataFrame:
    df["rest_days"] = df.groupby("player_id")["game_date"].diff().dt.days.clip(upper=10).astype("float32")
    return df


# how many games back the opponent's defense averages look
OPP_WINDOW = 10


# what tonight's opponent has allowed per game over its previous 10 games (opp_pts_allowed, ...)
# NaN until the defending team has 3 earlier games
def add_opponent_features(df: pd.DataFrame) -> pd.DataFrame:
    keys = ["opponent_id", "game_date"]
    opp_cols = [f"opp_{s}_allowed" for s in FEATURE_STATS]

    # one row per defending team per game: the stats of every player who faced it, summed
    # only played games: the live API's next games (no minutes yet) have no stats, a 0 would drag the average down
    # groupby sorts by team then date, so each team's games are in date order for the rolling below
    allowed = df[df["minutes"].notna()].groupby(keys)[FEATURE_STATS].sum().reset_index()

    # each team's average over its last 10 games, that game included = what the team's next game sees
    # groupby().rolling() puts opponent_id in the index, reset_index drops it so rows line up with allowed
    rolled = allowed.groupby("opponent_id")[FEATURE_STATS].rolling(OPP_WINDOW, min_periods=3).mean()
    allowed[opp_cols] = rolled.reset_index(level=0, drop=True).astype("float32")

    # every team + date some row faces, played or not, in date order per team (unplayed ones get NaN here)
    games = df[keys].drop_duplicates().merge(allowed[[*keys, *opp_cols]], on=keys, how="left").sort_values(keys)
    # a game sees the average after the team's previous game: shift(1) within the team
    # ffill: if that previous game isn't played yet either, the one before it counts (two next games in a row)
    games[opp_cols] = games.groupby("opponent_id")[opp_cols].shift(1)
    games[opp_cols] = games.groupby("opponent_id")[opp_cols].ffill()

    # attach to every player who faced that team on that date
    # only the key + new columns, otherwise the summed pts etc. would clash with the player's own (pts_x / pts_y)
    # merge returns a new frame, how="left" keeps every player row in the same order
    n = len(df)
    df = df.merge(games, on=keys, how="left")
    assert len(df) == n, "opponent merge duplicated rows"
    return df


# adds every feature to player games sorted by player and date
# training and the live API both use this, so the model always gets its inputs built the same way
def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = add_combos(df)
    df = add_rolling_features(df)
    df = add_season_features(df)
    df = add_rest_days(df)
    df = add_opponent_features(df)
    return df


# loads the games played and adds the features (training and evaluation)
# from_season = leave out older seasons, None = every season
def build_features(from_season: str | None = None) -> pd.DataFrame:
    return add_features(load_player_games(from_season=from_season))


if __name__ == "__main__":
    df = build_features()
    lebron = df["player_id"] == 2544

    # check by hand: pts_last5 / pts_season must not include the row's own pts
    print(df.loc[lebron, ["game_date", "pts", "pts_last5", "pts_season", "min_last5", "rest_days"]].tail(5))

    # opp_pts_allowed should be ~110-120 (a team's points allowed per game), ~10-20 means the grouping is off
    print(df.loc[lebron, ["game_date", "opponent_id", "pts", "opp_pts_allowed", "opp_reb_allowed"]].tail(5))

    print(f"{df.memory_usage(deep=True).sum() / 1e6:.0f} MB")
