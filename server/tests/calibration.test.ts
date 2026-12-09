// the Brier score, picks hit and calibration buckets, used by the backtest and the real legs' report
import { describe, expect, it } from "vitest";
import { Scorer } from "../calibration.js";

describe("Scorer", () => {
    it("has nothing to say before any bets", () => {
        expect(new Scorer().score()).toEqual({ samples: 0, brier: null, picks_hit: null, buckets: [] });
    });

    it("scores the chances against what happened", () => {
        const scorer = new Scorer(0.1);
        scorer.add(0.83, true);    // over at 83%, hit
        scorer.add(0.27, false);   // under at 73%, hit (the over missed)
        scorer.add(0.64, false);   // over at 64%, missed
        const score = scorer.score();

        expect(score.samples).toBe(3);
        expect(score.brier).toBeCloseTo((0.17 ** 2 + 0.27 ** 2 + 0.64 ** 2) / 3, 4);
        expect(score.picks_hit).toBeCloseTo(2 / 3, 4);
        // each bet in the bucket of the side we'd bet: 60-70%, 70-80%, 80-90%
        expect(score.buckets).toEqual([
            { from: 0.6, to: 0.7, count: 1, predicted: 0.64, actual: 0 },
            { from: 0.7, to: 0.8, count: 1, predicted: 0.73, actual: 1 },
            { from: 0.8, to: 0.9, count: 1, predicted: 0.83, actual: 1 },
        ]);
    });

    it("puts a 100% chance in the top bucket", () => {
        const scorer = new Scorer(0.05);
        scorer.add(1, true);
        expect(scorer.score().buckets).toEqual([{ from: 0.95, to: 1, count: 1, predicted: 1, actual: 1 }]);
        expect(scorer.brier()).toBe(0);
    });

    it("always saying 50% gives a Brier score of 0.25", () => {
        const scorer = new Scorer();
        scorer.add(0.5, true);
        scorer.add(0.5, false);
        expect(scorer.brier()).toBe(0.25);
    });
});
