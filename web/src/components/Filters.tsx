import { MarketQuery, Platform } from "../api";

export interface FilterState {
  platform: Platform | "";
  minScore: number;
  conflict: boolean;
  sort: "risk" | "volume";
  q: string;
}

export function Filters({ state, onChange }: {
  state: FilterState; onChange: (s: FilterState) => void;
}) {
  const set = (patch: Partial<FilterState>) => onChange({ ...state, ...patch });
  const platforms: Array<[string, Platform | ""]> = [
    ["All", ""], ["Polymarket", "polymarket"], ["Kalshi", "kalshi"],
  ];
  return (
    <div className="filters">
      <div className="seg">
        {platforms.map(([label, val]) => (
          <button key={label} className={state.platform === val ? "on" : ""}
            onClick={() => set({ platform: val })}>{label}</button>
        ))}
      </div>
      <label>
        min risk <b style={{ color: "var(--text)" }}>{state.minScore}</b>
        <input type="range" min={0} max={100} value={state.minScore}
          onChange={(e) => set({ minScore: Number(e.target.value) })} />
      </label>
      <label className="chk">
        <input type="checkbox" checked={state.conflict}
          onChange={(e) => set({ conflict: e.target.checked })} />
        cross-layer conflicts only
      </label>
      <div className="seg">
        {(["risk", "volume"] as const).map((s) => (
          <button key={s} className={state.sort === s ? "on" : ""}
            onClick={() => set({ sort: s })}>by {s}</button>
        ))}
      </div>
      <input type="search" placeholder="search questions…" value={state.q}
        onChange={(e) => set({ q: e.target.value })} />
    </div>
  );
}

export const toQuery = (s: FilterState): MarketQuery => ({
  platform: s.platform || undefined,
  min_score: s.minScore,
  conflict: s.conflict || undefined,
  sort: s.sort,
  q: s.q || undefined,
  limit: 300,
});
