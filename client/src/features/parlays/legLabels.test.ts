// how legs are named on the parlays page and in the estimate breakdown
import { legBet, legName, legOutcome } from "./legLabels";
import { playerLeg, teamLeg } from "../../test/legs";

describe("legName", () => {
    it("names a player prop by last name, side, line and stat", () => {
        expect(legName(playerLeg())).toBe("Edwards O 25.5 PTS");
        expect(legName(playerLeg({ player_name: "Shai Gilgeous-Alexander", stat: "pra", side: "under", line: 40.5 }))).toBe("Gilgeous-Alexander U 40.5 PRA");
        expect(legName(playerLeg({ player_name: "Nene" }))).toBe("Nene O 25.5 PTS");   // a one-word name
    });

    it("names team bets the way bookmakers write them", () => {
        expect(legName(teamLeg())).toBe("LAL ML");
        expect(legName(teamLeg({ market: "spread", line: -5.5 }))).toBe("LAL -5.5");
        expect(legName(teamLeg({ market: "spread", line: 3.5 }))).toBe("LAL +3.5");
        expect(legName(teamLeg({ market: "total", line: 228.5 }))).toBe("LAL O 228.5 game total");
    });
});

describe("legBet", () => {
    it("describes the bet after the name", () => {
        expect(legBet(playerLeg())).toBe("Over 25.5 PTS");
        expect(legBet(teamLeg())).toBe("to win (moneyline)");
        expect(legBet(teamLeg({ market: "spread", line: -5.5 }))).toBe("-5.5 spread");
        expect(legBet(teamLeg({ market: "team_reb", line: 44.5, side: "under" }))).toBe("Under 44.5 team rebounds");
    });
});

describe("legOutcome", () => {
    it("says how a graded leg went", () => {
        expect(legOutcome(playerLeg())).toBeNull();   // not played yet
        expect(legOutcome(playerLeg({ status: "hit", value: 31 }))).toBe("had 31");
        expect(legOutcome(teamLeg({ status: "hit", value: 8, score: { team: 118, opponent: 110 } }))).toBe("won 118-110");
        expect(legOutcome(teamLeg({ market: "spread", line: -10.5, status: "miss", value: 8, score: { team: 118, opponent: 110 } }))).toBe("won 118-110 (+8)");
    });
});
