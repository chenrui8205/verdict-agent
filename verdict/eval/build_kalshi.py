"""Corpus B builder — Kalshi / ``kalshi_settlement`` (REAL data).

Kalshi has no oracle vote; resolution is a centralized determination under CFTC
oversight. "Dispute" is therefore a **settlement-source surprise**, a **void/N/A**
contract, or a published correction. The public API does not expose correction
history, so the observable label is:

    dispute_label = was_voided  OR  settlement_surprise(liquid market)

where a *surprise* is a liquid market whose result strongly contradicted its
pre-settlement consensus price. Joined to series-level settlement terms (L2) and
per-market Terms (L3). Writes eval/disputes_kalshi.parquet.

This is a different ground-truth notion than UMA disputes — hence a separate
corpus, separate features, separate calibration (never one model across both).
"""
from __future__ import annotations

import argparse

import pandas as pd

from verdict import config
from verdict.ingest.kalshi import KALSHI_CAT, KalshiClient
from verdict.schema import CorpusRow
from verdict.taxonomy import normalize_category

SURPRISE_TAU = 0.15  # "confidently wrong": yes@<=15c or no@>=85c on a liquid market


def _f(x, default=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def build(max_markets: int, out_path) -> pd.DataFrame:
    print(f"[kalshi] sampling up to {max_markets} diverse settled markets across the "
          f"series catalog…", flush=True)
    kc = KalshiClient()
    rows: list[dict] = []
    n_void = n_surprise = 0
    for m, terms, kcat in kc.iter_diverse_settled(max_markets):
        result = m.get("result")
        volume = _f(m.get("volume_fp")) or _f(m.get("volume")) or 0.0
        last_price = _f(m.get("last_price_dollars"))
        outcome = 1.0 if result == "yes" else (0.0 if result == "no" else None)

        was_voided = result not in ("yes", "no")
        surprise = False
        surprise_mag = None
        if outcome is not None and last_price is not None and volume > 0:
            surprise_mag = abs(outcome - last_price)
            surprise = (outcome == 1.0 and last_price <= SURPRISE_TAU) or (
                outcome == 0.0 and last_price >= 1 - SURPRISE_TAU)
        label = 1 if (was_voided or surprise) else 0
        n_void += int(was_voided)
        n_surprise += int(surprise)

        sources = terms.get("settlement_sources") or []
        named = bool(sources) and any((s or {}).get("name") for s in sources)
        rules = "\n".join(x for x in [m.get("rules_primary"), m.get("rules_secondary")] if x).strip()
        title = m.get("title") or m.get("yes_sub_title") or ""
        l3 = rules or title

        category = KALSHI_CAT.get(kcat) or normalize_category(title)
        l2 = {
            "settlement_sources": [{"name": (s or {}).get("name"), "url": (s or {}).get("url")}
                                   for s in sources],
            "named_source": named,
            "contract_terms_url": terms.get("contract_terms_url"),
            "frequency": terms.get("frequency"),
            "kalshi_category": kcat,
            "series_ticker": terms.get("ticker"),
            "tags": terms.get("tags"),
        }
        row = CorpusRow(
            market_id=m.get("ticker", ""),
            platform="kalshi",
            corpus="kalshi_settlement",
            category=category,
            question=title,
            l3_text=l3,
            l2_data=l2,
            proposed_value=None,
            final_value=outcome,
            dispute_label=label,
            settled_at=m.get("settlement_ts"),
            yes_price=last_price,
            volume_usd=volume,
            names_settlement_source=named,
            source_was_available=not was_voided,
            was_voided=was_voided,
            was_corrected=False,            # correction history not in public API
            expiration_extended=None,       # structural noise on Kalshi; intentionally unused
            settlement_surprise=surprise_mag,
        )
        rows.append(row.to_parquet_dict())
        if len(rows) % 1000 == 0:
            print(f"[kalshi]   {len(rows)} markets (void={n_void} surprise={n_surprise})",
                  flush=True)

    df = pd.DataFrame(rows)
    df.to_parquet(out_path, index=False)
    n_disp = int(df["dispute_label"].sum()) if len(df) else 0
    base = n_disp / len(df) if len(df) else 0.0
    print(f"\n[kalshi] wrote {len(df)} rows -> {out_path}", flush=True)
    print(f"[kalshi] disputes: {n_disp} (void={n_void}, surprise={n_surprise})  "
          f"base rate: {base:.3%}", flush=True)
    if len(df):
        g = df.groupby("category")["dispute_label"].agg(["size", "sum"]).sort_values(
            "sum", ascending=False)
        print("[kalshi] by category (n, disputes):", flush=True)
        print(g.to_string(), flush=True)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-markets", type=int, default=6000)
    ap.add_argument("--out", default=str(config.KALSHI_PARQUET))
    args = ap.parse_args()
    build(args.max_markets, args.out)


if __name__ == "__main__":
    main()
