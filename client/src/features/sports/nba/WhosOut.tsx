import type { NbaLineup, NbaRotationMate } from "../../../types/nba";

const CHIP = "rounded-full border px-3 py-1 text-sm transition-colors disabled:opacity-60";
const PLAYING = "border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-zinc-500";
const OUT = "border-rose-500/60 bg-rose-500/15 text-rose-300";
const BACK = "border-emerald-500/60 bg-emerald-500/15 text-emerald-300";
const LONG_OUT = "border-dashed border-zinc-700 text-zinc-500 hover:border-zinc-500";

// the who's-out toggle under the model's chance: the player's rotation teammates as chips
// the model starts from its own guess: whoever missed the team's latest game is still out, and a teammate back
// from a long absence (green) plays. A tap marks a rotation teammate out or back in.
// Teammates out for long (dashed) are already in the recent numbers; with canMarkBack a tap says he plays again
// onChange(null) = back to the model's guess
function WhosOut({ teammates, custom, canMarkBack, refreshing, onChange }: {
    teammates: NbaRotationMate[],
    custom: boolean,
    canMarkBack: boolean,
    refreshing: boolean,
    onChange: (lineup: NbaLineup | null) => void,
}) {

    if (teammates.length === 0) return null;

    const rotation = teammates.filter((t) => !t.long_out);
    const longOut = teammates.filter((t) => t.long_out);

    // the lineup after flipping one teammate, starting from the answer shown:
    // a rotation teammate goes in / out, a long-term absentee goes back / stays out
    const toggle = (mate: NbaRotationMate) => {
        const flip = (ids: number[]) => ids.includes(mate.player_id) ?
            ids.filter((id) => id !== mate.player_id) : [...ids, mate.player_id];
        const out = rotation.filter((t) => t.out).map((t) => t.player_id);
        const back = longOut.filter((t) => t.back).map((t) => t.player_id);
        onChange(mate.long_out ? { out, back: flip(back) } : { out: flip(out), back });
    };

    return (
        <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
                <span className="font-medium text-zinc-300">Who's out?</span>
                <span className="text-xs text-zinc-500">
                    {custom ?
                        "Your pick, the chance above uses it." :
                        "The model's guess: whoever missed the team's latest game. Tap to change."}
                </span>
                {custom &&
                    <button type="button" className="text-xs text-sky-400 hover:underline" onClick={() => onChange(null)}>
                        Reset
                    </button>
                }
            </div>
            <div className="flex flex-wrap gap-2">
                {rotation.map((t) => (
                    <button
                        key={t.player_id}
                        type="button"
                        disabled={refreshing}
                        aria-pressed={t.out}
                        title={`${t.minutes} min, ${t.pts} pts a game lately`}
                        onClick={() => toggle(t)}
                        className={`${CHIP} ${t.out ? OUT : t.back ? BACK : PLAYING}`}
                    >
                        {t.name}
                        <span className="ml-1.5 text-xs opacity-75">
                            {t.out ? "out" : t.back ? "back" : `${Math.round(t.minutes)} min`}
                        </span>
                    </button>
                ))}
                {longOut.map((t) => canMarkBack ?
                    <button
                        key={t.player_id}
                        type="button"
                        disabled={refreshing}
                        aria-pressed={t.back}
                        title={`Out ${t.games_out} games, ${t.minutes} min and ${t.pts} pts a game before. Tap if he plays.`}
                        onClick={() => toggle(t)}
                        className={`${CHIP} ${t.back ? BACK : LONG_OUT}`}
                    >
                        {t.name}
                        <span className="ml-1.5 text-xs opacity-75">{t.back ? "back" : `out ${t.games_out} games`}</span>
                    </button> :
                    <span
                        key={t.player_id}
                        title={`Out ${t.games_out} games: already in the recent numbers this chance is based on`}
                        className={`${CHIP} border-dashed border-zinc-800 text-zinc-600`}
                    >
                        {t.name}
                        <span className="ml-1.5 text-xs">out {t.games_out} games</span>
                    </span>
                )}
            </div>
            {longOut.length > 0 &&
                <p className="text-xs text-zinc-500">
                    Dashed = out for a while: the recent games the model uses were already played without them.
                    {canMarkBack && " Tap one if he's playing again."}
                </p>
            }
        </div>
    )
}

export default WhosOut;
