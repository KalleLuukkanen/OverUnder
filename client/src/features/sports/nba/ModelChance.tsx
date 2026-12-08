import type { NbaSide, NbaStat } from "../../../types/nba";
import { Link } from "react-router-dom";
import { STATS } from "./hitRateStats";
import type { ModelState } from "./useModelChance";

const percent = (chance: number) => `${(chance * 100).toFixed(1)}%`;

// the ML model's chance of the checked prop in the player's next game, the result's headline
// opponent = the next game's opponent from the checker, shown when it's the same game the model used
// onlyGame = a game page's game: another game gets a note instead of a chance for the wrong game
function ModelChance({ state, stat, line, side, opponent, onlyGame }: {
    state: ModelState,
    stat: NbaStat,
    line: number,
    side: NbaSide,
    opponent: { game_id: string, abbreviation: string, home: boolean } | null,
    onlyGame?: string,
}) {

    const { data, message, loading, refreshing } = state;

    if (loading) return <p className="text-sm text-zinc-500">Loading the model's chance...</p>;
    if (!data) {
        return <p className="text-sm text-zinc-500">Model: {message.charAt(0).toLowerCase() + message.slice(1).replace(/\.$/, "")}.</p>;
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
        // dimmed while a new who's-out is being asked
        <div className={`flex flex-col gap-2 transition-opacity ${refreshing ? "opacity-50" : ""}`} aria-busy={refreshing}>
            <div className="flex flex-wrap items-end gap-x-4 gap-y-1">
                <span className={`text-5xl font-bold tabular-nums ${good ? "text-emerald-400" : "text-rose-400"}`}>
                    {percent(chance)}
                </span>
                <span className="pb-1 text-zinc-400">
                    <span className="capitalize">{side}</span> {line} · model expects {data.mean.toFixed(1)} {short}
                </span>
            </div>
            <div className="h-2 rounded-full bg-zinc-800 overflow-hidden">
                <div className={`h-full ${good ? "bg-emerald-500" : "bg-rose-500"}`} style={{ width: `${chance * 100}%` }} />
            </div>
            <p className="text-xs text-zinc-500">
                ML model, next game{sameGame && opponent ? ` ${opponent.home ? "vs" : "@"} ${opponent.abbreviation}` : ""} on {date}.
                {data.push > 0 && ` Push (exactly ${line}): ${percent(data.push)}.`}
                {" "}From recent form, minutes, rest, the opponent's defense and which teammates are out or back from injury.{" "}
                <Link className="text-sky-400 hover:underline" to="/accuracy">How accurate?</Link>
            </p>
        </div>
    )
}

export default ModelChance;
