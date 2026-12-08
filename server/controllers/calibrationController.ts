import { Request, Response } from "express";
import * as calibrationRepository from "../repositories/calibrationRepository.js";
import * as parlayRepository from "../repositories/parlayRepository.js";
import * as predictionRepository from "../repositories/predictionRepository.js";
import { MODEL_INFO } from "../estimate.js";

// the live ML model: its comparison report (ml-service/ml/evaluate.py) and its logged predictions
// are under this name (ml-service/ml/train.py MODEL_NAME)
const ML_MODEL = "lgbm-v2";

// how accurate the estimated chances are: the newest backtest on past seasons, the ML model against it,
// the model's live track record (its logged predictions, graded), and the real parlay legs (every member's, and the user's own when signed in). Open to everyone, the legs only as totals
const getCalibration = async (req: Request, res: Response) => {
    const userId = (req as Request & { userId?: string }).userId;
    const [backtest, model, live, legs] = await Promise.all([
        calibrationRepository.getLatestBacktest(MODEL_INFO.name),
        calibrationRepository.getLatestBacktest(ML_MODEL),
        predictionRepository.getLiveReport(ML_MODEL),
        parlayRepository.getLegsCalibration(userId),
    ]);
    return res.json({ backtest, model, live, legs });
};

export {
    getCalibration,
};
