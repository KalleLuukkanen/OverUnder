"""
Builds the model's inputs (features) from the player games.
Every feature only uses games before the row's game, otherwise the model learns to cheat (data leakage).

    python -m ml.features   # prints one player's latest rows to check the numbers by hand
"""

import pandas as pd

from ml.data import STATS, load_player_games

# how many previous games the rolling averages look back
WINDOWS = [5, 10, 20]


# averages of each stat and minutes over the player's previous 5, 10 and 20 games
# NaN until the player has 3 earlier games
def add_rolling_features(df: pd.DataFrame) -> pd.DataFrame:
    by_player = df.groupby("player_id")
    # shift(1) within each player: every row sees the previous game's numbers, never its own
    prev = by_player[STATS].shift(1)
    prev_min = by_player["minutes"].shift(1)

    for w in WINDOWS:
        # group again before rolling, shift() returns a plain frame and rolling would run across players
        # groupby().rolling() puts player_id in the index, reset_index drops it so rows line up with df
        rolled = prev.groupby(df["player_id"]).rolling(w, min_periods=3).mean()
        rolled = rolled.reset_index(level=0, drop=True)
        df[[f"{s}_last{w}" for s in STATS]] = rolled.astype("float32")

        rolled_min = prev_min.groupby(df["player_id"]).rolling(w, min_periods=3).mean()
        rolled_min = rolled_min.reset_index(level=0, drop=True)
        df[f"min_last{w}"] = rolled_min.astype("float32")

    return df


# TODO 2: add_season_features(df), season average so far (pts_season, ...)

# TODO 3: rest_days, days since the player's previous game, capped at 10

# TODO 4: main block
