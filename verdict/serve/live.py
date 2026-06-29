"""Fetch LIVE OPEN markets and normalize them for scoring (the real product surface:
"which open markets are at risk of a contested resolution right now").

Open Polymarket markets have no on-chain UMA request yet (it's initialized near
resolution), so L2 source-pin features are derived from the Gamma `description`
(which the on-chain ancillary is built from). Open Kalshi markets use live
series-level settlement terms (L2). No RPC calls -> fast. Writes
data/live_markets.parquet, which the API scores in-memory.
"""
from __future__ import annotations

import argparse
import json

import pandas as pd
import requests

from verdict import config
from verdict.ingest.kalshi import KALSHI_CAT, KalshiClient
from verdict.ingest.polymarket import ancillary_pins_source, parse_ancillary
from verdict.schema import CorpusRow
from verdict.taxonomy import normalize_category


def _f(x, d=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def fetch_polymarket(n: int) -> list[dict]:
    s = requests.Session()
    s.headers["User-Agent"] = config.USER_AGENT
    rows, offset = [], 0
    while len(rows) < n:
        r = s.get(f"{config.GAMMA_API}/markets",
                  params={"limit": 100, "offset": offset, "closed": "false",
                          "active": "true", "order": "volumeNum", "ascending": "false"},
                  timeout=config.HTTP_TIMEOUT)
        if not isinstance(r.json(), list) or not r.json():
            break
        rows.extend(r.json())
        offset += 100
    out = []
    for m in rows[:n]:
        desc = m.get("description", "") or ""
        feats = parse_ancillary(desc)  # L2 approximated from description for open markets
        prices = []
        try:
            prices = json.loads(m.get("outcomePrices") or "[]")
        except Exception:
            pass
        out.append(CorpusRow(
            market_id=str(m.get("id") or m.get("conditionId") or m.get("slug")),
            platform="polymarket", corpus="uma_dvm",
            category=normalize_category(m.get("question", ""), m.get("category"), desc),
            question=m.get("question", ""), l3_text=desc,
            l2_data={**feats, "ancillary_text": desc[:2000],
                     "resolution_source": m.get("resolutionSource") or "(none stated)"},
            settled_at=m.get("endDate"),
            yes_price=_f(prices[0]) if prices else _f(m.get("lastTradePrice")),
            volume_usd=_f(m.get("volumeNum")) or _f(m.get("volume")),
            ancillary_pins_source=ancillary_pins_source(feats),
            has_late_clarification=False, uma_bond=_f(m.get("umaBond")),
        ).to_parquet_dict())
    return out


def fetch_kalshi(n: int) -> list[dict]:
    kc = KalshiClient()
    cats = kc.series_by_category()
    queues = {c: list(t[:40]) for c, t in cats.items()}
    out = []
    active = True
    while len(out) < n and active:
        active = False
        for cat, q in queues.items():
            if not q or len(out) >= n:
                continue
            active = True
            st = q.pop(0)
            terms = kc.series_terms(st)
            sources = terms.get("settlement_sources") or []
            named = bool(sources) and any((x or {}).get("name") for x in sources)
            r = kc._get("/markets", series_ticker=st, status="open", limit=40)
            for m in r.get("markets", []):
                rules = "\n".join(x for x in [m.get("rules_primary"), m.get("rules_secondary")] if x).strip()
                title = m.get("title") or m.get("yes_sub_title") or ""
                out.append(CorpusRow(
                    market_id=m.get("ticker", ""), platform="kalshi", corpus="kalshi_settlement",
                    category=KALSHI_CAT.get(cat) or normalize_category(title),
                    question=title, l3_text=rules or title,
                    l2_data={"settlement_sources": [{"name": (x or {}).get("name"),
                                                     "url": (x or {}).get("url")} for x in sources],
                             "named_source": named, "series_ticker": st, "kalshi_category": cat},
                    settled_at=m.get("close_time"),
                    yes_price=_f(m.get("last_price_dollars")),
                    volume_usd=_f(m.get("volume_fp")) or _f(m.get("volume")),
                    names_settlement_source=named, source_was_available=None,
                ).to_parquet_dict())
                if len(out) >= n:
                    break
    return out


def build(n_poly: int, n_kalshi: int, out_path) -> pd.DataFrame:
    print(f"[live] fetching {n_poly} open Polymarket + {n_kalshi} open Kalshi markets…", flush=True)
    rows = fetch_polymarket(n_poly) + fetch_kalshi(n_kalshi)
    df = pd.DataFrame(rows)
    df.to_parquet(out_path, index=False)
    print(f"[live] wrote {len(df)} open markets -> {out_path}", flush=True)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--poly", type=int, default=400)
    ap.add_argument("--kalshi", type=int, default=400)
    ap.add_argument("--out", default=str(config.DATA_DIR / "live_markets.parquet"))
    args = ap.parse_args()
    build(args.poly, args.kalshi, args.out)


if __name__ == "__main__":
    main()
