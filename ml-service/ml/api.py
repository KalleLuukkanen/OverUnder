"""
Step 6: the models as a small web API. The Express server asks it for a prop's chance in the player's next game.

    uvicorn ml.api:app --host 0.0.0.0 --port 8001   # the ml-api service in compose.yaml runs this

    GET /players/{player_id}/chance?stat=pts&line=24.5
      -> { mean: 23.1, over: 0.44, under: 0.56, push: 0, game: {...}, teammates: [...] }
    GET /players/{player_id}/chance?stat=pts&line=24.5&out=1629029,1628983
      -> the same with those teammates out and the rest of the rotation playing (out= = everyone plays)
    GET /players/{player_id}/chance?stat=pts&line=24.5&back=1630162
      -> the same with a teammate out for long (long_out) playing again (models with the back_* features)
"""

import math
import threading
import time

from fastapi import FastAPI, HTTPException, Query
from scipy.stats import nbinom

from ml.evaluate import ALPHAS_FILE, nbinom_params
from ml.features import ABSENCE_FEATURES, AVG_COLS, RETURN_FEATURES, ROTATION_MINUTES, absence_values
from ml.log import log_predictions
from ml.predict import data_freshness, data_version, load_models, next_game_features
from ml.train import FEATURES, LIVE_TARGETS, MODEL_DIR, MODEL_NAME

# every 5 minutes the data's fingerprint is checked (one small query), and the next-game features are
# rebuilt only when it changed: the sync's new games and box scores get in within 5 minutes
CHECK_SECONDS = 5 * 60
# and rebuilt anyway this often, a safety net (e.g. the prediction log's "today and tomorrow" moving on)
REBUILD_SECONDS = 6 * 60 * 60
# a failed check or build (e.g. the database restarting) is tried again after this
RETRY_SECONDS = 60

app = FastAPI(title="OverUnder ML")

# a comma-separated list of player ids in the query, empty = nobody
IDS = r"^(\d+(,\d+)*)?$"

# whether the live model knows about teammates back from a long absence (lgbm-v3 on): the toggle can mark them back
CAN_MARK_BACK = all(f in FEATURES for f in RETURN_FEATURES)


def parse_ids(value: str) -> set[int]:
    return {int(i) for i in value.split(",") if i}


# the trained models and their spreads, loaded once when the service starts
# none trained yet (models/ isn't in git): the service still runs and answers 503, the app uses the hit rates
MODELS, ALPHAS = load_models(MODEL_DIR, ALPHAS_FILE, LIVE_TARGETS)
if not MODELS:
    print(f"no trained models in {MODEL_DIR}: run python -m ml.train and python -m ml.evaluate, then restart ml-api")

# the latest next-game features and each team's rotation for that game, None until the first build is done
_table = None
_rotation = None
# whether the box scores were up to date at that build (see data_freshness)
_freshness = None


# builds the features right away, then again whenever the data changed (or 6 hours passed), in a background thread
# requests only read the latest table, so none of them waits for a build (a few seconds, longer while the sync writes)
# a check in the middle of the sync's writes builds from half the new data, but the fingerprint changes
# again when the sync is done, so the next check builds once more with all of it
def refresh_loop():
    global _table, _rotation, _freshness
    built_version = None   # the fingerprint the current table was built from, None = nothing built yet
    built_at = 0.0         # when it was built (time.monotonic)
    while True:
        try:
            version = data_version()
            if version == built_version and time.monotonic() - built_at < REBUILD_SECONDS:
                time.sleep(CHECK_SECONDS)   # nothing new: the table is still right
                continue
            _freshness = data_freshness()
            # swapping whole tables at once: a request never sees half of one
            # (a request between these two lines may pair a new table with the old rotation, for a moment)
            _table, _rotation = next_game_features()
            # the fingerprint read before the build: anything written during the build changes it, so it's built again
            built_version, built_at = version, time.monotonic()
            print(f"next-game features built: {len(_table)} players, data {_freshness}")
            # the live track record: today's and tomorrow's predictions, not while the data is behind
            # (a failed log is printed but doesn't stop the API from answering)
            if _freshness["missing_games"] == 0:
                try:
                    print(f"predictions logged: {log_predictions(_table, MODELS, ALPHAS)}")
                except Exception as e:
                    print(f"logging the predictions failed: {e}")
        except Exception as e:
            # e.g. the database is restarting: keep the old table and try again in a minute
            print(f"building the next-game features failed: {e}")
            time.sleep(RETRY_SECONDS)
            continue
        time.sleep(CHECK_SECONDS)


# daemon = the thread stops with the service
# without models there's nothing to build the features for (it would only use memory and the database)
if MODELS:
    threading.Thread(target=refresh_loop, daemon=True).start()


@app.get("/health")
def health():
    return {"ok": True, "model": MODEL_NAME, "stats": list(MODELS), "data": _freshness}


# the chance of over / under the line in the player's next game
@app.get("/players/{player_id}/chance")
# out = the teammates the user says are out (comma-separated ids); without it the model's own guess:
# who missed the team's latest game is still out. Only the rotation counts, like in training
# back = long-term absentees the user says play again (only for a model with the back_* features)
def chance(player_id: int, stat: str, line: float = Query(ge=0, le=300),
           out: str | None = Query(None, pattern=IDS), back: str | None = Query(None, pattern=IDS)):
    # checked before the stat: with nothing trained, every stat would say "no model for this stat"
    if not MODELS:
        raise HTTPException(503, "The model hasn't been trained yet")
    if stat not in MODELS:
        raise HTTPException(404, "No model for this stat yet")
    table, rotation, freshness = _table, _rotation, _freshness
    if table is None:
        raise HTTPException(503, "The model is still starting")
    # recent games without box scores: the inputs would be wrong (old averages, too many rest days)
    # and the answer would look just as confident, so no answer until the sync catches up
    if freshness["missing_games"] > 0:
        latest = freshness["latest_box_score"]
        since = f" (newest box score {latest:%-d.%-m.})" if latest else ""
        raise HTTPException(503, f"The model's data is behind{since}, it's paused until the games are synced")
    if player_id not in table.index:
        raise HTTPException(404, "No upcoming game for this player")

    row = table.loc[[player_id]]  # [[ ]] keeps it a one-row frame, what predict expects
    # the rolling averages need 3 earlier games, without them the model would be guessing
    if row["min_last5"].isna().iloc[0]:
        raise HTTPException(404, "Not enough recent games for the model")

    # the player's rotation teammates for the toggle, most minutes first; out_default = the model's own guess
    game = row.iloc[0]
    teammates = rotation[(rotation["team_id"] == game["team_id"]) & (rotation["player_id"] != player_id)]
    # long-term absentees last: they're already in the recent numbers (out), or can be marked back
    teammates = teammates.sort_values(["long_out", "avg_minutes"], ascending=[True, False])

    # who's out and who's back in this answer: the model's guess, changed by what the user gave
    # ids that aren't the player's teammates are ignored
    custom = out is not None or (back is not None and CAN_MARK_BACK)
    marked_out = teammates["out"]
    if out is not None:
        marked_out = teammates["player_id"].isin(parse_ids(out)) & ~teammates["long_out"]
    is_back = teammates["back"] & ~marked_out  # back players play unless marked out
    if back is not None and CAN_MARK_BACK:
        is_back |= teammates["long_out"] & teammates["player_id"].isin(parse_ids(back))
    if custom:
        row = row.copy()
        # only rotation players count as out, like in training (a player back on limited minutes doesn't)
        is_out = marked_out & (teammates["avg_minutes"] >= ROTATION_MINUTES)
        values = absence_values(teammates[is_out])
        row[ABSENCE_FEATURES] = [values[f] for f in ABSENCE_FEATURES]
        if CAN_MARK_BACK:
            # what the team gets back: their averages from before the absence
            pre = teammates.loc[is_back, [f"pre_{c}" for c in AVG_COLS]]
            values = absence_values(pre.set_axis(AVG_COLS, axis=1), prefix="back")
            row[RETURN_FEATURES] = [values[f] for f in RETURN_FEATURES]

    mean = float(MODELS[stat].predict(row[FEATURES])[0])
    n, p = nbinom_params(mean, ALPHAS[stat])
    # over 24.5 = 25 or more; a whole line like 24 can also push (exactly 24)
    over = float(nbinom.sf(math.floor(line), n, p))           # P(X > floor(line))
    under = float(nbinom.cdf(math.ceil(line) - 1, n, p))     # P(X < line)
    return {
        "model": MODEL_NAME,
        "player_id": player_id,
        "stat": stat,
        "line": line,
        "mean": round(mean, 2),
        "over": over,
        "under": under,
        "push": max(0.0, 1 - over - under),
        "game": {
            "game_id": game["game_id"],
            "game_date": game["game_date"].date().isoformat(),
            "opponent_id": int(game["opponent_id"]),
            "is_home": bool(game["is_home"]),
        },
        # custom = the answer uses the user's who's-out instead of the model's guess
        "custom": custom,
        "can_mark_back": CAN_MARK_BACK,
        "teammates": [
            {
                "player_id": int(t.player_id),
                "name": t.name,
                "minutes": round(float(t.avg_minutes), 1),
                "pts": round(float(t.avg_pts), 1),
                "out": bool(o),
                "out_default": bool(t.out),
                "long_out": bool(t.long_out),   # out longer than 10 team games, greyed out in the toggle
                "games_out": int(t.games_out),  # team games missed in a row
                "back": bool(b),                # back from a long absence and counted as playing
                "back_default": bool(t.back),   # the model's guess: back and played the latest game
            }
            for t, o, b in zip(teammates.itertuples(), marked_out, is_back)
        ],
    }
