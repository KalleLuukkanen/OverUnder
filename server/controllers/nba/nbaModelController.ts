import { Request, Response } from "express";
import { getModelChance as askModel, parseOut } from "../../mlClient.js";

// the model's chance of a prop in the player's next game, body: { stat: 'pts', line: 24.5, out?: [1629029] }
// out = teammates the user marks out (optional, [] = everyone plays), back?: long-term absentees marked playing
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

    const out = parseOut(req.body.out);
    const back = parseOut(req.body.back);
    if (out === null || back === null) {
        return res.status(400).json({ error: "Invalid list of players out or back" });
    }

    const answer = await askModel(player_id, stat, line, { out, back });
    if (!answer.ok) {
        return res.status(answer.status).json({ error: answer.error });
    }
    return res.status(200).json(answer.data);
};

export {
    getModelChance,
};
