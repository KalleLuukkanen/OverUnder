// made-up parlay legs for the tests: a pending player prop or team bet, changed where a test needs it
import type { NbaRotationMate, Parlay, ParlayPlayerLeg, ParlayTeamLeg } from "../types/nba";

const base = {
    id: 1,
    parlay_id: 1,
    line: 25.5,
    side: "over" as const,
    odds: null,
    game: { id: "0022600353", game_date: "2026-12-13", start_time: null, is_home: true, opponent: "LAC", opponent_id: 1610612746 },
    status: "pending" as const,
    value: null,
    hit_rates: { last5: null, last10: null, season: null, opponent: null },
    estimate: { chance: 0.6, parts: [] },
    model: null,
};

// Anthony Edwards over 25.5 points, hit rates say 60%, no model chance
export const playerLeg = (changes: Partial<ParlayPlayerLeg> = {}): ParlayPlayerLeg => ({
    ...base, kind: "player", player_id: 1630162, player_name: "Anthony Edwards", stat: "pts", minutes: null, ...changes,
});

// a Lakers bet, moneyline unless changed
export const teamLeg = (changes: Partial<ParlayTeamLeg> = {}): ParlayTeamLeg => ({
    ...base, kind: "team", team_id: 1610612747, team: "LAL", team_name: "Los Angeles Lakers", market: "win", line: 0, score: null, ...changes,
});

// a saved bet with the given legs
export const parlay = (changes: Partial<Parlay> = {}): Parlay => ({
    id: 1, kind: "parlay", name: "Parlay 9.12.", odds: null, created_at: "2026-12-09T12:00:00Z", status: "pending", legs: [], ...changes,
});

// a rotation teammate in the who's-out toggle, playing unless changed
export const mate = (player_id: number, name: string, changes: Partial<NbaRotationMate> = {}): NbaRotationMate => ({
    player_id, name, minutes: 30, pts: 15, out: false, out_default: false, long_out: false, games_out: 0,
    back: false, back_default: false, ...changes,
});
