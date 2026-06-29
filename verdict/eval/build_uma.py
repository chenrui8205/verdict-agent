"""Corpus A builder — Polymarket / ``uma_dvm`` (REAL data).

Pipeline (all read-only, no API keys):
  Gamma  -> resolved markets (L3 description, category, questionID)
  chain  -> adapter.questions(qid)  : requestTimestamp + on-chain ancillary (L2)
  chain  -> oo.getRequest(...)      : disputer (LABEL), proposed/resolved value

Dispute label = the UMA proposal was challenged (non-zero disputer -> DVM vote).
Writes eval/disputes_uma.parquet.
"""
from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

from verdict import config
from verdict.ingest.polymarket import GammaClient, ancillary_pins_source, parse_ancillary
from verdict.ingest.uma import UMAChain
from verdict.schema import CorpusRow
from verdict.taxonomy import normalize_category


def _f(x, default=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def build(max_markets: int, out_path) -> pd.DataFrame:
    print(f"[uma] collecting up to {max_markets} resolved Polymarket markets from Gamma "
          f"(by volume; diverse + dispute-prone)…", flush=True)
    gamma = GammaClient()
    markets: dict[str, dict] = {}
    by_adapter: dict[str, list[str]] = {}
    for m in gamma.iter_resolved_markets(max_markets, adapters=None):
        qid = m["questionID"]
        markets[qid] = m
        by_adapter.setdefault(m["resolvedBy"].lower(), []).append(qid)
        if len(markets) % 1000 == 0:
            print(f"[uma]   collected {len(markets)}…", flush=True)
    print(f"[uma] {len(markets)} candidates across {len(by_adapter)} adapters; "
          f"reading on-chain (batched per adapter)…", flush=True)

    questions: dict[str, tuple[int, bytes]] = {}
    requests_by_qid: dict[str, dict] = {}
    oo_by_qid: dict[str, str] = {}
    B = 600
    for adapter, qids in sorted(by_adapter.items(), key=lambda kv: -len(kv[1])):
        try:
            chain = UMAChain(adapter=adapter)
            oo = chain.optimistic_oracle()
        except Exception as e:
            print(f"[uma]   adapter {adapter[:12]} skipped (no OO getter: {e})", flush=True)
            continue
        aq: dict[str, tuple[int, bytes]] = {}
        for i in range(0, len(qids), B):
            before = len(aq)
            aq.update(chain.fetch_questions(qids[i:i + B]))
            # early-abort adapters that purge storage on resolve (questions() empty)
            if i == 0 and (len(aq) - before) < max(2, 0.02 * min(B, len(qids))):
                print(f"[uma]   adapter {adapter[:12]} purges storage "
                      f"({len(aq)}/{min(B, len(qids))} populated) — skipping", flush=True)
                break
        items = [(q, ts, anc) for q, (ts, anc) in aq.items()]
        if not items:
            continue
        ar: dict[str, dict] = {}
        for i in range(0, len(items), B):
            ar.update(chain.fetch_requests(items[i:i + B]))
        questions.update(aq)
        requests_by_qid.update(ar)
        for q in ar:
            oo_by_qid[q] = oo
        nd = sum(1 for v in ar.values() if v["disputed"])
        print(f"[uma]   adapter {adapter[:12]} oo={oo[:10]} cand={len(qids)} "
              f"read={len(ar)} disputes={nd}", flush=True)

    rows: list[dict] = []
    n_disputed = 0
    for qid, req in requests_by_qid.items():
        m = markets[qid]
        ts, anc = questions[qid]
        anc_text = anc.decode("utf-8", errors="replace")
        feats = parse_ancillary(anc_text)
        question = m.get("question", "")
        category = normalize_category(question, m.get("category"), anc_text)
        l2 = {
            **feats,
            "ancillary_text": anc_text[:4000],
            "optimistic_oracle": oo_by_qid[qid],
            "resolved_by": m.get("resolvedBy"),
            "request_timestamp": ts,
            "proposer": req["proposer"],
        }
        label = 1 if req["disputed"] else 0
        n_disputed += label
        prices = []
        try:
            prices = json.loads(m.get("outcomePrices") or "[]")
        except Exception:
            pass
        row = CorpusRow(
            market_id=qid,
            platform="polymarket",
            corpus="uma_dvm",
            category=category,
            question=question,
            l3_text=m.get("description", "") or "",
            l2_data=l2,
            proposed_value=req["proposed_price"],
            final_value=req["resolved_price"],
            dispute_label=label,
            settled_at=m.get("endDate") or m.get("closedTime"),
            yes_price=_f(prices[0]) if prices else None,
            volume_usd=_f(m.get("volumeNum")) or _f(m.get("volume")),
            ancillary_pins_source=ancillary_pins_source(feats),
            has_late_clarification=False,  # live clarification stream wired in M1
            uma_bond=_f(m.get("umaBond")),
        )
        rows.append(row.to_parquet_dict())

    df = pd.DataFrame(rows)
    df.to_parquet(out_path, index=False)
    base = n_disputed / len(df) if len(df) else 0.0
    print(f"\n[uma] wrote {len(df)} rows -> {out_path}", flush=True)
    print(f"[uma] disputes: {n_disputed}  base rate: {base:.3%}", flush=True)
    if len(df):
        print("[uma] by category (n, disputes):", flush=True)
        g = df.groupby("category")["dispute_label"].agg(["size", "sum"]).sort_values(
            "sum", ascending=False)
        print(g.to_string(), flush=True)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-markets", type=int, default=5000)
    ap.add_argument("--out", default=str(config.UMA_PARQUET))
    args = ap.parse_args()
    df = build(args.max_markets, args.out)
    if df["dispute_label"].sum() == 0:
        print("[uma] WARNING: zero disputes found — widen --max-markets.", file=sys.stderr)


if __name__ == "__main__":
    main()
