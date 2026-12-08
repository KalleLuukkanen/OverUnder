import type { NbaModelChance, NbaSide, NbaStat } from "../../../types/nba";
import { useEffect, useState } from "react";
import { getModelChance } from "../../../api/nba/nbaPlayerGamesApi";
import { ApiError } from "../../../api/apiClient";

// the model's answer for a prop: data, or a message why there's none (no model for the stat,
// no upcoming game, the model is starting or paused); loading until either comes
export type ModelState = { loading: boolean, data: NbaModelChance | null, message: string };

// loads the ML model's chance of a prop in the player's next game, again when the prop changes
// a hook, so the result view can give the same answer to the card and the odds comparison
function useModelChance(player_id: number, stat: NbaStat, line: number): ModelState {

    // the answer is kept with the prop it's for: a new prop has no answer yet = loading,
    // without setting state in the effect itself
    const key = `${player_id}:${stat}:${line}`;
    const [answer, setAnswer] = useState<{ key: string, data: NbaModelChance | null, message: string } | null>(null);

    useEffect(() => {
        let cancelled = false;
        const load = async () => {
            try {
                const data = await getModelChance(player_id, { stat, line });
                if (!cancelled) setAnswer({ key, data, message: "" });
            } catch (e) {
                // the server says why: no model for the stat, no upcoming game, the model is down, starting or paused
                const message = e instanceof ApiError ? e.message : "The model is not available right now";
                if (!cancelled) setAnswer({ key, data: null, message });
            }
        };
        load();
        return () => { cancelled = true };
    }, [key, player_id, stat, line]);

    const current = answer?.key === key ? answer : null;
    return { loading: current === null, data: current?.data ?? null, message: current?.message ?? "" };
}

// the model's chance of the side when it's for the right game, null otherwise
// onlyGame = a game page's game: the model only predicts the player's next game
export const modelChanceOf = (state: ModelState, side: NbaSide, onlyGame?: string) => {
    if (!state.data || (onlyGame && state.data.game.game_id !== onlyGame)) return null;
    return side === "over" ? state.data.over : state.data.under;
};

export default useModelChance;
