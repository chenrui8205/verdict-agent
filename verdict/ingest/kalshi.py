"""Kalshi ingestion (REAL data, read-only, no auth needed on the public host).

Provides the diverse, consequential single-market universe (Economics, Elections,
Weather, World, Crypto, …) and the series-level **settlement terms** (L2: named
source, contract terms). The most-recent settled feed is ~99% automated
multivariate combo markets (``KXMVE*``), so we sample across the series catalog by
category instead.
"""
from __future__ import annotations

import time
from typing import Iterator

import requests

from verdict import config

# Kalshi series category -> Verdict taxonomy bucket
KALSHI_CAT = {
    "Economics": "macro",
    "Financials": "macro",
    "Companies": "macro",
    "Commodities": "macro",
    "Climate and Weather": "weather",
    "Sports": "sports",
    "Elections": "politics-election",
    "Politics": "politics-election",
    "World": "geopolitics",
    "Crypto": "crypto-price",
    "Mentions": "mentions-social",
    "Social": "mentions-social",
    "Science and Technology": "product-release",
}


class KalshiClient:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = config.USER_AGENT
        self.base = config.KALSHI_API
        self._terms: dict[str, dict] = {}

    def _get(self, path: str, **params) -> dict:
        for attempt in range(4):
            try:
                r = self.s.get(f"{self.base}{path}", params=params, timeout=config.HTTP_TIMEOUT)
                if r.status_code == 429:
                    time.sleep(1.0 + attempt)
                    continue
                r.raise_for_status()
                return r.json()
            except Exception:
                time.sleep(0.5 * (attempt + 1))
        return {}

    def series_by_category(self) -> dict[str, list[str]]:
        """{category: [series_ticker, …]} excluding multivariate combo series."""
        out: dict[str, list[str]] = {}
        for x in self._get("/series").get("series", []):
            tk = x.get("ticker", "")
            if tk.startswith("KXMVE"):
                continue
            out.setdefault(x.get("category") or "Other", []).append(tk)
        return out

    def series_terms(self, series_ticker: str) -> dict:
        """L2: series-level settlement terms (named source, contract terms). Cached."""
        if series_ticker not in self._terms:
            j = self._get(f"/series/{series_ticker}")
            self._terms[series_ticker] = j.get("series", {}) or {}
        return self._terms[series_ticker]

    def settled_markets(self, series_ticker: str, cap: int = 80) -> list[dict]:
        out: list[dict] = []
        cursor = None
        while len(out) < cap:
            params = {"series_ticker": series_ticker, "status": "settled", "limit": 200}
            if cursor:
                params["cursor"] = cursor
            j = self._get("/markets", **params)
            ms = j.get("markets", [])
            if not ms:
                break
            out.extend(ms)
            cursor = j.get("cursor")
            if not cursor:
                break
            time.sleep(config.REQUEST_PAUSE_S)
        return out[:cap]

    def iter_diverse_settled(
        self, max_markets: int, per_series_cap: int = 60, per_category_series: int = 80
    ) -> Iterator[tuple[dict, dict, str]]:
        """Yield (market, series_terms, kalshi_category) across categories, round-robin
        so no single category dominates."""
        cats = self.series_by_category()
        queues = {c: list(tks[:per_category_series]) for c, tks in cats.items()}
        emitted = 0
        # round-robin across categories
        active = True
        while emitted < max_markets and active:
            active = False
            for cat, q in queues.items():
                if not q:
                    continue
                active = True
                st = q.pop(0)
                terms = self.series_terms(st)
                for m in self.settled_markets(st, cap=per_series_cap):
                    yield m, terms, cat
                    emitted += 1
                    if emitted >= max_markets:
                        return
