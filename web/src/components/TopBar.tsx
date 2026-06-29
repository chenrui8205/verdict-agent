import { Stats } from "../api";

export function TopBar({ stats, onRefresh, refreshing }: {
  stats: Stats | null; onRefresh: () => void; refreshing: boolean;
}) {
  const live = stats?.data_source === "live-open";
  return (
    <div className="topbar">
      <div className="brand">
        <h1><span className="accent">VER</span>DICT</h1>
        <span className="tag">resolution-risk intelligence · read-only</span>
      </div>
      {stats && (
        <span className={`src-badge ${live ? "src-live" : "src-backtest"}`}>
          {live ? "● live open markets" : "resolved backtest"}
        </span>
      )}
      <div className="stat-pills">
        {stats && (
          <>
            <span className="pill"><b>{stats.n_markets}</b> markets</span>
            <span className="pill"><b>{stats.n_conflicts}</b> conflicts</span>
            <span className="pill" title="UMA dispute base rate / Kalshi settlement base rate">
              base rate{" "}
              <b>{Object.entries(stats.corpus_base_rates)
                .map(([, r]) => `${(r * 100).toFixed(1)}%`)
                .join(" / ")}</b>
            </span>
            <span className="pill">{stats.model_version}</span>
            <button className="btn" onClick={onRefresh} disabled={refreshing}>
              {refreshing ? "fetching…" : "↻ refresh live"}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
