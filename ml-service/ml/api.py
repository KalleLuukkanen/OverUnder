"""
Step 6: the models as a small web API. The Express server asks it for a prop's chance in the player's next game.

    uvicorn ml.api:app --host 0.0.0.0 --port 8001   # the ml-api service in compose.yaml runs this

    GET /players/{player_id}/chance?stat=pts&line=24.5
      -> { mean: 23.1, over: 0.44, under: 0.56, push: 0, game: {...} }
"""

import json
import math
import threading
import time

import lightgbm as lgb
from fastapi import FastAPI, HTTPException, Query
from scipy.stats import nbinom

from ml.evaluate import ALPHAS_FILE, nbinom_params
from ml.log import log_predictions
from ml.predict import data_freshness, next_game_features
from ml.train import FEATURES, LIVE_TARGETS, MODEL_DIR, MODEL_NAME

# the next-game features are rebuilt once an hour, the daily sync's new games get in within an hour
REFRESH_SECONDS = 60 * 60

app = FastAPI(title="OverUnder ML")

# the trained models and their spreads, loaded once when the service starts
MODELS = {t: lgb.Booster(model_file=str(MODEL_DIR / f"{t}.txt")) for t in LIVE_TARGETS}
ALPHAS = json.loads(ALPHAS_FILE.read_text())

# the latest next-game features, None until the first build is done
_table = None
# whether the box scores were up to date at that build (see data_freshness)
_freshness = None


# builds the features right away and then once an hour, in a background thread
# requests only read the latest table, so none of them waits for a build (a few seconds, longer while the sync writes)
def refresh_loop():
    global _table, _freshness
    while True:
        try:
            _freshness = data_freshness()
            _table = next_game_features()  # swapping the whole table at once: a request never sees half of it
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
            time.sleep(60)
            continue
        time.sleep(REFRESH_SECONDS)


# daemon = the thread stops with the service
threading.Thread(target=refresh_loop, daemon=True).start()


@app.get("/health")
def health():
    return {"ok": True, "model": MODEL_NAME, "stats": list(MODELS), "data": _freshness}


# the chance of over / under the line in the player's next game
@app.get("/players/{player_id}/chance")
def chance(player_id: int, stat: str, line: float = Query(ge=0, le=300)):
    if stat not in MODELS:
        raise HTTPException(404, "No model for this stat yet")
    table, freshness = _table, _freshness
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

    mean = float(MODELS[stat].predict(row[FEATURES])[0])
    n, p = nbinom_params(mean, ALPHAS[stat])
    # over 24.5 = 25 or more; a whole line like 24 can also push (exactly 24)
    over = float(nbinom.sf(math.floor(line), n, p))           # P(X > floor(line))
    under = float(nbinom.cdf(math.ceil(line) - 1, n, p))     # P(X < line)
    game = row.iloc[0]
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
    }
