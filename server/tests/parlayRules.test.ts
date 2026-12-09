// how saved bets are graded from the box scores, and which legs can't go in the same parlay
import { describe, expect, it } from "vitest";
import { gradeLeg, gradeParlay, gradeTeamLeg, ruleOf, statValue, type PlayerLegRow, type RuleLeg, type TeamLegRow } from "../parlayRules.js";

// a played game's box score line: 30 pts, 10 reb, 5 ast, 2 stl, 1 blk
const BOX = { pts: 30, reb: 10, ast: 5, stl: 2, blk: 1, tov: 3, fgm: 11, fga: 20, fg3m: 3, fg3a: 8, ftm: 5, fta: 6 };
const NO_BOX = Object.fromEntries(Object.keys(BOX).map((k) => [k, null])) as { [K in keyof typeof BOX]: null };

// a player prop in a played game, over 25.5 points unless told otherwise
const prop = (changes: Partial<PlayerLegRow> = {}): PlayerLegRow =>
    ({ game_id: "0022600353", home_score: 110, stat: "pts", line: 25.5, side: "over", ...BOX, ...changes });

// a team bet in a played game: team 1 at home won 112-105, 3PM 14, REB 45, 1st half 110 in all
const teamBet = (changes: Partial<TeamLegRow> = {}): TeamLegRow => ({
    game_id: "0022600353", home_score: 112, away_score: 105, team_id: 1, home_team_id: 1,
    market: "win", line: 0, side: "over", team_fg3m: 14, team_reb: 45, h1_total: 110, ...changes,
});

describe("statValue", () => {
    it("adds up the combos", () => {
        expect(["pts", "pra", "pr", "pa", "ra", "stocks"].map((s) => statValue(s, BOX))).toEqual([30, 45, 40, 35, 15, 3]);
    });
});

describe("gradeLeg (player props)", () => {
    it("hits and misses by the side", () => {
        expect(gradeLeg(prop())).toEqual({ status: "hit", value: 30 });
        expect(gradeLeg(prop({ side: "under" }))).toEqual({ status: "miss", value: 30 });
        expect(gradeLeg(prop({ stat: "pra", line: 45.5 }))).toEqual({ status: "miss", value: 45 });
    });

    it("pushes exactly on a whole line", () => {
        expect(gradeLeg(prop({ line: 30 }))).toEqual({ status: "push", value: 30 });
    });

    it("waits for the game, and voids a player who didn't play", () => {
        expect(gradeLeg(prop({ home_score: null, ...NO_BOX })).status).toBe("pending");
        expect(gradeLeg(prop({ game_id: null, home_score: null, ...NO_BOX })).status).toBe("no_game");
        expect(gradeLeg(prop({ ...NO_BOX })).status).toBe("void");   // game played, no box score line: DNP
    });
});

describe("gradeTeamLeg (team bets)", () => {
    it("grades the moneyline from the team's side", () => {
        expect(gradeTeamLeg(teamBet())).toEqual({ status: "hit", value: 7 });
        // the away team of the same game lost by 7
        expect(gradeTeamLeg(teamBet({ team_id: 2 }))).toEqual({ status: "miss", value: -7 });
    });

    it("adds the spread to the margin, and pushes when they cancel out", () => {
        expect(gradeTeamLeg(teamBet({ market: "spread", line: -6.5 })).status).toBe("hit");    // won by 7
        expect(gradeTeamLeg(teamBet({ market: "spread", line: -7.5 })).status).toBe("miss");
        expect(gradeTeamLeg(teamBet({ market: "spread", line: -7 })).status).toBe("push");
        expect(gradeTeamLeg(teamBet({ team_id: 2, market: "spread", line: 7.5 })).status).toBe("hit");   // lost by 7, +7.5
    });

    it("grades totals over / under, and pushes on the line", () => {
        expect(gradeTeamLeg(teamBet({ market: "total", line: 215.5 }))).toEqual({ status: "hit", value: 217 });
        expect(gradeTeamLeg(teamBet({ market: "total", line: 215.5, side: "under" })).status).toBe("miss");
        expect(gradeTeamLeg(teamBet({ market: "total", line: 217 })).status).toBe("push");
        expect(gradeTeamLeg(teamBet({ market: "opp_pts", line: 104.5 }))).toEqual({ status: "hit", value: 105 });
    });

    it("stays pending while the team box score it needs is missing", () => {
        expect(gradeTeamLeg(teamBet({ market: "team_fg3m", line: 12.5, team_fg3m: null })).status).toBe("pending");
        expect(gradeTeamLeg(teamBet({ market: "team_fg3m", line: 12.5 }))).toEqual({ status: "hit", value: 14 });
    });
});

describe("gradeParlay", () => {
    it("is lost by any miss, even with legs still to play", () => {
        expect(gradeParlay(["hit", "miss", "pending"])).toBe("lost");
    });

    it("is won only when every leg is settled", () => {
        expect(gradeParlay(["hit", "pending"])).toBe("pending");
        expect(gradeParlay(["hit", "no_game"])).toBe("pending");
        expect(gradeParlay(["hit", "hit"])).toBe("won");
    });

    it("drops pushes and DNPs like a bookmaker", () => {
        expect(gradeParlay(["hit", "push", "void"])).toBe("won");
        expect(gradeParlay(["push", "void"])).toBe("void");
        expect(gradeParlay([])).toBe("empty");
    });
});

describe("ruleOf (legs that can't go together)", () => {
    const game = { game_id: "0022600353", home_team_id: 1, away_team_id: 2 };
    const player = (player_id: number, stat: string): RuleLeg => ({ ...game, player_id, stat, team_id: null, market: null });
    const team = (team_id: number, market: string): RuleLeg => ({ ...game, player_id: null, stat: null, team_id, market });
    const clash = (a: RuleLeg, b: RuleLeg) => ruleOf(a).key === ruleOf(b).key;

    it("allows one prop per player stat per game", () => {
        expect(clash(player(10, "pts"), player(10, "pts"))).toBe(true);
        expect(clash(player(10, "pts"), player(10, "reb"))).toBe(false);
        expect(clash(player(10, "pts"), player(11, "pts"))).toBe(false);
        expect(clash(player(10, "pts"), { ...player(10, "pts"), game_id: "0022600366" })).toBe(false);   // another game
    });

    it("allows one moneyline or spread per game, on either team", () => {
        expect(clash(team(1, "win"), team(1, "spread"))).toBe(true);
        expect(clash(team(1, "win"), team(2, "win"))).toBe(true);
        expect(clash(team(1, "spread"), team(2, "spread"))).toBe(true);
        expect(ruleOf(team(1, "win")).reason).toMatch(/one moneyline or spread/);
    });

    it("treats a team's points and the opponent's 'opponent points' as the same number", () => {
        expect(clash(team(1, "team_pts"), team(2, "opp_pts"))).toBe(true);
        expect(clash(team(1, "team_pts"), team(1, "opp_pts"))).toBe(false);
    });

    it("allows one game total, and team stats per team", () => {
        expect(clash(team(1, "total"), team(2, "total"))).toBe(true);
        expect(clash(team(1, "total"), team(1, "h1_total"))).toBe(false);
        expect(clash(team(1, "team_reb"), team(2, "team_reb"))).toBe(false);
        expect(clash(team(1, "team_reb"), team(1, "team_reb"))).toBe(true);
    });
});
