import { Request, Response } from "express";
import * as calibrationRepository from "../repositories/calibrationRepository.js";
import * as parlayRepository from "../repositories/parlayRepository.js";
import { MODEL_INFO } from "../estimate.js";

// the ML model's comparison report (ml-service/ml/evaluate.py saves it under this name)
const ML_MODEL = "lgbm-v1";

// how accurate the estimated chances are: the newest backtest on past seasons, the ML model against it,
// and the real parlay legs (every member's, and the user's own when signed in). Open to everyone, the legs only as totals
const getCalibration = async (req: Request, res: Response) => {
    const userId = (req as Request & { userId?: string }).userId;
    const [backtest, model, legs] = await Promise.all([
        calibrationRepository.getLatestBacktest(MODEL_INFO.name),
        calibrationRepository.getLatestBacktest(ML_MODEL),
        parlayRepository.getLegsCalibration(userId),
    ]);
    return res.json({ backtest, model, legs });
};

export {
    getCalibration,
};
