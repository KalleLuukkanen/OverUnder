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


# teammate absences: a rotation teammate (20+ min a game over his last 10) is "out" for a team game when his
# last game was for this team, at most 10 team games earlier in the same season, and he hasn't played again since.
# After 10 games he drops off: by then his absence is in the teammates' own recent averages.
# Same season only, so a player who retired or left in the summer isn't "out" for the next season's first games.
ABSENCE_GAMES = 10
ROTATION_MINUTES = 20
# what the missing players usually put up per game, summed over everyone out
ABSENCE_STATS = ["pts", "fga", "ast", "reb"]
ABSENCE_FEATURES = ["missing_count", "missing_min", *[f"missing_{s}" for s in ABSENCE_STATS]]
# v3: a rotation teammate back from a long absence (missed ABSENCE_GAMES+ team games in a row) counts as "back"
# in his first RETURN_GAMES team games back: the player's recent numbers were made without him
RETURN_GAMES = 10
RETURN_FEATURES = ["back_count", "back_min", *[f"back_{s}" for s in ABSENCE_STATS]]


# every team game in date order, numbered per team (n); unplayed = no box score rows yet (the live API's next game)
def team_games(df: pd.DataFrame) -> pd.DataFrame:
    played = df["minutes"].notna()
    games = df[["team_id", "game_date", "season"]].drop_duplicates(["team_id", "game_date"])
    played_keys = df.loc[played, ["team_id", "game_date"]].drop_duplicates().assign(has_rows=True)
    games = games.merge(played_keys, on=["team_id", "game_date"], how="left")
    games["unplayed"] = games["has_rows"].isna()
    games = games.drop(columns="has_rows").sort_values(["team_id", "game_date"]).reset_index(drop=True)
    games["n"] = games.groupby("team_id").cumcount()
    return games


# what an absent teammate leaves behind: his per-game averages (minutes and ABSENCE_STATS) over his last 10 games
AVG_COLS = ["avg_minutes", *[f"avg_{s}" for s in ABSENCE_STATS]]


# every played game with the player's averages over his last 10 games (that game included),
# the date he played again (any team, NaT = not yet), and the team game's season and number
def player_averages(df: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    cols = ["minutes", *ABSENCE_STATS]
    p = df.loc[df["minutes"].notna(), ["player_id", "team_id", "game_date", *cols]]
    by_player = p.groupby("player_id")
    avg = by_player[cols].rolling(10, min_periods=3).mean().reset_index(level=0, drop=True)
    p = p.assign(**{f"avg_{c}": avg[c] for c in cols}, next_date=by_player["game_date"].shift(-1))
    return p.merge(games[["team_id", "game_date", "season", "n"]], on=["team_id", "game_date"])


# the games of rotation players: 20+ min a game over the last 10
def rotation_games(df: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    p = player_averages(df, games)
    return p[p["avg_minutes"] >= ROTATION_MINUTES]


# the absence features from the absent players' averages: count and sums, 0 when nobody is out
# prefix "back" = the same sums for teammates back from a long absence (their averages from before it)
def absence_sums(out: pd.DataFrame, keys: list[str], prefix: str = "missing") -> pd.DataFrame:
    return out.groupby(keys).agg(**{
        f"{prefix}_count": ("avg_minutes", "size"),
        f"{prefix}_min": ("avg_minutes", "sum"),
        **{f"{prefix}_{s}": (f"avg_{s}", "sum") for s in ABSENCE_STATS},
    }).reset_index()


# the same sums for one player's next game from a few teammates (rows of next_game_rotation), for the API's toggle
def absence_values(out: pd.DataFrame, prefix: str = "missing") -> dict[str, float]:
    return {
        f"{prefix}_count": float(len(out)),
        f"{prefix}_min": float(out["avg_minutes"].sum()),
        **{f"{prefix}_{s}": float(out[f"avg_{s}"].sum()) for s in ABSENCE_STATS},
    }


# per player game: how many rotation teammates are out, and the minutes / points / shots / assists / rebounds
# they usually take (0 when nobody is out). Uses only games before the row, like every feature.
# A game not played yet (the live API's next game): a teammate who already missed the team's latest game is
# assumed still out (carry-over), everyone else is expected to play
def add_absence_features(df: pd.DataFrame) -> pd.DataFrame:
    games = team_games(df)
    p = rotation_games(df, games)

    # the team's next 1-10 games after each rotation game: the player is out in the ones before he plays again
    events = []
    for k in range(1, ABSENCE_GAMES + 1):
        later = p[["team_id", "season", "n", "next_date", *AVG_COLS]].assign(n=p["n"] + k)
        later = later.merge(games, on=["team_id", "n"], suffixes=("_last", ""))
        out = later["season"] == later["season_last"]
        out &= later["next_date"].isna() | (later["game_date"] < later["next_date"])
        # an unplayed game: only someone who already missed the latest game (k >= 2) is assumed still out
        out &= ~later["unplayed"] | (k >= 2)
        events.append(later.loc[out, ["team_id", "game_date", *AVG_COLS]])
    missing = absence_sums(pd.concat(events, ignore_index=True), ["team_id", "game_date"])

    n = len(df)
    df = df.merge(missing, on=["team_id", "game_date"], how="left")
    assert len(df) == n, "absence merge duplicated rows"
    df[ABSENCE_FEATURES] = df[ABSENCE_FEATURES].fillna(0).astype("float32")  # nobody out = 0
    return df


# every game a player plays in his first RETURN_GAMES team games back from a long absence: he missed
# ABSENCE_GAMES+ team games in a row, same team and season, and was in the rotation before it.
# AVG_COLS = his averages from before the absence (what the team got back); back_n = the team game he returned in
def return_games(df: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    p = player_averages(df, games).sort_values(["player_id", "game_date"])
    prev = p.groupby("player_id")[["team_id", "season", "n", *AVG_COLS]].shift(1)  # his game before this one
    start = (
        (prev["team_id"] == p["team_id"]) & (prev["season"] == p["season"])
        & (p["n"] - prev["n"] - 1 >= ABSENCE_GAMES)          # team games missed in between
        & (prev["avg_minutes"] >= ROTATION_MINUTES)
    )
    starts = p.loc[start, ["player_id", "team_id", "season", "n"]].rename(columns={"n": "back_n"})
    starts[AVG_COLS] = prev.loc[start, AVG_COLS].to_numpy()
    back = p[["player_id", "team_id", "season", "game_date", "n"]].merge(starts, on=["player_id", "team_id", "season"])
    return back[(back["n"] >= back["back_n"]) & (back["n"] < back["back_n"] + RETURN_GAMES)]


# the players back from a long absence who should count in a team's next (unplayed) game: they played the
# team's latest game and are still within their first RETURN_GAMES (the same carry-over idea as the absences)
def returns_carry_over(back: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    nxt = games.loc[games["unplayed"], ["team_id", "season", "n", "game_date"]]
    carry = back.drop(columns="game_date").merge(nxt, on=["team_id", "season"], suffixes=("", "_next"))
    carry = carry[(carry["n"] == carry["n_next"] - 1) & (carry["n_next"] < carry["back_n"] + RETURN_GAMES)]
    return carry


# per player game: the teammates back from a long absence (count and their pre-absence minutes, points, ...)
# a returning player isn't counted in his own row (only teammates change his role)
def add_return_features(df: pd.DataFrame) -> pd.DataFrame:
    games = team_games(df)
    back = return_games(df, games)
    events = pd.concat([back, returns_carry_over(back, games)], ignore_index=True)
    events = events[["team_id", "game_date", "player_id", *AVG_COLS]]

    team = absence_sums(events, ["team_id", "game_date"], prefix="back")
    own = absence_sums(events, ["player_id", "game_date"], prefix="back")
    n = len(df)
    df = df.merge(team, on=["team_id", "game_date"], how="left")
    df = df.merge(own, on=["player_id", "game_date"], how="left", suffixes=("", "_own"))
    assert len(df) == n, "return merge duplicated rows"
    for f in RETURN_FEATURES:
        df[f] = (df[f].fillna(0) - df[f"{f}_own"].fillna(0)).astype("float32")  # nobody back = 0
    return df.drop(columns=[f"{f}_own" for f in RETURN_FEATURES])


# each team's rotation for its next (unplayed) game, by the same rules as the absence and return features:
# rotation players whose latest game was for the team, this season.
# out = the carry-over default (he missed the team's latest game, within its last 10 games); the API lets
# the user change who's out. long_out = out longer than that: his absence is already in his teammates'
# recent numbers, so he doesn't count as out (the user can mark him back instead). games_out = team games missed.
# back = in his first RETURN_GAMES back from a long absence and played the latest game (counts as back by default),
# pre_* = his averages from before the absence (what the team gets back; a long_out player's current averages)
def next_game_rotation(df: pd.DataFrame) -> pd.DataFrame:
    games = team_games(df)
    pa = player_averages(df, games)
    latest = pa[pa["next_date"].isna()]  # each player's latest game

    carry = returns_carry_over(return_games(df, games), games)
    pre = {c: f"pre_{c}" for c in AVG_COLS}
    latest = latest.merge(carry[["player_id", "team_id", *AVG_COLS]].rename(columns=pre),
                          on=["player_id", "team_id"], how="left")
    latest = latest.assign(back=latest["pre_avg_minutes"].notna())
    # the rotation, and a player back who isn't yet (minutes eased in): he's still what the team got back
    latest = latest[(latest["avg_minutes"] >= ROTATION_MINUTES) | latest["back"]]

    nxt = games.loc[games["unplayed"], ["team_id", "season", "n"]]
    rot = latest.merge(nxt, on="team_id", suffixes=("", "_next"))
    k = rot["n_next"] - rot["n"]  # how many team games ago his latest one was (1 = the team's latest game)
    in_rotation = rot["avg_minutes"] >= ROTATION_MINUTES  # only these count as out, like in training
    rot = rot.assign(games_out=k - 1, out=(k >= 2) & (k <= ABSENCE_GAMES) & in_rotation,
                     long_out=(k > ABSENCE_GAMES) & in_rotation)
    rot = rot[(k >= 1) & (rot["season"] == rot["season_next"])]
    # a long_out player's latest averages are from before his absence: what the team would get back
    for c, pc in pre.items():
        rot[pc] = rot[pc].where(~rot["long_out"], rot[c])
    cols = ["team_id", "player_id", "out", "long_out", "games_out", "back", *AVG_COLS, *pre.values()]
    return rot[cols].reset_index(drop=True)


# adds every feature to player games sorted by player and date
# training and the live API both use this, so the model always gets its inputs built the same way
def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = add_combos(df)
    df = add_rolling_features(df)
    df = add_season_features(df)
    df = add_rest_days(df)
    df = add_opponent_features(df)
    df = add_absence_features(df)
    df = add_return_features(df)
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
