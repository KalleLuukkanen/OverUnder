"""
The per-player miss correction (ml.correct, tested and not used): the misses it adds up
must come from earlier games only, like every feature.
"""

import numpy as np
import pandas as pd
import pytest

from ml.correct import correction, miss_sums
from tests.factory import frame, player, schedule


def two_seasons() -> pd.DataFrame:
    return frame(pd.concat([
        player(1, schedule(3, "2024-10-22"), season="2024-25"),
        player(1, schedule(3, "2025-10-21"), season="2025-26"),
    ], ignore_index=True))


def test_season_window_sums_only_this_seasons_earlier_misses():
    df = two_seasons()
    miss = np.array([1.0, 2.0, 4.0, 8.0, 16.0, 32.0])
    total, count = miss_sums(df, miss, "season")
    assert total.tolist() == [0, 1, 3, 0, 8, 24]
    assert count.tolist() == [0, 1, 2, 0, 1, 2]


def test_last_n_window_crosses_seasons_and_skips_unknown_misses():
    df = two_seasons()
    miss = np.array([np.nan, 2.0, 4.0, 8.0, 16.0, 32.0])   # NaN = no prediction for that game
    total, count = miss_sums(df, miss, "last20")
    assert total.tolist() == [0, 0, 2, 6, 14, 30]
    assert count.tolist() == [0, 0, 1, 2, 3, 4]


def test_correction_grows_toward_the_average_miss_with_more_games():
    total, count = np.array([5.0, 50.0]), np.array([1.0, 10.0])   # both miss by 5 a game
    assert correction(total, count, 10).tolist() == pytest.approx([5 / 11, 50 / 20])
    assert correction(total, count, None).tolist() == [0, 0]
