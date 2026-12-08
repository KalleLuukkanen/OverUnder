// talks to the ml-api service (ml-service/ml/api.py), only reachable inside the compose network
// used by the prop checker's model card and when a player prop is added to a parlay

const ML_API_URL = process.env.ML_API_URL ?? "http://ml-api:8001";

// what the model says about a prop in the player's next game
type ModelChance = {
    model: string;          // 'lgbm-v1'
    player_id: number;
    stat: string;
    line: number;
    mean: number;           // the number it expects, e.g. 23.1
    over: number;           // 0-1
    under: number;          // 0-1
    push: number;           // 0-1, only a whole line can push
    game: { game_id: string, game_date: string, opponent_id: number, is_home: boolean };
    custom: boolean;        // true = uses the who's-out given (out / back), false = the model's own guess
    can_mark_back: boolean; // the model knows about teammates back from a long absence
    // the player's rotation teammates for the who's-out toggle, most minutes first, long-term absentees last
    teammates: {
        player_id: number, name: string, minutes: number, pts: number,
        out: boolean, out_default: boolean,     // counted out in this answer / by the model's guess
        long_out: boolean, games_out: number,   // out 10+ team games / how many in a row
        back: boolean, back_default: boolean,   // back from a long absence and playing in this answer / by the guess
    }[];
};

// the most teammates that can be marked out (a rotation is about 8-10 players)
const MAX_OUT = 20;

// a who's-out (or who's-back) list from a request body: undefined = not given (the model's own guess),
// null = invalid, otherwise the player ids (empty = everyone plays)
const parseOut = (value: unknown): number[] | undefined | null => {
    if (value === undefined) return undefined;
    if (!Array.isArray(value) || value.length > MAX_OUT) return null;
    return value.every((id) => Number.isInteger(id) && id > 0) ? value as number[] : null;
};

// ok = the model's answer; otherwise the status to send on and a message for the user
type ModelAnswer = { ok: true, data: ModelChance } | { ok: false, status: number, error: string };

// the model's chance of the prop in the player's next game
// out = the teammates the user says are out; without it the model guesses (who missed the latest game is out)
// back = long-term absentees the user says play again
// never throws: a model that's down or slow is an answer too (503), the app works without it
const getModelChance = async (
    player_id: number, stat: string, line: number,
    { timeoutMs = 5000, out, back }: { timeoutMs?: number, out?: number[], back?: number[] } = {},
): Promise<ModelAnswer> => {
    const params = new URLSearchParams({ stat, line: String(line) });
    if (out) params.set("out", out.join(","));  // an empty list = "out=" = everyone plays
    if (back) params.set("back", back.join(","));
    let response: Response;
    try {
        response = await fetch(`${ML_API_URL}/players/${player_id}/chance?${params}`, { signal: AbortSignal.timeout(timeoutMs) });
    } catch {
        // the service is down, starting or too slow
        return { ok: false, status: 503, error: "The model is not available right now" };
    }
    const data = await response.json().catch(() => null);
    if (response.status === 404) {
        // FastAPI puts the message in { detail }: no model for the stat, no upcoming game, too few games
        return { ok: false, status: 404, error: data?.detail ?? "No model chance for this prop" };
    }
    if (response.status === 503) {
        // still starting, or paused because the box scores are behind: the service says which
        return { ok: false, status: 503, error: data?.detail ?? "The model is not available right now" };
    }
    if (!response.ok || !data) {
        return { ok: false, status: 502, error: "The model couldn't answer, please try again" };
    }
    return { ok: true, data: data as ModelChance };
};

export {
    type ModelChance,
    getModelChance,
    parseOut,
};
