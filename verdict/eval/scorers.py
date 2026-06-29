"""Scorers for the M0 eval loop.

Two pieces the prompt asks for:
  * ``BaseRateScorer``  — the required baseline: predicts the (train) category base rate.
  * ``LayeredScorer``   — the stub ``score(market)``: LLM-free engineered features fed
    to a **calibrated, class-weighted logistic** (the rare positive class is ~1%).
    Feature layers can be toggled (L3 / L2 / L1) so ``run.py`` can ablate them.

The LLM (M2) will *replace the feature extractor*, not the calibrated model: the
harness, the layering, and the metrics stay identical. Features are strictly
leakage-free — nothing derived from the resolved outcome (Polymarket ``yes_price``
is the resolution; the Kalshi surprise label is defined from ``last_price``) is used.
"""
from __future__ import annotations

import math
import re

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from verdict.schema import Market

# --- L3 text-ambiguity cues ---
_CUES = re.compile(
    r"\b(approximately|around|roughly|generally|substantial|significant|major|material|"
    r"reasonable|appropriate|credible|widely|consensus|discretion|deem(?:ed)?|subjective|"
    r"clearly|sole judgment|in the event of ambiguity|best of|most likely|relevant|"
    r"official|considered a)\b", re.I)
_DISCRETION = re.compile(
    r"\b(sole discretion|at the discretion|integrity committee|reserves the right|"
    r"final say|judgment of)\b", re.I)
_CONNECTIVES = re.compile(r"\b(and|or|unless|except|provided that|but not|including)\b", re.I)
_SUBJ_QUANT = re.compile(r"\b(many|several|most|few|some|a number of|majority|widely)\b", re.I)

# --- L1 per-(platform, category) rulebook-governance prior in [0,1] ---
# "how reliably does the platform's rulebook / proposer practice resolve this category"
_L1_PRIOR = {
    "polymarket": {
        "crypto-price": 0.80, "sports": 0.72, "weather": 0.70, "macro": 0.62,
        "politics-election": 0.50, "product-release": 0.42, "mentions-social": 0.35,
        "legal-event": 0.32, "geopolitics": 0.22, "other": 0.45,
    },
    "kalshi": {
        "macro": 0.85, "weather": 0.85, "crypto-price": 0.80, "sports": 0.70,
        "politics-election": 0.60, "product-release": 0.52, "mentions-social": 0.42,
        "legal-event": 0.45, "geopolitics": 0.40, "other": 0.50,
    },
}


def _txt_features(text: str) -> dict[str, float]:
    n = max(len(text), 1)
    cues = len(_CUES.findall(text))
    return {
        "amb_cue_rate": cues / math.sqrt(n),
        "has_discretion": 1.0 if _DISCRETION.search(text) else 0.0,
        "n_conditions": min(len(_CONNECTIVES.findall(text)), 25) / 25.0,
        "has_subjective_quantifier": 1.0 if _SUBJ_QUANT.search(text) else 0.0,
        "log_len": math.log1p(n) / 10.0,
    }


def extract_features(market: Market) -> dict[str, float]:
    """All engineered features (leakage-free), unified across platforms."""
    text = f"{market.get('question', '')} {market.get('l3_text', '')}"
    l2 = market.l2_data or {}
    platform = market.get("platform", "polymarket")
    category = market.get("category") or "other"

    f = _txt_features(text)
    f["log_volume"] = math.log1p(market.get("volume_usd") or 0.0) / 15.0

    # --- L2: source governance ---
    if platform == "polymarket":
        source_governed = float(l2.get("source_pin_strength", 0.0))
        is_vague = 1.0 if l2.get("is_vague_source") else 0.0
        has_5050 = 1.0 if l2.get("has_5050_default") else 0.0
        has_pmap = 1.0 if l2.get("has_p_mapping") else 0.0
    else:  # kalshi
        named = bool(l2.get("named_source"))
        source_governed = 1.0 if named else 0.0
        is_vague = 0.0 if named else 1.0
        has_5050 = 0.0
        has_pmap = 0.0
    f["source_governed"] = source_governed
    f["is_vague_source"] = is_vague
    f["has_late_clarification"] = 1.0 if market.get("has_late_clarification") else 0.0

    # --- L1: rulebook governance prior ---
    prior = _L1_PRIOR.get(platform, {}).get(category, 0.45)
    prior = min(1.0, prior + 0.08 * has_5050 + 0.05 * has_pmap)
    f["rulebook_governance"] = prior
    f["has_5050_default"] = has_5050
    return f


# feature names grouped by layer (BASE is always present: the calibration prior)
LAYERS = {
    "BASE": ["category_base_rate", "log_volume"],
    "L3": ["amb_cue_rate", "has_discretion", "n_conditions", "has_subjective_quantifier", "log_len"],
    "L2": ["source_governed", "is_vague_source", "has_late_clarification"],
    "L1": ["rulebook_governance", "has_5050_default"],
}
ABLATIONS = {
    "L3-only": ["BASE", "L3"],
    "L3+L2": ["BASE", "L3", "L2"],
    "L3+L2+L1": ["BASE", "L3", "L2", "L1"],
}


def _feature_names(layer_groups: list[str]) -> list[str]:
    names: list[str] = []
    for g in layer_groups:
        names.extend(LAYERS[g])
    return names


class BaseRateScorer:
    """Baseline: predict the train category base rate (the required reference scorer)."""

    def __init__(self):
        self.rates: dict[str, float] = {}
        self.global_rate = 0.0

    def fit(self, df):
        self.global_rate = float(df["dispute_label"].mean())
        self.rates = df.groupby("category")["dispute_label"].mean().to_dict()
        return self

    def predict_proba(self, markets: list[Market]) -> np.ndarray:
        return np.array([self.rates.get(m.get("category"), self.global_rate) for m in markets])


class LayeredScorer:
    """Class-weighted, standardized logistic over a chosen set of feature layers."""

    def __init__(self, layer_groups: list[str]):
        self.layer_groups = layer_groups
        self.feature_names = _feature_names(layer_groups)
        self.scaler = StandardScaler()
        self.clf = LogisticRegression(class_weight="balanced", max_iter=2000, C=1.0)
        self.base = BaseRateScorer()
        self.fallback = 0.0

    def _matrix(self, feats: list[dict], cats: list[str]) -> np.ndarray:
        rows = []
        for fe, cat in zip(feats, cats):
            fe = {**fe, "category_base_rate": self.base.rates.get(cat, self.base.global_rate)}
            rows.append([fe.get(n, 0.0) for n in self.feature_names])
        return np.asarray(rows, dtype=float)

    def fit(self, df):
        self.base.fit(df)
        self.fallback = float(df["dispute_label"].mean())
        feats = [extract_features(Market(r)) for r in df.to_dict("records")]
        X = self._matrix(feats, list(df["category"]))
        y = df["dispute_label"].to_numpy()
        if y.sum() == 0 or y.sum() == len(y):
            self.clf = None
            return self
        Xs = self.scaler.fit_transform(X)
        self.clf.fit(Xs, y)
        return self

    def predict_proba(self, markets: list[Market]) -> np.ndarray:
        if self.clf is None:
            return np.full(len(markets), self.fallback)
        feats = [extract_features(m) for m in markets]
        X = self._matrix(feats, [m.get("category") for m in markets])
        return self.clf.predict_proba(self.scaler.transform(X))[:, 1]


# ---- the stub score(market) deliverable (rich verdict shape) ----
def verdict(market: Market, scorer: LayeredScorer, base: BaseRateScorer) -> dict:
    """Full verdict for one market — the shape the API/MCP layer will serve.
    Decomposition into atomic conditions is heuristic here (LLM is M2)."""
    f = extract_features(market)
    p = float(scorer.predict_proba([market])[0])
    ambiguity = min(100, int(100 * (f["amb_cue_rate"] * 3 + f["has_discretion"] * 0.5
                                    + f["has_subjective_quantifier"] * 0.3)))
    governance_gap = int(100 * (1 - f["source_governed"]) * (0.5 + 0.5 * f["is_vague_source"]))
    dispute_model = int(100 * p)
    score = int(round(0.3 * ambiguity + 0.3 * governance_gap + 0.4 * dispute_model))
    return {
        "score": min(100, score),
        "subscores": {"ambiguity": ambiguity, "governance_gap": governance_gap,
                      "dispute_model": dispute_model},
        "dispute_probability": round(p, 4),
        "cross_layer_conflict": bool(f["is_vague_source"] and f["rulebook_governance"] > 0.6),
        "conditions": _decompose(market),
        "calibration": {
            "corpus": market.get("corpus"),
            "category_base_rate": round(base.rates.get(market.get("category"), base.global_rate), 4),
        },
    }


def _decompose(market: Market) -> list[dict]:
    """Heuristic clause split (placeholder for the M2 LangGraph Decompose node)."""
    text = market.get("l3_text", "") or ""
    parts = [s.strip() for s in re.split(r"(?<=[.;])\s+", text) if len(s.strip()) > 12][:6]
    l2 = market.l2_data or {}
    governed = (l2.get("source_pin_strength", 0) or 0) >= 0.5 or l2.get("named_source")
    out = []
    for i, p in enumerate(parts):
        ambiguous = bool(_CUES.search(p) or _DISCRETION.search(p))
        out.append({
            "idx": i, "text": p,
            "status": "ambiguous" if ambiguous else "clear",
            "governed_by": "L2 source pin" if governed else None,
        })
    return out
