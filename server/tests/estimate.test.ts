// blend-v1, the hit rate estimate of every leg: 40% last 10, 40% season, 20% vs the opponent,
// each hit rate pulled toward 50% by one extra hit and one extra miss
import { describe, expect, it } from "vitest";
import { estimate } from "../estimate.js";

const sample = (hits: number, games: number) => ({ hits, games });

describe("estimate", () => {
    it("has no chance without any games", () => {
        expect(estimate([])).toEqual({ chance: null, parts: [] });
        expect(estimate([{ key: "last10", label: "Last 10", sample: sample(0, 0) }]).chance).toBeNull();
    });

    it("pulls a small sample toward 50%", () => {
        // 10/10 -> 11/12, not 100%
        const result = estimate([{ key: "last10", label: "Last 10", sample: sample(10, 10) }]);
        expect(result.chance).toBeCloseTo(11 / 12);
        expect(result.parts[0]).toMatchObject({ hits: 10, games: 10, weight: 1 });
    });

    it("blends last 10, season and vs opponent 40 / 40 / 20", () => {
        const result = estimate([
            { key: "last10", label: "Last 10", sample: sample(5, 10) },     // 6/12 = 0.5
            { key: "season", label: "Season", sample: sample(20, 40) },     // 21/42 = 0.5
            { key: "opponent", label: "vs BOS", sample: sample(1, 4) },     // 2/6 = 0.333
        ]);
        expect(result.chance).toBeCloseTo(0.4 * 0.5 + 0.4 * 0.5 + 0.2 * (2 / 6));
        expect(result.parts.map((p) => p.weight)).toEqual([0.4, 0.4, 0.2]);
    });

    it("scales the weights back up when a sample is missing", () => {
        // never met the opponent: last 10 and season count half each
        const result = estimate([
            { key: "last10", label: "Last 10", sample: sample(8, 10) },
            { key: "season", label: "Season", sample: sample(10, 20) },
            { key: "opponent", label: "vs BOS", sample: null },
        ]);
        expect(result.parts.map((p) => p.key)).toEqual(["last10", "season"]);
        expect(result.parts.map((p) => p.weight)).toEqual([0.5, 0.5]);
        expect(result.chance).toBeCloseTo(0.5 * (9 / 12) + 0.5 * (11 / 22));
    });
});
