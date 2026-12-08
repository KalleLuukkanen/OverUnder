import type { NbaLineup, NbaModelChance, NbaSide, NbaStat } from "../../../types/nba";
import { useEffect, useState } from "react";
import { getModelChance } from "../../../api/nba/nbaPlayerGamesApi";
import { ApiError } from "../../../api/apiClient";

// the model's answer for a prop: data, or a message why there's none (no model for the stat,
// no upcoming game, the model is starting or paused); loading until either comes
// refreshing = only who's out changed: data is the previous answer until the new one comes
export type ModelState = { loading: boolean, refreshing: boolean, data: NbaModelChance | null, message: string };

type Answer = { prop: string, key: string, data: NbaModelChance | null, message: string };

// loads the ML model's chance of a prop in the player's next game, again when the prop changes
// lineup = who's out / back, picked with the toggle (null = the model's own guess)
// a hook, so the result view can give the same answer to the card and the odds comparison
function useModelChance(player_id: number, stat: NbaStat, line: number, lineup: NbaLineup | null = null): ModelState {

    // the answer is kept with the prop it's for: a new prop has no answer yet = loading,
    // without setting state in the effect itself
    const prop = `${player_id}:${stat}:${line}`;
    const ids = (list: number[]) => [...list].sort((a, b) => a - b).join(",");
    const lineupKey = lineup === null ? "guess" : `out:${ids(lineup.out)}|back:${ids(lineup.back)}`;
    const key = `${prop}:${lineupKey}`;
    const [answer, setAnswer] = useState<Answer | null>(null);

    useEffect(() => {
        let cancelled = false;
        const load = async () => {
            try {
                const data = await getModelChance(player_id, { stat, line, ...lineup });
                if (!cancelled) setAnswer({ prop, key, data, message: "" });
            } catch (e) {
                // the server says why: no model for the stat, no upcoming game, the model is down, starting or paused
                const message = e instanceof ApiError ? e.message : "The model is not available right now";
                if (!cancelled) setAnswer({ prop, key, data: null, message });
            }
        };
        load();
        return () => { cancelled = true };
        // lineup is in key (as lineupKey): a new object with the same players doesn't load again
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [key, prop, player_id, stat, line]);

    if (answer?.key === key) return { loading: false, refreshing: false, data: answer.data, message: answer.message };
    // only who's out changed: keep showing the previous answer while the new one loads
    if (answer?.prop === prop && answer.data) return { loading: false, refreshing: true, data: answer.data, message: "" };
    return { loading: true, refreshing: false, data: null, message: "" };
}

// the model's chance of the side when it's for the right game, null otherwise
// onlyGame = a game page's game: the model only predicts the player's next game
export const modelChanceOf = (state: ModelState, side: NbaSide, onlyGame?: string) => {
    if (!state.data || (onlyGame && state.data.game.game_id !== onlyGame)) return null;
    return side === "over" ? state.data.over : state.data.under;
};

export default useModelChance;
