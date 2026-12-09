// a leg's and a parlay's chance: the model's when it has one, the hit rates' otherwise, legs multiplied
import { chanceSource, estimateParlay, legChance, percent } from "./parlayEstimate";
import { playerLeg, teamLeg } from "../../test/legs";

const model = (chance: number) => ({ name: "lgbm-v3", chance, mean: 27.1 });

describe("legChance", () => {
    it("uses the model's chance when the leg has one, the hit rate blend otherwise", () => {
        expect(legChance(playerLeg({ model: model(0.45) }))).toBe(0.45);
        expect(legChance(playerLeg())).toBe(0.6);
        expect(legChance(playerLeg({ estimate: { chance: null, parts: [] } }))).toBeNull();
    });
});

describe("estimateParlay", () => {
    it("multiplies the legs' chances", () => {
        expect(estimateParlay([playerLeg({ model: model(0.5) }), teamLeg()])).toBeCloseTo(0.3);
    });

    it("has no chance when a leg has nothing to estimate from, or there are no legs", () => {
        expect(estimateParlay([playerLeg(), teamLeg({ estimate: { chance: null, parts: [] } })])).toBeNull();
        expect(estimateParlay([])).toBeNull();
    });

    it("live: a settled leg counts as it went, the open ones by their chance", () => {
        const legs = [playerLeg({ status: "hit" }), teamLeg()];
        expect(estimateParlay(legs, true)).toBeCloseTo(0.6);           // the hit is certain now
        expect(estimateParlay(legs)).toBeCloseTo(0.36);                // before the games
        expect(estimateParlay([playerLeg({ status: "miss" }), teamLeg()], true)).toBe(0);
        expect(estimateParlay([playerLeg({ status: "push" }), playerLeg({ status: "void" })], true)).toBe(1);
    });
});

describe("chanceSource", () => {
    it("says where the parlay's chance comes from", () => {
        expect(chanceSource([playerLeg({ model: model(0.5) })])).toBe("ML model");
        expect(chanceSource([teamLeg()])).toBe("blended hit rates");
        expect(chanceSource([playerLeg({ model: model(0.5) }), teamLeg(), teamLeg()])).toBe("ML model on 1 of 3 legs, hit rates on the rest");
    });
});

describe("percent", () => {
    it("rounds to whole percents, small chances keep a decimal", () => {
        expect(percent(0.4567)).toBe("46%");
        expect(percent(0.0456)).toBe("4.6%");
        expect(percent(0)).toBe("0%");
    });
});
