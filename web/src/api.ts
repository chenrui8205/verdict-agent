// Typed client for the Verdict read-only API (verdict/serve/app.py).

export type Platform = "polymarket" | "kalshi";
export type Band = "Clean" | "Watch" | "Elevated" | "Contested";

export interface MarketSummary {
  id: string;
  platform: Platform;
  question: string;
  category: string;
  score: number;
  band: Band;
  dispute_probability: number;
  cross_layer_conflict: boolean;
  yes_price: number | null;
  volume_usd: number | null;
  actual_disputed?: boolean | null;
}

export interface Condition {
  idx: number;
  text: string;
  type: string;
  status: "clear" | "ambiguous" | "unsourced";
  governed_by: string | null;
  span_start: number | null;
  span_end: number | null;
}

export interface GoverningLayers {
  L1: { name: string; detail: string; governance: number };
  L2: {
    name: string;
    pinned: boolean;
    pin_strength?: number;
    source: string;
  };
  L3: { name: string; chars: number };
}

export interface Calibration {
  corpus: string;
  category_base_rate: number;
  model_version: string;
  rules_version: string;
}

export interface Verdict extends MarketSummary {
  subscores: { ambiguity: number; governance_gap: number; dispute_model: number };
  l3_text: string;
  conditions: Condition[];
  risky_clauses: Condition[];
  governing_layers: GoverningLayers;
  calibration: Calibration;
}

export interface Stats {
  data_source: "live-open" | "resolved-backtest" | "none";
  n_markets: number;
  by_platform: Record<string, number>;
  by_band: Record<string, number>;
  n_conflicts: number;
  corpus_base_rates: Record<string, number>;
  model_version: string;
  rules_version: string;
  disclaimer: string;
}

export interface MarketQuery {
  platform?: Platform | "";
  min_score?: number;
  conflict?: boolean;
  sort?: "risk" | "volume";
  q?: string;
  limit?: number;
}

async function getJSON<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText} on ${url}`);
  return (await r.json()) as T;
}

export const api = {
  stats: () => getJSON<Stats>("/v1/stats"),
  markets: (qy: MarketQuery = {}) => {
    const p = new URLSearchParams();
    if (qy.platform) p.set("platform", qy.platform);
    if (qy.min_score != null) p.set("min_score", String(qy.min_score));
    if (qy.conflict) p.set("conflict", "true");
    if (qy.sort) p.set("sort", qy.sort);
    if (qy.q) p.set("q", qy.q);
    if (qy.limit) p.set("limit", String(qy.limit));
    return getJSON<MarketSummary[]>(`/v1/markets?${p.toString()}`);
  },
  risk: (id: string) => getJSON<Verdict>(`/v1/markets/${encodeURIComponent(id)}/risk`),
  refresh: async (poly = 300, kalshi = 300) => {
    const r = await fetch(`/v1/refresh?poly=${poly}&kalshi=${kalshi}`, { method: "POST" });
    if (!r.ok) throw new Error(`refresh failed: ${r.status}`);
    return r.json();
  },
};

export const bandColor = (b: Band): string =>
  ({ Clean: "#26a69a", Watch: "#f5c518", Elevated: "#ff9800", Contested: "#ef5350" }[b]);

export const fmtVol = (v: number | null): string => {
  if (v == null) return "—";
  if (v >= 1e9) return `$${(v / 1e9).toFixed(1)}B`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
  return `$${v.toFixed(0)}`;
};
