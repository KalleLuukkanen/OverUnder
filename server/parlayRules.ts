// how saved bets are graded and which legs can go together, with no database:
// the parlay repository loads the rows and uses these, and the tests check them on rows made by hand

import { isHit, MARKETS, type Market, type TeamGameRow } from "./teamMarkets.js";

type Side = "over" | "under";

// leg result: pending = game not played yet, no_game = player had no game scheduled when added,
// void = game played but the player didn't play, push = exactly on the line
type LegStatus = "pending" | "no_game" | "hit" | "miss" | "push" | "void";

// a player's box score line, the stats a prop can be on
type BoxScore = {
    pts: number, reb: number, ast: number, stl: number, blk: number, tov: number,
    fgm: number, fga: number, fg3m: number, fg3a: number, ftm: number, fta: number,
};

// a player prop with its game and the player's box score in it (stats null = no box score line: didn't play)
type PlayerLegRow = {
    game_id: string | null;
    home_score: number | null;   // null = not played yet
    stat: string;
    line: number;
    side: Side;
} & { [K in keyof BoxScore]: number | null };

// a team bet with its game's score and the team box score values it may need
type TeamLegRow = {
    game_id: string | null;
    home_score: number | null;
    away_score: number | null;
    team_id: number;
    home_team_id: number;
    market: string;
    line: number;
    side: Side;
    team_fg3m: number | null;
    team_reb: number | null;
    h1_total: number | null;
};

type Graded = { status: LegStatus, value: number | null };

// a stat's value from a box score row, combos added up like in the hit rate api
const statValue = (stat: string, row: BoxScore) => {
    switch (stat) {
        case "pra": return row.pts + row.reb + row.ast;
        case "pr": return row.pts + row.reb;
        case "pa": return row.pts + row.ast;
        case "ra": return row.reb + row.ast;
        case "stocks": return row.stl + row.blk;
        default: return row[stat as keyof BoxScore];
    }
};

// grades a player prop from its game's box score row
const gradeLeg = (leg: PlayerLegRow): Graded => {
    if (!leg.game_id) return { status: "no_game", value: null };
    if (leg.home_score === null) return { status: "pending", value: null };
    if (leg.pts === null) return { status: "void", value: null };
    const value = statValue(leg.stat, leg as unknown as BoxScore);
    if (value === leg.line) return { status: "push", value };
    const over = value > leg.line;
    return { status: (leg.side === "over") === over ? "hit" : "miss", value };
};

// grades a team bet from its game's score and team box scores
// a spread or total exactly on the line is a push; a missing team box score keeps the leg pending
const gradeTeamLeg = (leg: TeamLegRow): Graded => {
    if (!leg.game_id) return { status: "no_game", value: null };
    if (leg.home_score === null || leg.away_score === null) return { status: "pending", value: null };
    const market = leg.market as Market;
    const isHome = leg.team_id === leg.home_team_id;
    const row = {
        team_score: isHome ? leg.home_score : leg.away_score,
        opp_score: isHome ? leg.away_score : leg.home_score,
        team_fg3m: leg.team_fg3m,
        team_reb: leg.team_reb,
        h1_total: leg.h1_total,
    } as TeamGameRow;
    const value = MARKETS[market].value(row);
    if (value === null) return { status: "pending", value: null };
    if (market === "spread" ? value + leg.line === 0 : market !== "win" && value === leg.line) return { status: "push", value };
    return { status: isHit(market, value, leg.line, leg.side) ? "hit" : "miss", value };
};

// parlay result from its legs: any miss loses it, it's won when every leg is settled and one hit
// (void and push legs drop out of the parlay like at a bookmaker)
const gradeParlay = (statuses: LegStatus[]) => {
    if (statuses.length === 0) return "empty";
    if (statuses.includes("miss")) return "lost";
    if (statuses.some((s) => s === "pending" || s === "no_game")) return "pending";
    return statuses.includes("hit") ? "won" : "void";
};

// a leg as the parlay rules see it: the game and either the player's stat or the team's bet
type RuleLeg = {
    game_id: string;
    home_team_id: number;
    away_team_id: number;
    player_id: number | null;
    stat: string | null;
    team_id: number | null;
    market: string | null;
};

// parlay rules like at bookmakers: legs on the same outcome of one game can't be combined,
// since they either contradict each other (over and under) or depend on each other (moneyline and spread)
// a leg's key and the reason it's blocked: two legs with the same key don't go in the same parlay
const ruleOf = (leg: RuleLeg) => {
    const game = leg.game_id;
    if (leg.player_id !== null) {
        return { key: `player:${game}:${leg.player_id}:${leg.stat}`, reason: "This player already has a prop on that stat for the same game in this parlay" };
    }
    const other = leg.team_id === leg.home_team_id ? leg.away_team_id : leg.home_team_id;
    switch (leg.market) {
        case "win":
        case "spread":
            return { key: `result:${game}`, reason: "A parlay can have only one moneyline or spread bet per game (on either team)" };
        case "total":
            return { key: `total:${game}`, reason: "This game's total is already in this parlay" };
        case "h1_total":
            return { key: `h1_total:${game}`, reason: "This game's 1st half total is already in this parlay" };
        // a team's points and its opponent's 'opponent points' are the same number
        case "team_pts":
            return { key: `points:${game}:${leg.team_id}`, reason: "This team's points in that game are already in this parlay" };
        case "opp_pts":
            return { key: `points:${game}:${other}`, reason: "This team's points in that game are already in this parlay" };
        default:
            return { key: `${leg.market}:${game}:${leg.team_id}`, reason: "This team already has that bet for the same game in this parlay" };
    }
};

export {
    type LegStatus,
    type PlayerLegRow,
    type TeamLegRow,
    type RuleLeg,
    statValue,
    gradeLeg,
    gradeTeamLeg,
    gradeParlay,
    ruleOf,
};
