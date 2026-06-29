"""Polymarket ingestion: Gamma API (L3 metadata + description) and parsing of the
on-chain UMA ancillary data (L2 pinned source) fetched via :mod:`verdict.ingest.uma`.
Read-only; no auth needed.
"""
from __future__ import annotations

import re
import time
from typing import Iterator

import requests

from verdict import config

# concrete, checkable resolution sources -> "governed" / low-risk when present
_AUTH_SOURCES = re.compile(
    r"\b(cme cf|coinbase|binance|kraken|bitstamp|chainlink|coingecko|coinmarketcap|"
    r"national weather service|nws|noaa|associated press|reuters|bloomberg|espn|"
    r"federal reserve|fomc|bls\.gov|bureau of labor|sec\.gov|whitehouse\.gov|fec\.gov|"
    r"ballotpedia|official .* (statement|certification|results?)|tradingview)\b", re.I)
# vague / discretionary language -> "ungoverned" / high-risk
_VAGUE = re.compile(
    r"\b(most liquid price source|sole discretion|at the discretion|any credible|"
    r"generally (recognized|accepted)|publicly available|a consensus of|credible reporting|"
    r"reasonable judgment|deemed|widely reported)\b", re.I)
_SNAPSHOT = re.compile(r"\b\d{1,2}:\d{2}\s*(?:[ap]m)?\s*(?:et|est|edt|utc|gmt|pt|pst)\b", re.I)
_NUM = r"([0-9]+(?:\.[0-9]+)?)"
_P_MAP = re.compile(rf"res_data:\s*p1:\s*{_NUM},\s*p2:\s*{_NUM},\s*p3:\s*{_NUM}", re.I)
_FIFTY = re.compile(r"(unknown/50-?50|50-?50|unresolvable)", re.I)


def parse_ancillary(text: str) -> dict:
    """Structured L2 features from on-chain UMA ancillary data."""
    has_concrete = bool(_AUTH_SOURCES.search(text))
    has_snapshot = bool(_SNAPSHOT.search(text))
    has_url = bool(re.search(r"https?://(?!x\.com|twitter\.com|polygonscan\.com)", text, re.I))
    is_vague = bool(_VAGUE.search(text))
    strength = 0.0
    strength += 0.50 if has_concrete else 0.0
    strength += 0.30 if has_snapshot else 0.0
    strength += 0.20 if has_url else 0.0
    strength -= 0.40 if is_vague else 0.0
    strength = max(0.0, min(1.0, strength))
    pm = _P_MAP.search(text)
    return {
        "source_pin_strength": round(strength, 3),
        "has_concrete_source": has_concrete,
        "has_snapshot_time": has_snapshot,
        "is_vague_source": is_vague,
        "has_p_mapping": bool(pm),                       # L1: UMIP p1/p2/p3 mapping present
        "has_5050_default": bool(_FIFTY.search(text)),   # L1: p4 unresolvable->50/50 governed
        "p_mapping": [float(pm.group(i)) for i in (1, 2, 3)] if pm else None,
        "ancillary_len": len(text),
    }


def ancillary_pins_source(features: dict) -> bool:
    return features.get("source_pin_strength", 0.0) >= 0.5


class GammaClient:
    """Read-only Polymarket Gamma client."""

    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = config.USER_AGENT

    def _page_window(self, params: dict, per_window_cap: int) -> Iterator[dict]:
        """Page offset within one query window until exhausted / Gamma's offset cap
        (returns a non-list error string) / the per-window cap."""
        offset = 0
        got = 0
        while got < per_window_cap:
            try:
                r = self.s.get(f"{config.GAMMA_API}/markets",
                               params={**params, "limit": 100, "offset": offset},
                               timeout=config.HTTP_TIMEOUT)
                r.raise_for_status()
                rows = r.json()
            except Exception:
                time.sleep(0.8)
                break
            if not isinstance(rows, list) or not rows:   # empty or offset-cap error string
                break
            for m in rows:
                yield m
            got += len(rows)
            offset += 100
            time.sleep(config.REQUEST_PAUSE_S)

    def iter_resolved_markets(
        self, max_markets: int, adapters: set[str] | None = None,
        start_date: str = "2024-04-01", window_days: int = 45,
        per_window_cap: int = 600,
    ) -> Iterator[dict]:
        """Yield resolved markets (with a UMA questionID + non-empty resolvedBy),
        highest-volume first, walking **date windows** to bypass Gamma's ~2.5k global
        offset cap. Defaults to 2024-present — the diverse, high-stakes markets traders
        trade and where disputes concentrate (recent-ordered sampling is ~90% automated
        crypto-price markets that never dispute)."""
        from datetime import datetime, timedelta, timezone
        adapter_filter = {a.lower() for a in adapters} if adapters else None
        seen = 0
        seen_qids: set[str] = set()
        start = datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        win = start
        while win < now and seen < max_markets:
            win_end = min(win + timedelta(days=window_days), now)
            params = {
                "closed": "true", "order": "volumeNum", "ascending": "false",
                "end_date_min": win.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end_date_max": win_end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            for m in self._page_window(params, per_window_cap):
                qid = (m.get("questionID") or "").strip()
                rb = (m.get("resolvedBy") or "").lower()
                if not qid or qid == "0x" or not rb or qid in seen_qids:
                    continue
                if adapter_filter is not None and rb not in adapter_filter:
                    continue
                seen_qids.add(qid)
                yield m
                seen += 1
                if seen >= max_markets:
                    return
            win = win_end
