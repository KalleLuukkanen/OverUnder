import type { NbaHitRate, NbaLineup } from "../../../types/nba";
import { useState } from "react";
import SignInPrompt from "../../../components/SignInPrompt";
import BetValue from "../../props/BetValue";
import AddToParlay from "../../parlays/AddToParlay";
import ModelChance from "./ModelChance";
import useModelChance, { modelChanceOf } from "./useModelChance";
import WhosOut from "./WhosOut";
import HitRateSplits from "./HitRateSplits";
import TeammateSplits from "./TeammateSplits";
import RecentGames from "./RecentGames";

// without a model chance the headline and the odds comparison use the hit rate of this many latest games
const FALLBACK_GAMES = 5;

// the headline when the model has no chance: the hit rate of the latest games, big like the model's
function HitRateHeadline({ result, games }: { result: NbaHitRate, games: NbaHitRate["results"] }) {
    const hits = games.filter((r) => r.hit).length;
    const rate = hits / games.length;
    const good = rate >= 0.5;
    const average = games.reduce((sum, r) => sum + r.value, 0) / games.length;
    return (
        <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-end gap-x-4 gap-y-1">
                <span className={`text-5xl font-bold tabular-nums ${good ? "text-emerald-400" : "text-rose-400"}`}>
                    {Math.round(rate * 100)}%
                </span>
                <span className="pb-1 text-zinc-400">
                    <span className="capitalize">{result.side}</span> {result.line} · {hits}/{games.length} in the last {games.length} games · avg {average.toFixed(1)}
                </span>
            </div>
            <div className="h-2 rounded-full bg-zinc-800 overflow-hidden">
                <div className={`h-full ${good ? "bg-emerald-500" : "bg-rose-500"}`} style={{ width: `${rate * 100}%` }} />
            </div>
        </div>
    )
}

// a checked player prop, the same in the prop checker and on a game page:
// the model's chance first, the odds against it, the splits, teammates, add to parlay and the latest games
// opponent = the next game's opponent (the splits' vs row, the model card), onlyGame = a game page's game
function PlayerPropResult({ player_id, result, odds, opponent, onlyGame }: {
    player_id: number,
    result: NbaHitRate,
    odds: number | null,
    opponent: { id: number, game_id: string, abbreviation: string, home: boolean } | null,
    onlyGame?: string,
}) {

    // who's out / back, picked with the toggle: kept for the player across lines and stats, null = the model's guess
    // stored with the player it's for, so another player starts from the model's guess again
    const [picked, setPicked] = useState<{ player_id: number, lineup: NbaLineup | null } | null>(null);
    const lineup = picked?.player_id === player_id ? picked.lineup : null;
    const model = useModelChance(player_id, result.stat, result.line, lineup);

    if (result.games === 0) {
        return result.older_hidden ?
            <SignInPrompt title="Older games are for members" text="This player's games are from past seasons. Sign up free to check props on them." /> :
            <p className="text-zinc-500">No games found</p>;
    }

    // the model's chance when it has one for this game, otherwise the last 5 games' hit rate
    // (headline and odds comparison both)
    const modelChance = modelChanceOf(model, result.side, onlyGame);
    const latest = result.results.slice(0, FALLBACK_GAMES);
    const hitRate = latest.filter((r) => r.hit).length / latest.length;

    return (
        <div className="flex flex-col gap-4">
            {!model.loading && modelChance === null && <HitRateHeadline result={result} games={latest} />}
            {/* the model's chance, or why there's none under the hit rate headline */}
            <ModelChance
                state={model}
                stat={result.stat}
                line={result.line}
                side={result.side}
                opponent={opponent}
                onlyGame={onlyGame}
            />
            {/* only with a chance for this game: the toggle changes that chance */}
            {modelChance !== null && model.data &&
                <WhosOut
                    teammates={model.data.teammates}
                    custom={model.data.custom}
                    canMarkBack={model.data.can_mark_back}
                    refreshing={model.refreshing}
                    onChange={(next) => setPicked({ player_id, lineup: next })}
                />
            }
            {!model.loading &&
                (modelChance !== null ?
                    <BetValue chance={modelChance} source="Model" odds={odds} /> :
                    <BetValue chance={hitRate} source={`Hit rate, last ${latest.length}`} games={latest.length} odds={odds} />)
            }
            <HitRateSplits player_id={player_id} result={result} opponent_id={opponent?.id} />
            <TeammateSplits player_id={player_id} result={result} />
            {/* the leg keeps the chance shown, with the who's-out picked */}
            <AddToParlay leg={{ player_id, stat: result.stat, line: result.line, side: result.side, odds, ...lineup }} />
            <RecentGames result={result} />
        </div>
    )
}

export default PlayerPropResult;
