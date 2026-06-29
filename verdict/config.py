"""Central config: real public endpoints + on-chain addresses for the data layer.

Everything here is read-only public infrastructure. No keys are required for the
M0 data pulls; an RPC/API key can be supplied via env to lift rate limits.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# --- repo paths ---
REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = REPO_ROOT / "eval"
DATA_DIR = REPO_ROOT / "data"          # raw caches (gitignored)
EVAL_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)

# --- Polymarket (L3 metadata + descriptions) ---
GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"

# --- Kalshi (public elections host; read-only, no auth needed for market data) ---
KALSHI_API = os.getenv("KALSHI_API", "https://api.elections.kalshi.com/trade-api/v2")

# --- Polygon RPC (UMA on-chain: dispute labels + ancillary L2 data) ---
# Public endpoints verified reachable; first that responds wins. A private RPC in
# POLYGON_RPC env is tried first to lift getLogs range limits.
POLYGON_RPCS = [
    r for r in [
        os.getenv("POLYGON_RPC"),
        "https://polygon-bor-rpc.publicnode.com",
        "https://polygon.drpc.org",
        "https://1rpc.io/matic",
    ] if r
]

# UMA OptimisticOracleV2 on Polygon (the contract Polymarket's CTF adapter calls).
# Polymarket runs the *managed* oracle (MOOv2): proposing is whitelisted, disputing
# is open to anyone. Both the managed and base OOv2 emit the same DisputePrice ABI,
# so we discover/confirm the live address rather than hard-trusting one.
UMA_OOV2_POLYGON = "0xeE3Afe347D5C74317041E2618C49534dAf887c24"
UMA_OOV2_CANDIDATES = [
    UMA_OOV2_POLYGON,
    "0x9923D42eF695B5dd9911D05Ac944d4cAca3c4EAB",  # managed OOv2 (MOOv2) candidate
]

# Polymarket UMA CTF adapters (the `requester` on UMA OO requests). `resolvedBy`
# from Gamma surfaces the live one; older adapters are kept for historical join.
POLYMARKET_UMA_ADAPTERS = [
    "0x65070BE91477460D8A7AeEb94ef92fe056C2f2A7",  # current (from Gamma resolvedBy)
    "0x2F5e3684cb1F318ec51b00Edba38d79Ac2c0aA9d",  # UmaCtfAdapter v2
    "0xCB1822859cEF82Cd2Eb4E6276C7916e692995130",  # UmaCtfAdapter v1
]

# UMA identifier Polymarket uses for binary markets.
YES_OR_NO_QUERY = "YES_OR_NO_QUERY"

# --- HTTP politeness (respect ToS / rate limits; back off and cache) ---
HTTP_TIMEOUT = 30
REQUEST_PAUSE_S = float(os.getenv("VERDICT_REQUEST_PAUSE_S", "0.15"))
USER_AGENT = "verdict-research/0.0.1 (read-only resolution-risk eval; contact: research@verdict.local)"

# --- corpus output paths ---
UMA_PARQUET = EVAL_DIR / "disputes_uma.parquet"
KALSHI_PARQUET = EVAL_DIR / "disputes_kalshi.parquet"
