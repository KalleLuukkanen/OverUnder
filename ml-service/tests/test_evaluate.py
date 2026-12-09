"""
The backtest's bet lines and the model's over chance (ml.evaluate), also used by the live prediction log.
"""

import numpy as np
import pandas as pd
import pytest

from ml.evaluate import bet_lines, brier, make_bets, model_chance, picks_hit


@pytest.mark.parametrize("average, lines", [
    (22.0, [18.5, 22.5, 26.5]),   # step 20% of the average = 4.4 -> 4, around 22.5
    (12.5, [9.5, 12.5, 15.5]),    # 2.5 rounds up to 3 like JS Math.round (numpy's round would give 2)
    (3.2, [2.5, 3.5, 4.5]),       # the step is at least 1
])
def test_bet_lines_match_the_servers_rule(average, lines):
    # server/scripts/backtestEstimate.ts: floor(average) + 0.5, and Math.max(1, Math.round(average * 0.2)) either side
    assert bet_lines(np.array([average]))[0].tolist() == lines


def test_make_bets_leaves_out_lines_under_half_a_point():
    df = pd.DataFrame({"blk_last20": [0.4], "blk": [1]})
    bets = make_bets(df, np.array([0]), "blk")
    assert bets["line"].tolist() == [0.5, 1.5]          # -0.5 dropped
    assert bets["hit"].tolist() == [True, False]        # 1 block: over 0.5, not over 1.5


def test_model_chance_is_a_probability_that_falls_as_the_line_rises():
    lines = np.array([10.5, 15.5, 20.5, 25.5, 30.5])
    chance = model_chance(np.full(5, 20.0), lines, 0.1)
    assert ((chance > 0) & (chance < 1)).all()
    assert (np.diff(chance) < 0).all()
    # a line at the predicted average is close to a coin flip
    assert chance[2] == pytest.approx(0.5, abs=0.08)


def test_brier_and_picks_hit():
    chance = np.array([0.8, 0.3, 0.6])
    hit = np.array([True, False, False])
    assert brier(chance, hit) == pytest.approx((0.2 ** 2 + 0.3 ** 2 + 0.6 ** 2) / 3)
    assert picks_hit(chance, hit) == pytest.approx(2 / 3)   # over 80% hit, under 70% hit, over 60% missed
