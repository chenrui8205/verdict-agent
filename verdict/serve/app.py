"""FastAPI serving layer (M3) — read-only resolution-risk API + the trader UI.

Startup: fit the per-corpus scorers on the REAL resolved corpora, then score the
feed — LIVE open markets (data/live_markets.parquet) if present, else the resolved
backtest. All scoring is in-memory; endpoints never mutate market state.

  GET /                       -> trader-terminal UI
  GET /v1/stats               -> feed + model summary
  GET /v1/markets             -> ranked feed (platform, min_score, conflict, sort, q)
  GET /v1/markets/{id}/risk   -> full verdict (3 layers, conditions, calibration)
  GET /v1/conflicts           -> cross-layer-conflict feed (highest signal)
  POST /v1/refresh            -> rebuild the live open-market feed and re-score
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from verdict import config
from verdict.eval.scorers import BaseRateScorer, LayeredScorer, verdict
from verdict.schema import Market

WEB_DIST = Path(__file__).parent / "web_dist"   # built by `npm --prefix web run build`
LIVE_PARQUET = config.DATA_DIR / "live_markets.parquet"
LAYERS = ["BASE", "L3", "L2", "L1"]

app = FastAPI(title="Verdict", description="Resolution-risk intelligence (read-only)")
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

STATE: dict = {"verdicts": [], "by_id": {}, "source": "none", "scorers": {}, "base": {}}


def _fit_scorers():
    for path, corpus in [(config.UMA_PARQUET, "uma_dvm"),
                         (config.KALSHI_PARQUET, "kalshi_settlement")]:
        if os.path.exists(path):
            df = pd.read_parquet(path)
            STATE["scorers"][corpus] = LayeredScorer(LAYERS).fit(df)
            STATE["base"][corpus] = BaseRateScorer().fit(df)


def _load_feed():
    if os.path.exists(LIVE_PARQUET):
        df = pd.read_parquet(LIVE_PARQUET)
        STATE["source"] = "live-open"
    else:
        frames = [pd.read_parquet(p) for p in (config.UMA_PARQUET, config.KALSHI_PARQUET)
                  if os.path.exists(p)]
        if not frames:
            STATE["verdicts"], STATE["by_id"] = [], {}
            return
        df = pd.concat(frames, ignore_index=True)
        STATE["source"] = "resolved-backtest"
    verdicts = []
    for r in df.to_dict("records"):
        m = Market(r)
        corpus = r.get("corpus")
        sc, ba = STATE["scorers"].get(corpus), STATE["base"].get(corpus)
        if not sc:
            continue
        v = verdict(m, sc, ba)
        if r.get("settled_at") is not None and "dispute_label" in r and STATE["source"] == "resolved-backtest":
            v["actual_disputed"] = bool(r["dispute_label"])
        verdicts.append(v)
    verdicts.sort(key=lambda v: -v["score"])
    STATE["verdicts"] = verdicts
    STATE["by_id"] = {v["id"]: v for v in verdicts}


@app.on_event("startup")
def _startup():
    _fit_scorers()
    _load_feed()


@app.get("/")
def ui():
    index = WEB_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    return JSONResponse({"detail": "UI not built. Run: npm --prefix web install && "
                         "npm --prefix web run build"}, status_code=404)


@app.get("/v1/stats")
def stats():
    vs = STATE["verdicts"]
    by_platform, by_band = {}, {}
    for v in vs:
        by_platform[v["platform"]] = by_platform.get(v["platform"], 0) + 1
        by_band[v["band"]] = by_band.get(v["band"], 0) + 1
    base_rates = {c: round(b.global_rate, 4) for c, b in STATE["base"].items()}
    return {"data_source": STATE["source"], "n_markets": len(vs),
            "by_platform": by_platform, "by_band": by_band,
            "n_conflicts": sum(1 for v in vs if v["cross_layer_conflict"]),
            "corpus_base_rates": base_rates,
            "model_version": "stub-logistic@0.0.1",
            "rules_version": "uma-moov2+kalshi-rulebook@2026-06",
            "disclaimer": "Read-only. Verdict never places orders, custodies funds, or "
                          "takes a position."}


def _summary(v: dict) -> dict:
    return {k: v[k] for k in ("id", "platform", "question", "category", "score", "band",
                              "dispute_probability", "cross_layer_conflict", "yes_price",
                              "volume_usd")} | {"actual_disputed": v.get("actual_disputed")}


@app.get("/v1/markets")
def markets(platform: str | None = None, min_score: int = 0, conflict: bool = False,
            sort: str = "risk", q: str | None = None, limit: int = 200):
    vs = STATE["verdicts"]
    out = [v for v in vs if v["score"] >= min_score
           and (not platform or v["platform"] == platform)
           and (not conflict or v["cross_layer_conflict"])
           and (not q or q.lower() in (v["question"] or "").lower())]
    if sort == "volume":
        out = sorted(out, key=lambda v: -(v["volume_usd"] or 0))
    return [_summary(v) for v in out[:limit]]


@app.get("/v1/markets/{market_id}/risk")
def risk(market_id: str):
    v = STATE["by_id"].get(market_id)
    if not v:
        raise HTTPException(404, "market not found")
    return v


@app.get("/v1/conflicts")
def conflicts():
    return [_summary(v) for v in STATE["verdicts"] if v["cross_layer_conflict"]]


@app.post("/v1/refresh")
def refresh(poly: int = 300, kalshi: int = 300):
    from verdict.serve.live import build
    try:
        build(poly, kalshi, LIVE_PARQUET)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    _load_feed()
    return {"ok": True, "data_source": STATE["source"], "n_markets": len(STATE["verdicts"])}
