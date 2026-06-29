"""Normalized schema shared by ingestion, the corpora, and the scorer.

The parquet corpora are the contract between M0 (this milestone) and the scorer.
Each row carries all three layers so the layer-ablation in ``eval/run.py`` can
toggle L3-only vs L3+L2 vs L3+L2+L1 without re-fetching anything.
"""
from __future__ import annotations

import json
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

Platform = Literal["polymarket", "kalshi"]
Corpus = Literal["uma_dvm", "kalshi_settlement"]


class CorpusRow(BaseModel):
    """One labeled, resolved market in a dispute corpus.

    Mirrors the ``dispute_corpus`` table but flattened for parquet, plus the
    feature-bearing fields the scorer reads. ``l2_data`` is stored as JSON text.
    """

    # identity
    market_id: str
    platform: Platform
    corpus: Corpus
    category: Optional[str] = None
    question: str = ""

    # the three layers
    l3_text: str = ""                     # L3 — per-market description / Terms
    l2_data: dict[str, Any] = Field(default_factory=dict)  # L2 — pinned source/terms
    # L1 (rulebook) is not per-row; it is retrieved by (platform, category) at score time.

    # ground truth
    proposed_value: Optional[float] = None
    final_value: Optional[float] = None
    dispute_label: int = 0                # 1 = disputed/contested, 0 = clean
    settled_at: Optional[str] = None      # ISO timestamp

    # market-structure context (features, not labels)
    yes_price: Optional[float] = None
    volume_usd: Optional[float] = None

    # --- platform-specific L2 signals (precomputed, real) ---
    # Polymarket / UMA
    ancillary_pins_source: Optional[bool] = None
    has_late_clarification: Optional[bool] = None
    uma_bond: Optional[float] = None
    # Kalshi
    names_settlement_source: Optional[bool] = None
    source_was_available: Optional[bool] = None
    was_voided: Optional[bool] = None
    was_corrected: Optional[bool] = None
    expiration_extended: Optional[bool] = None
    settlement_surprise: Optional[float] = None

    def to_parquet_dict(self) -> dict[str, Any]:
        d = self.model_dump()
        d["l2_data"] = json.dumps(d["l2_data"], ensure_ascii=False)
        return d


class Market:
    """Thin read accessor a scorer receives. Wraps a parquet row (dict)."""

    def __init__(self, row: dict[str, Any]):
        self._r = row
        l2 = row.get("l2_data")
        self.l2_data: dict[str, Any] = json.loads(l2) if isinstance(l2, str) and l2 else (l2 or {})

    def __getattr__(self, k: str) -> Any:  # passthrough to row columns
        try:
            return self._r[k]
        except KeyError as e:
            raise AttributeError(k) from e

    def get(self, k: str, default: Any = None) -> Any:
        return self._r.get(k, default)
