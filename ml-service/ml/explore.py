"""
A first look at the training data.

    docker compose run --rm ml   # the ml service runs this by default
"""

import pandas as pd

from ml.data import STATS, load_player_games

# show every column and use the terminal's width, pandas hides the middle ones with "..." by default
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 200)

LEBRON = 2544


if __name__ == "__main__":
    df = load_player_games()

    print(df.shape)
    print(f"{df.memory_usage(deep=True).sum() / 1e6:.0f} MB")

    # count, mean, spread and percentiles per stat
    print(df[STATS].describe().round(1))

    # observed=True skips seasons with no rows (season is a category column)
    print(df.groupby("season", observed=True).size())

    # one player's latest games, the rows are already in date order
    lebron = df[df["player_id"] == LEBRON]
    print(lebron[["game_date", "opponent_id", "minutes", "pts", "reb", "ast"]].tail(10))

    # mean above the median = a long tail of big games pulling the mean up
    print(f"Mean: {df['pts'].mean():.2f}")
    print(f"Median: {df['pts'].median():.0f}")
