"""Shared resolution-condition category taxonomy.

Base rates differ wildly by category (crypto-price ~0; geopolitics/policy 3-5%),
so every corpus row is normalized into one bucket. This is part of the moat
(the per-category calibration data), kept platform-agnostic.
"""
from __future__ import annotations

import re

CATEGORIES = [
    "crypto-price",
    "product-release",
    "legal-event",
    "weather",
    "sports",
    "macro",
    "geopolitics",
    "politics-election",
    "mentions-social",
    "other",
]

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("crypto-price", re.compile(r"\b(bitcoin|btc|ethereum|eth|solana|sol|xrp|dogecoin|"
                                r"\$?\d[\d,]*\s*(usd)?\s*(by|on|above|below|reach)|fdv|"
                                r"market cap|all-time high|ath|price of|hit \$)\b", re.I)),
    ("weather", re.compile(r"\b(temperature|rain|snow|hurricane|storm|degrees|weather|"
                           r"nws|noaa|climate)\b", re.I)),
    ("sports", re.compile(r"\b(nba|nfl|mlb|nhl|premier league|champions league|world cup|"
                          r"super bowl|win the|defeat|vs\.?|match|game|playoffs|finals|"
                          r"ufc|f1|grand prix|tennis|open)\b", re.I)),
    ("product-release", re.compile(r"\b(launch|release|ship|announce|unveil|gpt-|model|"
                                   r"airdrop|mainnet|token launch|tge|listing)\b", re.I)),
    ("legal-event", re.compile(r"\b(indict|convict|guilty|lawsuit|sue|court|ruling|sec |"
                               r"settlement|sentenced|charged|verdict|appeal|supreme court|"
                               r"pardon)\b", re.I)),
    ("macro", re.compile(r"\b(fed|fomc|interest rate|cpi|inflation|gdp|unemployment|"
                         r"recession|rate cut|rate hike|jobs report|jerome powell)\b", re.I)),
    ("geopolitics", re.compile(r"\b(ceasefire|war|invade|invasion|sanction|nuclear|"
                               r"missile|troops|annex|coup|treaty|nato|peace deal|"
                               r"ukraine|russia|israel|gaza|iran|china|taiwan)\b", re.I)),
    ("politics-election", re.compile(r"\b(election|president|nominee|primary|poll|votes|"
                                     r"electoral|senate|congress|governor|cabinet|"
                                     r"resign|impeach|approval rating)\b", re.I)),
    ("mentions-social", re.compile(r"\b(tweet|posts?|mentions?|say the word|number of times|"
                                   r"followers|how many times)\b", re.I)),
]

_GAMMA_HINTS = {
    "crypto": "crypto-price",
    "sports": "sports",
    "politics": "politics-election",
    "us-current-affairs": "politics-election",
    "pop-culture": "other",
    "business": "macro",
    "science": "other",
}


def normalize_category(question: str, raw_category: str | None = None,
                       extra_text: str = "") -> str:
    text = f"{question} {extra_text}"
    for cat, pat in _PATTERNS:
        if pat.search(text):
            return cat
    if raw_category:
        rc = raw_category.strip().lower()
        for hint, cat in _GAMMA_HINTS.items():
            if hint in rc:
                return cat
    return "other"
