import type { NbaHitRate } from "../../../types/nba";
import { useState } from "react";
import { Link } from "react-router-dom";
import { overtimeLabel } from "../../../utils/nbaGame";
import OlderGamesNote from "../../../components/OlderGamesNote";

// games shown before "Show more", the splits above already sum up the longer samples
const SHOWN = 5;

// the checked prop in the player's latest games, one row per game: hit (✓) or miss (✗), the value and minutes
// the 5 latest at first, the rest of the loaded games behind a button
function RecentGames({ result }: { result: NbaHitRate }) {

    const [all, setAll] = useState(false);
    const games = all ? result.results : result.results.slice(0, SHOWN);
    const hidden = result.results.length - SHOWN;

    return (
        <div className="flex flex-col gap-1">
            <span className="text-xs font-medium uppercase tracking-wide text-zinc-400">Last games</span>
            <ul className="flex flex-col divide-y divide-zinc-800 text-sm">
                {games.map((r) => (
                    <li key={r.game_id} className="flex items-center gap-3 py-1.5">
                        <span className={`w-6 text-center text-xs font-bold rounded ${r.hit ? "bg-emerald-500/15 text-emerald-400" : "bg-rose-500/15 text-rose-400"}`}>
                            {r.hit ? "✓" : "✗"}
                        </span>
                        <span className="text-zinc-400 w-24">{new Date(r.game_date).toLocaleDateString("fi-FI")}</span>
                        <Link className="w-16 hover:text-sky-400 hover:underline" to={`/nba/game/${r.game_id}`}>
                            {r.is_home ? "vs" : "@"} {r.opponent}
                        </Link>
                        <span className="font-semibold tabular-nums w-8 text-right">{r.value}</span>
                        <span className="text-zinc-500 tabular-nums">{Math.round(r.minutes)} min</span>
                        {overtimeLabel(r.overtime_periods) &&
                            <span className="px-1.5 rounded text-xs font-semibold bg-amber-500/15 text-amber-400" title="Game went to overtime">
                                {overtimeLabel(r.overtime_periods)}
                            </span>
                        }
                    </li>
                ))}
            </ul>
            {hidden > 0 &&
                <button
                    className="self-start mt-1 text-sm text-sky-400 hover:underline cursor-pointer"
                    type="button"
                    onClick={() => setAll(!all)}
                >
                    {all ? "Show less" : `Show ${hidden} more`}
                </button>
            }
            {result.older_hidden && <OlderGamesNote />}
        </div>
    )
}

export default RecentGames;
