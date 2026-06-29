# Verdict

**Resolution-risk intelligence for prediction markets — read-only.**

Verdict scores the *resolution risk* of open prediction markets on **Polymarket**
and **Kalshi**: the probability a market resolves in a contested, ambiguous, or
disputed way rather than cleanly. It decomposes resolution text into atomic,
testable conditions, flags the clauses that create dispute exposure, and emits a
calibrated 0–100 risk score plus sub-scores.

> **Not a market maker, not a trading venue.** Verdict never places orders, holds
> inventory, custodies funds, or takes a position. It reads public market data +
> public oracle/dispute history and scores. That boundary is hard.

## The core modeling principle — score three layers, not one

A market's per-market `description` is **not self-contained**; it is interpreted
*through* a governing ruleset. Every market is scored across three layers jointly:

- **L1 — Platform rulebook** (slow-changing). Polymarket: UMA as Polymarket runs
  it today — **ManagedOptimisticOracleV2 (MOOv2)**, whitelisted proposers /
  open disputes, `YES_OR_NO_QUERY`, the p1/p2/p3/p4 mapping, the p4
  "unresolvable → 50/50" default, DVM as final adjudicator. Kalshi: the Rulebook
  + settlement/determination/correction/voiding rules under CFTC oversight.
- **L2 — Source + clarification layer** (dynamic). Polymarket: on-chain UMA
  **ancillary data** (often pins a snapshot time / price source the description
  omits) + the post-creation **clarification** stream. Kalshi: series-level
  settlement terms (named source, underlying, expiration).
- **L3 — Per-market text** (fast-changing). The `description` / Terms a trader reads.

Two consequences drive the engine:

1. **A clause is risky only if it is ambiguous _and_ ungoverned.** Each atomic
   condition is resolved against the rules and tagged `governed_by` or `ungoverned`.
2. **Cross-layer conflict is its own, higher-signal feature.** When per-market
   text and a governing layer point at different answers, that contradiction is
   among the strongest dispute predictors — and a single-layer model cannot
   represent it.

## Build order (strict)

This repo is built **eval-harness-first**:

- **M0 — Eval harness** (this v0): two **real-data** corpora + `eval/run.py`.
- M1 — Ingestion adapters (Gamma, Kalshi, on-chain UMA, rulebook KB).
- M2 — LangGraph decomposition + per-platform calibrated dispute model.
- M3 — FastAPI REST + WebSocket + MCP server.
- M4 — Trader-terminal UI over the API.

### Two platforms, two corpora, two calibrations

The platforms **do not share a dispute mechanism**, so they do not share a
ground-truth notion. Verdict builds two corpora and never trains/evals one model
across both:

- **Corpus A — `uma_dvm`** (Polymarket). Dispute = a UMA Optimistic Oracle
  proposal was **challenged** (`DisputePrice`) and sent to the DVM. Labels come
  from **on-chain Polygon logs** of the UMA OOv2, filtered to Polymarket's CTF
  adapter as requester; the on-chain **ancillary data** is the L2 pin.
- **Corpus B — `kalshi_settlement`** (Kalshi). There is no oracle vote; "dispute"
  means a **settlement-source surprise, a published correction, or a
  voided/`N/A` contract**. Labels come from Kalshi's public settlement history.

## Quickstart (M0)

```bash
# 0. deps (uv manages a local Python 3.11 + venv)
uv sync

# 1. build the two REAL-DATA corpora  ->  eval/disputes_{uma,kalshi}.parquet
uv run python -m verdict.eval.build_kalshi --max-markets 4000
uv run python -m verdict.eval.build_uma    --dispute-lookback-blocks 4000000

# 2. run the eval harness: PR-AUC / recall@k (primary), Brier (secondary),
#    always-base-rate / always-zero baselines, and the LAYER-ABLATION table
uv run python -m verdict.eval.run
```

`scripts/bootstrap_local.sh` provisions Postgres 16 + pgvector + Redis for the
later milestones (it degrades gracefully if Homebrew/OrbStack are absent — M0
needs neither).

## Run the app (REST API + trader-terminal UI)

The serving layer (M3) scores markets and the React/TypeScript UI (M4) renders
them. By default it scores **live open markets** (the real product surface);
if `data/live_markets.parquet` isn't present it falls back to the resolved
backtest so you can see the model flag the disputes it actually caught.

```bash
# 1. build the UI once (needs Node 18+; emits into verdict/serve/web_dist)
npm --prefix web install
npm --prefix web run build

# 2. start the API + UI (one process) and open http://localhost:8000
uv run uvicorn verdict.serve.app:app --port 8000

# 3. (optional) pull + score a fresh batch of live open markets
uv run python -m verdict.serve.live --poly 400 --kalshi 400
#    …or click "↻ refresh live" in the UI.
```

**Hot-reload dev mode** (Vite on :5173 proxies `/v1` to the API on :8000):

```bash
uv run uvicorn verdict.serve.app:app --port 8000     # terminal 1
npm --prefix web run dev                              # terminal 2 -> http://localhost:5173
```

### REST API (read-only)

| endpoint | what |
|---|---|
| `GET /v1/markets?platform=&min_score=&conflict=&sort=&q=` | ranked feed |
| `GET /v1/markets/{id}/risk` | full verdict — 3 layers, conditions, calibration |
| `GET /v1/conflicts` | cross-layer-conflict feed (highest signal) |
| `GET /v1/stats` | feed + model/rules summary |
| `POST /v1/refresh` | re-pull + re-score the live open-market feed |

The UI shows: a ranked market list with risk badges + conflict pips; a detail
panel with the L3 text **risky clauses highlighted inline**, the **L1/L2/L3
governing-rule stack** (and whether L2 is pinned), the atomic-condition breakdown
tagged **governed / ungoverned**, and the calibration block. It holds no business
logic — it only renders API responses.

## Guardrails (non-negotiable)

- **Read-only.** No order placement, custody, or inventory.
- **Score three layers, never one.** A clause is risky only if ambiguous **and**
  ungoverned. Cross-layer conflict + late clarifications are first-class features.
- **Disputes are rare (~1%); optimize the positive class.** Objective is
  PR-AUC / recall@k; Brier/ECE are calibration checks shown next to the
  always-base-rate and always-zero baselines.
- **No score without calibration.** Every score carries corpus + base rate +
  `model_version` + `rules_version`.
- **Eval gates merges.** A scoring change that regresses PR-AUC or recall@k on
  either corpus fails CI.
