"""The Milestone-0 eval harness.

Given any scoring function ``f(market) -> {dispute_probability, …}``, reports
**per corpus** (UMA and Kalshi are evaluated separately — different ground truth):

  * Primary (rare-class ranking): PR-AUC, recall@5%, recall@10%
  * Secondary: ROC-AUC, Brier, ECE  — with always-base-rate / always-zero baselines
    printed alongside so a deceptively-good Brier can't hide a useless ranker
  * Per-category base rates (rates differ wildly by category)
  * Layer ablation: BaseRate / L3-only / L3+L2 / L3+L2+L1 in PR-AUC + recall@k

Predictions are out-of-fold from StratifiedKFold, so every metric is on data held
out from the model that scored it. ``--check`` gates merges: fail if PR-AUC or
recall@k regresses vs eval/baseline_metrics.json on *either* corpus.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

import numpy as np
import pandas as pd
from rich.console import Console
from rich.table import Table
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold

from verdict import config
from verdict.eval.scorers import ABLATIONS, BaseRateScorer, LayeredScorer, verdict
from verdict.schema import Market

MODEL_VERSION = "stub-logistic@0.0.1"
RULES_VERSION = "uma-moov2+kalshi-rulebook@2026-06"
console = Console()


# ---------- metrics ----------
def recall_at_k(y: np.ndarray, p: np.ndarray, k: float) -> float:
    n_pos = int(y.sum())
    if n_pos == 0:
        return float("nan")
    n = max(1, math.ceil(k * len(y)))
    top = np.argsort(-p)[:n]
    return float(y[top].sum()) / n_pos


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for i in range(bins):
        m = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if m.sum():
            e += abs(p[m].mean() - y[m].mean()) * m.sum() / len(y)
    return float(e)


def metric_block(y: np.ndarray, p: np.ndarray) -> dict:
    out = {
        "pr_auc": float(average_precision_score(y, p)) if y.sum() else float("nan"),
        "recall@5%": recall_at_k(y, p, 0.05),
        "recall@10%": recall_at_k(y, p, 0.10),
        "brier": float(brier_score_loss(y, p)),
        "ece": ece(y, p),
    }
    try:
        out["roc_auc"] = float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else float("nan")
    except ValueError:
        out["roc_auc"] = float("nan")
    return out


# ---------- out-of-fold prediction ----------
def oof_predict(df: pd.DataFrame, make_scorer, n_splits: int) -> np.ndarray:
    y = df["dispute_label"].to_numpy()
    p = np.zeros(len(df))
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=7)
    markets = [Market(r) for r in df.to_dict("records")]
    for tr, te in skf.split(df, y):
        scorer = make_scorer().fit(df.iloc[tr])
        p[te] = scorer.predict_proba([markets[i] for i in te])
    return p


def evaluate_corpus(path, title: str) -> dict | None:
    if not path or not __import__("os").path.exists(path):
        console.print(f"[yellow]· {title}: {path} not found — run the builder first.[/]")
        return None
    df = pd.read_parquet(path).reset_index(drop=True)
    y = df["dispute_label"].to_numpy().astype(int)
    n, n_pos = len(df), int(y.sum())
    base = n_pos / n if n else 0.0
    n_splits = max(2, min(5, n_pos)) if n_pos >= 2 else 0

    console.rule(f"[bold]{title}[/]  ({df['corpus'].iloc[0]})")
    console.print(f"markets={n}  disputes={n_pos}  base_rate={base:.3%}  "
                  f"folds={n_splits or 'n/a'}  model={MODEL_VERSION}  rules={RULES_VERSION}")
    if n_pos < 2:
        console.print("[red]too few positives to evaluate ranking — widen the corpus.[/]")
        return {"base_rate": base, "n": n, "n_pos": n_pos}

    # ablation models (OOF)
    abl_metrics: dict[str, dict] = {}
    preds: dict[str, np.ndarray] = {}
    for name, groups in ABLATIONS.items():
        p = oof_predict(df, lambda g=groups: LayeredScorer(g), n_splits)
        preds[name] = p
        abl_metrics[name] = metric_block(y, p)
    p_base = oof_predict(df, BaseRateScorer, n_splits)
    abl_metrics["BaseRate"] = metric_block(y, p_base)

    # constant baselines (the Brier trap)
    p_const = np.full(n, base)
    p_zero = np.zeros(n)
    base_rate_m = metric_block(y, p_const)
    zero_m = {**metric_block(y, p_zero), "pr_auc": base}  # AP of constant == base rate

    # --- primary block with baselines alongside ---
    main = "L3+L2+L1"
    t = Table(title="Primary (rare-class) + secondary, with baselines", title_style="bold")
    for c in ["scorer", "PR-AUC", "recall@5%", "recall@10%", "ROC-AUC", "Brier", "ECE"]:
        t.add_column(c, justify="right" if c != "scorer" else "left")

    def row(label, m, style=""):
        t.add_row(label,
                  f"{m['pr_auc']:.3f}", f"{m['recall@5%']:.2f}", f"{m['recall@10%']:.2f}",
                  f"{m.get('roc_auc', float('nan')):.3f}", f"{m['brier']:.4f}", f"{m['ece']:.4f}",
                  style=style)
    row(f"Verdict ({main})", abl_metrics[main], "bold green")
    row("baseline: always-base-rate", base_rate_m, "dim")
    row("baseline: always-zero", zero_m, "dim")
    console.print(t)
    console.print(f"[dim]↑ always-zero Brier={zero_m['brier']:.4f} looks 'great' on a "
                  f"{base:.1%} base rate — that's the trap; PR-AUC={zero_m['pr_auc']:.3f} exposes it.[/]")

    # --- layer ablation table (the thesis) ---
    at = Table(title="Layer ablation — does L2 (source) / L1 (rulebook) move the rare class?",
               title_style="bold")
    for c in ["config", "PR-AUC", "Δ PR-AUC", "recall@5%", "recall@10%"]:
        at.add_column(c, justify="right" if c != "config" else "left")
    order = ["BaseRate", "L3-only", "L3+L2", "L3+L2+L1"]
    prev = None
    for name in order:
        m = abl_metrics[name]
        d = "" if prev is None else f"{m['pr_auc'] - prev:+.3f}"
        at.add_row(name, f"{m['pr_auc']:.3f}", d, f"{m['recall@5%']:.2f}", f"{m['recall@10%']:.2f}",
                   style="bold green" if name == "L3+L2+L1" else "")
        prev = m["pr_auc"]
    console.print(at)
    lift = abl_metrics["L3+L2+L1"]["pr_auc"] - abl_metrics["L3-only"]["pr_auc"]
    verdict_txt = ("[green]L2+L1 add rare-class signal — thesis holds.[/]" if lift > 0.01
                   else "[yellow]L2+L1 do not clearly help on this corpus — thesis needs review.[/]")
    console.print(f"PR-AUC lift from adding L2+L1 over L3-only: [bold]{lift:+.3f}[/]  {verdict_txt}")

    # --- per-category base rates + capture in top 10% ---
    ct = Table(title="Per-category base rates + disputes captured in Verdict top-10%",
               title_style="bold")
    for c in ["category", "n", "disputes", "base_rate", "caught@10%"]:
        ct.add_column(c, justify="right" if c != "category" else "left")
    p_main = preds[main]
    top10 = set(np.argsort(-p_main)[:max(1, math.ceil(0.10 * n))])
    for cat, g in df.groupby("category"):
        idx = g.index.to_numpy()
        d = int(y[idx].sum())
        caught = int(sum(1 for i in idx if i in top10 and y[i] == 1))
        ct.add_row(cat, str(len(idx)), str(d), f"{d/len(idx):.2%}",
                   f"{caught}/{d}" if d else "—")
    console.print(ct)

    return {"corpus": str(df["corpus"].iloc[0]), "n": n, "n_pos": n_pos, "base_rate": base,
            "ablation": abl_metrics, "main": abl_metrics[main]}


def show_examples(path, n: int = 3):
    """Demonstrate the stub score(market) verdict shape on the riskiest markets."""
    import os
    if not path or not os.path.exists(path):
        return
    df = pd.read_parquet(path).reset_index(drop=True)
    if df["dispute_label"].sum() < 2:
        return
    s = LayeredScorer(["BASE", "L3", "L2", "L1"]).fit(df)
    base = BaseRateScorer().fit(df)
    markets = [Market(r) for r in df.to_dict("records")]
    p = s.predict_proba(markets)
    console.rule(f"[bold]Sample verdicts — {df['corpus'].iloc[0]} (stub score(market))[/]")
    for i in np.argsort(-p)[:n]:
        m = markets[i]
        v = verdict(m, s, base)
        flag = "‼ DISPUTED" if df["dispute_label"].iloc[i] == 1 else ""
        console.print(f"[bold]{m.get('question','')[:90]}[/] {flag}")
        console.print(f"  score={v['score']}  p_dispute={v['dispute_probability']}  "
                      f"subscores={v['subscores']}  conflict={v['cross_layer_conflict']}  "
                      f"calib={v['calibration']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uma", default=str(config.UMA_PARQUET))
    ap.add_argument("--kalshi", default=str(config.KALSHI_PARQUET))
    ap.add_argument("--check", action="store_true", help="CI gate vs baseline_metrics.json")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--examples", action="store_true")
    args = ap.parse_args()

    results = {
        "uma_dvm": evaluate_corpus(args.uma, "Corpus A — Polymarket / UMA DVM"),
        "kalshi_settlement": evaluate_corpus(args.kalshi, "Corpus B — Kalshi settlement"),
    }
    if args.examples:
        show_examples(args.uma)
        show_examples(args.kalshi)

    baseline_path = config.EVAL_DIR / "baseline_metrics.json"
    summary = {k: (v.get("main") if v else None) for k, v in results.items()}
    if args.update_baseline:
        baseline_path.write_text(json.dumps(summary, indent=2))
        console.print(f"[green]wrote baseline -> {baseline_path}[/]")
    elif args.check and baseline_path.exists():
        ok = True
        prev = json.loads(baseline_path.read_text())
        for corpus, m in summary.items():
            pm = prev.get(corpus)
            if not (m and pm):
                continue
            for metric in ("pr_auc", "recall@5%", "recall@10%"):
                if m[metric] + 1e-6 < pm[metric]:
                    console.print(f"[red]REGRESSION {corpus}.{metric}: "
                                  f"{m[metric]:.3f} < {pm[metric]:.3f}[/]")
                    ok = False
        if not ok:
            sys.exit(1)
        console.print("[green]CI gate: no PR-AUC / recall@k regression on either corpus.[/]")


if __name__ == "__main__":
    main()
