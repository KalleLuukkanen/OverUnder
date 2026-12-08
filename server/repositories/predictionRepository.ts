import postgres from "postgres";
import { Scorer, type Score } from "../calibration.js";

const sql = postgres();

// the live track record is graded again at most this often: thousands of rows, and new results come once a day
const CACHE_MS = 10 * 60 * 1000;

type Group = { key: string, model: Score, blend: Score };

type LiveReport = {
    model: string;
    compare_to: string;
    first_game: string | null;     // the first logged game's date, null before anything was logged
    last_graded: string | null;    // the newest graded game's date
    pending: number;               // logged predictions whose game isn't played yet
    total: Group;
    groups: Group[];
};

const cache = new Map<string, { at: number, report: LiveReport }>();

// the model's logged predictions (ml-service/ml/log.py) graded from the box scores, the model and blend-v1
// scored on the very same bets; a player who didn't play (no minutes) is left out like a DNP leg
const getLiveReport = async (model: string): Promise<LiveReport> => {
    const cached = cache.get(model);
    if (cached && Date.now() - cached.at < CACHE_MS) return cached.report;

    // the stat's value: combos added up like the hit rate api, the rest read by the stat's column name
    const graded = await sql`
        SELECT mp.stat, mp.line::float8 AS line, mp.model_chance::float8 AS model_chance, mp.blend_chance::float8 AS blend_chance,
            g.game_date::text AS day,
            CASE mp.stat
                WHEN 'pra' THEN pg.pts + pg.reb + pg.ast
                WHEN 'pr' THEN pg.pts + pg.reb
                WHEN 'pa' THEN pg.pts + pg.ast
                WHEN 'ra' THEN pg.reb + pg.ast
                WHEN 'stocks' THEN pg.stl + pg.blk
                ELSE (to_jsonb(pg) ->> mp.stat)::int
            END AS value
        FROM model_prediction mp
        JOIN nba_game g ON g.id = mp.game_id
        JOIN nba_player_game pg ON pg.game_id = mp.game_id AND pg.player_id = mp.player_id AND pg.minutes > 0
        WHERE mp.model = ${model} AND g.home_score IS NOT NULL AND mp.blend_chance IS NOT NULL;
    `;
    const [counts] = await sql`
        SELECT min(g.game_date)::text AS first_game, count(*) FILTER (WHERE g.home_score IS NULL)::int AS pending
        FROM model_prediction mp
        JOIN nba_game g ON g.id = mp.game_id
        WHERE mp.model = ${model};
    `;

    // one pair of scorers per stat and one for all of them, every bet added to both
    const total = { model: new Scorer(), blend: new Scorer() };
    const byStat = new Map<string, typeof total>();
    let lastGraded: string | null = null;
    for (const r of graded) {
        const hit = (r.value as number) > (r.line as number);   // lines are x.5, no pushes
        const pair = byStat.get(r.stat) ?? { model: new Scorer(), blend: new Scorer() };
        byStat.set(r.stat, pair);
        for (const p of [pair, total]) {
            p.model.add(r.model_chance, hit);
            p.blend.add(r.blend_chance, hit);
        }
        if (!lastGraded || r.day > lastGraded) lastGraded = r.day;
    }

    const report: LiveReport = {
        model,
        compare_to: "blend-v1",
        first_game: counts.first_game,
        last_graded: lastGraded,
        pending: counts.pending,
        total: { key: "player", model: total.model.score(), blend: total.blend.score() },
        groups: [...byStat].map(([key, p]) => ({ key, model: p.model.score(), blend: p.blend.score() })),
    };
    cache.set(model, { at: Date.now(), report });
    return report;
};

export {
    getLiveReport,
};
