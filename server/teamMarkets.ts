// the team bets (moneyline, spread, totals, ...) and how a played game grades them
// no database here: the team props repository, the parlay rules and the backtest all use it

type Side = "over" | "under";

// one played game of a team with the values the team bets are checked against
type TeamGameRow = {
    game_id: string;
    game_date: Date;
    season: string;
    overtime_periods: number | null;
    is_home: boolean;
    opponent: string;
    team_score: number;
    opp_score: number;
    team_fg3m: number | null;   // from the team box score, null if it's missing
    team_reb: number | null;
    h1_total: number | null;    // both teams' 1st and 2nd quarter points
};

// team bets: the game's value for the bet and whether it uses a line and over / under
// win = moneyline (no line), spread = the team's line added to its margin (e.g. -5.5 = win by 6+)
const MARKETS = {
    win: { value: (g: TeamGameRow) => g.team_score - g.opp_score, line: false, side: false },
    spread: { value: (g: TeamGameRow) => g.team_score - g.opp_score, line: true, side: false },
    team_pts: { value: (g: TeamGameRow) => g.team_score, line: true, side: true },
    opp_pts: { value: (g: TeamGameRow) => g.opp_score, line: true, side: true },
    total: { value: (g: TeamGameRow) => g.team_score + g.opp_score, line: true, side: true },
    h1_total: { value: (g: TeamGameRow) => g.h1_total, line: true, side: true },
    team_fg3m: { value: (g: TeamGameRow) => g.team_fg3m, line: true, side: true },
    team_reb: { value: (g: TeamGameRow) => g.team_reb, line: true, side: true },
} as const;

type Market = keyof typeof MARKETS;

const isMarket = (market: string): market is Market => market in MARKETS;

// did the bet win with this value: win = won the game, spread = margin + line above 0,
// the rest over / under the line (exactly on the line, a push, counts as a miss)
const isHit = (market: Market, value: number, line: number, side: Side) => {
    if (market === "win") return value > 0;
    if (market === "spread") return value + line > 0;
    return side === "over" ? value > line : value < line;
};

export {
    type Market,
    type TeamGameRow,
    MARKETS,
    isMarket,
    isHit,
};
