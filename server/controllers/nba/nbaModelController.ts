import { Request, Response } from "express";

// the ml-api service (ml-service/ml/api.py), only reachable inside the compose network
const ML_API_URL = process.env.ML_API_URL ?? "http://ml-api:8001";

// the model answers in milliseconds, its features are built in the background
const TIMEOUT_MS = 5000;

// the model's chance of a prop in the player's next game, body: { stat: 'pts', line: 24.5 }
// passed on to the ml-api service; its 404s (no model for the stat, no upcoming game) come back as they are
const getModelChance = async (req: Request, res: Response) => {
    const player_id = Number(req.params.playerId);
    if (!Number.isInteger(player_id)) {
        return res.status(400).json({ error: "Missing or invalid player id" });
    }
    const { stat, line } = req.body ?? {};
    if (typeof stat !== "string" || !/^[a-z0-9]+$/.test(stat)) {
        return res.status(400).json({ error: "Missing or invalid stat" });
    }
    if (typeof line !== "number" || !Number.isFinite(line) || line < 0) {
        return res.status(400).json({ error: "Missing or invalid line" });
    }

    const params = new URLSearchParams({ stat, line: String(line) });
    let response: globalThis.Response;
    try {
        response = await fetch(`${ML_API_URL}/players/${player_id}/chance?${params}`, { signal: AbortSignal.timeout(TIMEOUT_MS) });
    } catch {
        // the service is down or still starting
        return res.status(503).json({ error: "The model is not available right now" });
    }
    const data = await response.json().catch(() => null);
    if (response.status === 404) {
        // FastAPI puts the message in { detail }, the app's errors are { error }
        return res.status(404).json({ error: data?.detail ?? "No model chance for this prop" });
    }
    if (response.status === 503) {
        return res.status(503).json({ error: "The model is still starting, try again in a moment" });
    }
    if (!response.ok || !data) {
        return res.status(502).json({ error: "The model couldn't answer, please try again" });
    }
    return res.status(200).json(data);
};

export {
    getModelChance,
};
