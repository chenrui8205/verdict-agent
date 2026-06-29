# Data provenance — everything in the corpora is REAL, from public sources

No synthetic markets, no fabricated labels, no API keys. Every row traces to a
public endpoint or the chain of record.

## Corpus A — Polymarket / `uma_dvm`  (`eval/disputes_uma.parquet`)

| Field | Source (real) |
|---|---|
| L3 `l3_text`, `question`, `category`, `volume_usd` | **Polymarket Gamma API** `GET /markets` (no auth). Paged by descending volume across date windows to bypass Gamma's ~2.5k offset cap and reach the diverse, high-stakes markets where disputes live. |
| L2 `l2_data.ancillary_text`, `source_pin_strength`, `p_mapping` | **On-chain UMA ancillary data** — `adapter.questions(questionID)` via a free Polygon `eth_call`. This is the data the OO request was made with (pins source/snapshot the human text often omits). |
| **Label** `dispute_label` | **On-chain** — `oo.getRequest(adapter, YES_OR_NO_QUERY, ts, ancillary)`; a non-zero `disputer` means the proposal was challenged and routed to the UMA DVM. The OO address is discovered live from the adapter's `optimisticOracle()` getter (the managed MOOv2), not assumed. |
| `proposed_value`, `final_value` | On-chain `getRequest` `proposedPrice` / `resolvedPrice`. |

Verified real disputes captured by the pipeline include *"MicroStrategy sells any
Bitcoin by May 31, 2026?"* and *"Will Zelenskyy wear a suit before July?"* — both
read back `disputer != 0` on chain.

Only point `eth_call`s are used (no archive `getLogs`) so it runs on free public
RPCs (`polygon-bor-rpc.publicnode.com`, `polygon.drpc.org`, `1rpc.io/matic`).
Adapters that purge `questions()` storage on resolve (e.g. the 2024 `0x2F5e…`
adapter) return empty and are skipped automatically.

## Corpus B — Kalshi / `kalshi_settlement`  (`eval/disputes_kalshi.parquet`)

| Field | Source (real) |
|---|---|
| L3 `l3_text` (Terms), `question`, `result`, `last_price` | **Kalshi public API** `api.elections.kalshi.com/trade-api/v2/markets?status=settled` (no auth). Sampled across the 11k-series catalog by category (round-robin) because the recent settled feed is ~99% automated `KXMVE*` combo markets. |
| L2 `l2_data.settlement_sources`, `named_source` | **Kalshi** `GET /series/{ticker}` settlement terms (e.g. CPI → *Bureau of Labor Statistics*). |
| **Label** `dispute_label` | `was_voided` (result ∉ {yes,no}) **or** `settlement_surprise` — a liquid market whose result strongly contradicted its pre-settlement consensus price (`yes@≤15c` / `no@≥85c`). |

**Why a different label than UMA, and why a separate corpus:** Kalshi has no oracle
vote — resolution is a centralized CFTC-overseen determination, and the public API
does not expose correction history. So "contested" is observed as void +
settlement-surprise, a *different ground-truth notion* than a UMA on-chain dispute.
The two corpora are never merged, never share a model, never share a calibration —
exactly as the build spec mandates.

## Leakage discipline

The scorer never sees anything derived from the resolved outcome: Polymarket
`yes_price` (the resolution value) and Kalshi `last_price` (which *defines* the
surprise label) are excluded from features. Predictions are out-of-fold
(StratifiedKFold), so every reported metric is on data held out from the model
that scored it.
