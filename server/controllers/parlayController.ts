import { Request, Response, NextFunction } from "express";
import * as parlayRepository from "../repositories/parlayRepository.js";
import { isStat } from "../repositories/nba/nbaPlayerGamesRepository.js";
import { isMarket, MARKETS, type Market } from "../repositories/nba/nbaTeamPropsRepository.js";
import { parseOut } from "../mlClient.js";

const MAX_PARLAYS = 100;
const MAX_LEGS = 15;
const MAX_NAME = 60;

// signed in user's id, set by the session middleware in app.ts
const userIdOf = (req: Request) => (req as Request & { userId?: string }).userId as string;

// parlays are a member feature: every /api/parlays route needs a session
const requireUser = (req: Request, res: Response, next: NextFunction) => {
    if (!(req as Request & { userId?: string }).userId) {
        return res.status(401).json({ error: "Sign in to use parlays" });
    }
    return next();
};

// name: 1-60 characters after trimming, returns the trimmed name or null if invalid
const readName = (value: unknown) => {
    if (typeof value !== "string") return null;
    const name = value.trim();
    return name.length >= 1 && name.length <= MAX_NAME ? name : null;
};

// odds: decimal odds 1.01-10000, null/"" = no odds, returns undefined if invalid
const readOdds = (value: unknown): number | null | undefined => {
    if (value === null || value === "") return null;
    if (typeof value !== "number" || !Number.isFinite(value) || value < 1.01 || value > 10000) return undefined;
    return Math.round(value * 100) / 100;
};

// parlay id from the url, checked to belong to the user, with its kind (parlay / single)
// sends the error and returns null otherwise
const ownedParlay = async (req: Request, res: Response) => {
    const parlay_id = Number(req.params.parlayId);
    if (!Number.isInteger(parlay_id)) {
        res.status(400).json({ error: "Invalid parlay id" });
        return null;
    }
    // another user's parlay looks the same as a missing one
    const kind = await parlayRepository.ownedKind(parlay_id, userIdOf(req));
    if (!kind) {
        res.status(404).json({ error: "Parlay not found" });
        return null;
    }
    return { parlay_id, kind };
};

// the id only, for the routes that treat both kinds the same
const ownedParlayId = async (req: Request, res: Response) => (await ownedParlay(req, res))?.parlay_id ?? null;

// a new leg from a request body: a player prop { player_id, stat, line, side, odds?, out?, back? }
// or a team bet { team_id, market, line?, side?, odds? }; the checked leg, or the reason it's invalid
const readLeg = async (body: Record<string, unknown>): Promise<{ leg: parlayRepository.NewSingleLeg } | { error: string }> => {
    const isTeam = body.team_id !== undefined;

    if (isTeam) {
        if (!Number.isInteger(body.team_id) || !(await parlayRepository.teamExists(body.team_id as number))) {
            return { error: "Missing or invalid team" };
        }
        if (typeof body.market !== "string" || !isMarket(body.market)) {
            return { error: "Invalid bet" };
        }
    } else {
        if (!Number.isInteger(body.player_id) || !(await parlayRepository.playerExists(body.player_id as number))) {
            return { error: "Missing or invalid player" };
        }
        if (typeof body.stat !== "string" || !isStat(body.stat)) {
            return { error: "Invalid stat" };
        }
    }

    // win has no line or side, spread has a line (can be negative) but no side
    const rules = isTeam ? MARKETS[body.market as keyof typeof MARKETS] : { line: true, side: true };
    const line = rules.line ? body.line : 0;
    const minLine = isTeam && body.market === "spread" ? -999 : 0;
    if (typeof line !== "number" || !Number.isFinite(line) || line < minLine || line > 999) {
        return { error: "Missing or invalid line" };
    }
    const side = rules.side ? body.side : "over";
    if (side !== "over" && side !== "under") {
        return { error: "Invalid side, expected 'over' or 'under'" };
    }
    const odds = readOdds(body.odds ?? null);
    if (odds === undefined) {
        return { error: "Invalid odds, expected decimal odds like 1.85" };
    }
    if (isTeam) {
        return { leg: { kind: "team", team_id: body.team_id as number, market: body.market as Market, line, side, odds } };
    }
    // a player prop's who's-out from the prop checker (teammates the user marked out), for the model's chance
    const out = parseOut(body.out);
    const back = parseOut(body.back);
    if (out === null || back === null) {
        return { error: "Invalid list of players out or back" };
    }
    return { leg: { kind: "player", player_id: body.player_id as number, stat: body.stat as string, line, side, odds, lineup: { out, back } } };
};

// all of the user's parlays with legs, results and hit rates
const getParlays = async (req: Request, res: Response) => {
    const parlays = await parlayRepository.getParlays(userIdOf(req));
    return res.status(200).json(parlays);
};

// a new single bet: the bet row and its one leg in one step, body = the leg (see readLeg)
// it's named "Single", the page shows the bet itself as its title
const createSingle = async (req: Request, res: Response) => {
    const read = await readLeg(req.body ?? {});
    if ("error" in read) {
        return res.status(400).json({ error: read.error });
    }
    if (await parlayRepository.countParlays(userIdOf(req)) >= MAX_PARLAYS) {
        return res.status(400).json({ error: `You can have at most ${MAX_PARLAYS} saved bets` });
    }
    const result = await parlayRepository.createSingle(userIdOf(req), "Single", read.leg);
    if ("error" in result) {
        return res.status(400).json({ error: result.error });
    }
    return res.status(201).json({ id: result.id });
};

// new empty parlay, body: { name, odds? }
const createParlay = async (req: Request, res: Response) => {
    const name = readName(req.body?.name);
    if (!name) {
        return res.status(400).json({ error: `Name must be 1-${MAX_NAME} characters` });
    }
    const odds = readOdds(req.body?.odds ?? null);
    if (odds === undefined) {
        return res.status(400).json({ error: "Invalid odds, expected decimal odds like 6.50" });
    }
    if (await parlayRepository.countParlays(userIdOf(req)) >= MAX_PARLAYS) {
        return res.status(400).json({ error: `You can have at most ${MAX_PARLAYS} parlays` });
    }
    const id = await parlayRepository.createParlay(userIdOf(req), name, odds);
    return res.status(201).json({ id });
};

// rename and/or set the odds, body: { name?, odds? } (odds null removes them)
const updateParlay = async (req: Request, res: Response) => {
    const parlay_id = await ownedParlayId(req, res);
    if (parlay_id === null) return;
    let name: string | undefined;
    if (req.body?.name !== undefined) {
        const valid = readName(req.body.name);
        if (!valid) {
            return res.status(400).json({ error: `Name must be 1-${MAX_NAME} characters` });
        }
        name = valid;
    }
    let odds: number | null | undefined;
    if (req.body && "odds" in req.body) {
        odds = readOdds(req.body.odds);
        if (odds === undefined) {
            return res.status(400).json({ error: "Invalid odds, expected decimal odds like 6.50" });
        }
    }
    await parlayRepository.updateParlay(parlay_id, name, odds);
    return res.status(204).end();
};

const deleteParlay = async (req: Request, res: Response) => {
    const parlay_id = await ownedParlayId(req, res);
    if (parlay_id === null) return;
    await parlayRepository.deleteParlay(parlay_id);
    return res.status(204).end();
};

// add a player prop or a team bet (see readLeg), tied to the player's / team's next game
// legs that clash with one already in the parlay are refused, and a single has just its one leg
const addLeg = async (req: Request, res: Response) => {
    const owned = await ownedParlay(req, res);
    if (owned === null) return;
    if (owned.kind === "single") {
        return res.status(400).json({ error: "A single bet has just one leg, add this to a parlay instead" });
    }
    const read = await readLeg(req.body ?? {});
    if ("error" in read) {
        return res.status(400).json({ error: read.error });
    }
    if (await parlayRepository.countLegs(owned.parlay_id) >= MAX_LEGS) {
        return res.status(400).json({ error: `A parlay can have at most ${MAX_LEGS} legs` });
    }

    const leg = read.leg;
    const result = leg.kind === "team" ?
        await parlayRepository.addTeamLeg(owned.parlay_id, leg.team_id, leg.market, leg.line, leg.side, leg.odds) :
        await parlayRepository.addLeg(owned.parlay_id, leg.player_id, leg.stat, leg.line, leg.side, leg.odds, leg.lineup);
    if ("error" in result) {
        return res.status(400).json({ error: result.error });
    }
    return res.status(201).json({ id: result.id });
};

// a single's leg goes with the single: deleting the single itself removes it
const deleteLeg = async (req: Request, res: Response) => {
    const owned = await ownedParlay(req, res);
    if (owned === null) return;
    if (owned.kind === "single") {
        return res.status(400).json({ error: "Delete the single bet instead" });
    }
    const parlay_id = owned.parlay_id;
    const leg_id = Number(req.params.legId);
    if (!Number.isInteger(leg_id) || !(await parlayRepository.deleteLeg(parlay_id, leg_id))) {
        return res.status(404).json({ error: "Leg not found" });
    }
    return res.status(204).end();
};

export {
    requireUser,
    getParlays,
    createParlay,
    createSingle,
    updateParlay,
    deleteParlay,
    addLeg,
    deleteLeg,
};
