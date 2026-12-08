import postgres from "postgres";

const sql = postgres();

// the newest backtest report of the given estimator, null if it hasn't been run
// 'blend-v1' = scripts/backtestEstimate.ts, 'lgbm-v1' = ml-service's ml.evaluate (the model against blend-v1)
const getLatestBacktest = async (model: string) => {
    const result = await sql`
        SELECT report, created_at
        FROM estimate_backtest
        WHERE model = ${model}
        ORDER BY created_at DESC
        LIMIT 1;
    `;
    if (result.length === 0) return null;
    return { ...result[0].report, created_at: result[0].created_at as Date };
};

export {
    getLatestBacktest,
};
