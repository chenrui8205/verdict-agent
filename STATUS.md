# Verdict — product status

*Resolution-risk intelligence for prediction markets. Read-only.*

Last updated: 2026-06-29

---

## What Verdict is, in plain English

When you bet on a prediction market ("Will Israel close its airspace by June 30?"),
there are really **two** risks. The obvious one: *will the event happen?* The
hidden one: *even if you're right about the world, will the market actually pay
you out cleanly — or will it get stuck in a messy, contested, ambiguous
resolution?*

That second risk is what Verdict scores. For any market it reads the fine print,
breaks it into atomic conditions, flags the clauses that create dispute exposure,
and emits a **0–100 resolution-risk score** with a calibrated probability that the
market resolves in a disputed/contested way.

It is **not** a trading venue. It never places orders, holds funds, or takes a
position. It only reads public data and scores. That boundary is deliberate and hard.

### The one idea that makes it work: score three layers, not one

A market's description doesn't stand alone — it's interpreted *through* a rulebook.
So Verdict always reasons over three layers together:

| Layer | What it is | Example |
|---|---|---|
| **L3** | the per-market text a trader reads | "resolves YES if Israel closes its airspace…" |
| **L2** | the pinned source / clarifications | UMA on-chain data naming a price source + snapshot time |
| **L1** | the platform rulebook | UMA's resolution framework; Kalshi's settlement rules |

The key insight: **a clause is only risky if it's ambiguous AND ungoverned.**
A vague-sounding clause that the rulebook silently resolves is *low* risk; a clause
the rulebook leaves open is *high* risk. Scoring the description alone gets this
wrong in both directions.

---

## What's built today

The project was built **eval-harness-first** — ground truth before any model.

| Milestone | Status | What works |
|---|---|---|
| **M0 — Eval harness** | ✅ Done | Two **real-data** corpora + metrics + layer-ablation + CI merge-gate |
| **M1 — Ingestion** | 🟡 Partial | Live read-only adapters for Polymarket (Gamma + on-chain UMA) and Kalshi; rulebook KB / scheduled polling are stubbed |
| **M2 — Decomposition + scoring** | 🔴 Stub | Heuristic (regex) feature extractor + calibrated logistic model. **The LLM is not wired yet.** |
| **M3 — Serving (API)** | ✅ Done (lite) | FastAPI REST: ranked feed, full verdict, conflicts, stats, live refresh. WebSocket + MCP server pending |
| **M4 — UI** | ✅ Done | React + TypeScript trader terminal over the API |

### Everything runs on real, public data — no synthetic rows, no API keys

- **Polymarket / UMA disputes**: market text from the Gamma API; the dispute label
  and pinned source read **directly from the chain** (Polygon) via the UMA oracle —
  a market is "disputed" if its proposal was challenged and sent to UMA's dispute vote.
- **Kalshi settlements**: settled markets from Kalshi's public API; "contested" =
  a voided contract or a settlement that strongly contradicted the market's price.

The two platforms don't share a dispute mechanism, so Verdict keeps **two separate
corpora, two models, two calibrations** — never one model across both.

---

## Does it work? (the honest numbers)

Disputes are *rare* (~1% of markets, 3–12% in the worst categories), so the goal is
**ranking and catching the rare disputed class**, not a good-looking average error.
Every model is evaluated on data held out from it (cross-validated).

**Polymarket / UMA — 1,087 markets, 28 real disputes (2.6% base rate)**

| | Verdict | random baseline |
|---|--:|--:|
| PR-AUC (rare-class ranking) | **0.407** | 0.026 |
| recall @ top-10% | **0.64** | 0.14 |
| ROC-AUC | 0.901 | 0.500 |

→ **~16× better than chance at surfacing disputes.** It catches 8 of 9 geopolitics
disputes and 4 of 4 product-release disputes in the riskiest 10% — while correctly
leaving crypto-price and sports markets alone.

**The three-layer thesis, measured** (does adding L2/L1 help?):

| scoring | PR-AUC |
|---|--:|
| base rate only | 0.063 |
| + L3 text | 0.374 |
| + L2 source | 0.382 |
| + L1 rulebook | **0.407** |

→ On Polymarket, **the thesis holds**: the source + rulebook layers add real signal.

**Kalshi — 6,000 markets, 54 contested settlements (0.9% base rate)**: PR-AUC 0.043
(~5× chance), but the L2/L1 layers add almost nothing (+0.003). That's an honest
day-one finding: nearly every Kalshi series already names a settlement source, so
that feature has no discriminating power yet. Kalshi needs better features before M2.

---

## Does it use an LLM? Is the LLM critical?

**Today: no LLM is used.** Scores come from a regex-based feature extractor feeding a
calibrated logistic-regression model. Zero model calls in the code.

**Is it critical? Yes — it's the load-bearing piece of the product, just not wired
yet.** The defensible part of Verdict is exactly the thing regex can't do:

- **semantic decomposition** of resolution text into atomic, testable conditions,
- **ambiguity detection** at the clause level,
- **mapping each clause to the governing rule** that resolves it (or flagging it ungoverned),
- **cross-layer conflict** detection (when the text and the rulebook disagree).

The architecture is deliberately split so the **LLM proposes features and
decompositions** while a **calibrated statistical model produces the probability** —
the LLM never free-emits the final number. That keeps every score grounded and
falsifiable against the real-dispute corpora.

So the right way to read the current state:
- The **pipeline, calibration, serving, and UI are production-shaped and LLM-free** —
  and the stub already beats baselines by ~16× on UMA.
- The **scores themselves are a v0 baseline.** They get genuinely good — and the moat
  (clause→rule mapping) becomes real — only when the LLM replaces the regex extractor
  in Milestone 2. That swap changes the *feature extractor*; the harness, metrics, and
  UI stay identical.

---

## What's next

1. **M2 — wire the LLM** (the big one): LangGraph pipeline that decomposes resolution
   text, tags each condition governed/ungoverned, and detects cross-layer conflicts —
   replacing the regex stub. This is where the scores get real.
2. **Strengthen the Kalshi features/label** so the three-layer thesis is testable there.
3. **Complete M1/M3**: rulebook change-watch + cache invalidation, WebSocket live
   re-scores, and the **MCP server** so trading agents can gate orders on a verdict.

---

## How to run it

```bash
uv sync                                              # Python deps
uv run python -m verdict.eval.build_kalshi           # build real corpora
uv run python -m verdict.eval.build_uma
uv run python -m verdict.eval.run --examples         # the eval report + ablation

npm --prefix web install && npm --prefix web run build   # build the UI (Node 18+)
uv run uvicorn verdict.serve.app:app --port 8000         # → http://localhost:8000
```

See [README.md](README.md) for details and [docs/DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md)
for exactly where every data point comes from.
