import type { NbaModelChance, NbaSide, NbaStat } from "../../../types/nba";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getModelChance } from "../../../api/nba/nbaPlayerGamesApi";
import { ApiError } from "../../../api/apiClient";
import { STATS } from "./hitRateStats";

const percent = (chance: number) => `${(chance * 100).toFixed(1)}%`;

// the ML model's chance of the checked prop in the player's next game, next to the hit rate
// opponent = the next game's opponent from the checker, shown when it's the same game the model used
// onlyGame = a game page's game: the model only predicts the player's next game, so another game gets a note instead
function ModelChance({ player_id, stat, line, side, opponent, onlyGame }: {
    player_id: number,
    stat: NbaStat,
    line: number,
    side: NbaSide,
    opponent: { game_id: string, abbreviation: string, home: boolean } | null,
    onlyGame?: string,
}) {

    const [data, setData] = useState<NbaModelChance | null>(null);
    const [message, setMessage] = useState("");   // why there's no model chance, e.g. no model for the stat

    useEffect(() => {
        let cancelled = false;
        const load = async () => {
            setData(null);
            setMessage("");
            try {
                const res = await getModelChance(player_id, { stat, line });
                if (!cancelled) setData(res);
            } catch (e) {
                // the server says why: no model for the stat, no upcoming game, the model is down or starting
                if (!cancelled) setMessage(e instanceof ApiError ? e.message : "The model is not available right now");
            }
        };
        load();
        return () => { cancelled = true };
    }, [player_id, stat, line]);

    if (!data) {
        return message ? <p className="text-sm text-zinc-500">Model: {message.charAt(0).toLowerCase() + message.slice(1).replace(/\.$/, "")}.</p> : null;
    }

    const date = new Date(data.game.game_date).toLocaleDateString("fi-FI");
    if (onlyGame && data.game.game_id !== onlyGame) {
        return <p className="text-sm text-zinc-500">Model: only for the player's next game ({date}), not this one.</p>;
    }

    const chance = side === "over" ? data.over : data.under;
    const good = chance >= 0.5;
    const short = STATS.find((s) => s.value === stat)?.short ?? stat;
    const sameGame = opponent?.game_id === data.game.game_id;

    return (
        <div className="flex flex-col gap-2 p-3 rounded-lg border border-zinc-800 bg-zinc-950/40">
            <div className="flex flex-wrap items-end gap-x-4 gap-y-1">
                <span className={`text-3xl font-bold tabular-nums ${good ? "text-emerald-400" : "text-rose-400"}`}>
                    {percent(chance)}
                </span>
                <span className="pb-0.5 text-zinc-400">
                    Model: <span className="capitalize">{side}</span> {line} next game · expects {data.mean.toFixed(1)} {short}
                </span>
            </div>
            <div className="h-1.5 rounded-full bg-zinc-800 overflow-hidden">
                <div className={`h-full ${good ? "bg-emerald-500" : "bg-rose-500"}`} style={{ width: `${chance * 100}%` }} />
            </div>
            <p className="text-xs text-zinc-500">
                {sameGame && opponent ? `${opponent.home ? "vs" : "@"} ${opponent.abbreviation}, ` : ""}{date}.
                {data.push > 0 && ` Push (exactly ${line}): ${percent(data.push)}.`}
                {" "}From the player's recent form, minutes, rest and the opponent's defense.{" "}
                <Link className="text-sky-400 hover:underline" to="/accuracy">How accurate?</Link>
            </p>
        </div>
    )
}

export default ModelChance;
