import { bandColor, fmtVol, Verdict } from "../api";
import { HighlightedText } from "./HighlightedText";
import { RiskGauge } from "./RiskGauge";

const SUB_COLORS: Record<string, string> = {
  ambiguity: "#f5c518",
  governance_gap: "#ff9800",
  dispute_model: "#ef5350",
};

export function DetailPanel({ v, loading }: { v: Verdict | null; loading: boolean }) {
  if (loading) return <div className="detail loading">Scoring…</div>;
  if (!v)
    return (
      <div className="detail empty">
        Select a market to see its resolution-risk verdict across all three layers.
      </div>
    );

  const gl = v.governing_layers;
  return (
    <div className="detail">
      <div className="detail-head">
        <div>
          <div className="detail-q">{v.question}</div>
          <div className="detail-sub">
            <span style={{ color: v.platform === "polymarket" ? "#8b5cf6" : "#38bdf8" }}>
              {v.platform === "polymarket" ? "Polymarket / UMA" : "Kalshi"}
            </span>
            <span>· {v.category}</span>
            <span>· vol {fmtVol(v.volume_usd)}</span>
            {v.yes_price != null && <span>· YES {(v.yes_price * 100).toFixed(0)}¢</span>}
            <span>· id {v.id}</span>
          </div>
        </div>
        <RiskGauge score={v.score} band={v.band} p={v.dispute_probability} />
      </div>

      {v.cross_layer_conflict && (
        <div className="conflict-banner">
          ⚡ <b>Cross-layer conflict.</b> The per-market text and a governing layer point at
          different answers. Edge may be real, but resolution is closer to a coin-flip — gate
          orders accordingly.
        </div>
      )}

      <div className="section">
        <h3>Sub-scores</h3>
        <div className="subscores">
          {(["ambiguity", "governance_gap", "dispute_model"] as const).map((k) => (
            <div className="sub" key={k}>
              <span style={{ textTransform: "capitalize" }}>{k.replace("_", " ")}</span>
              <div className="bar">
                <div style={{ width: `${v.subscores[k]}%`, background: SUB_COLORS[k] }} />
              </div>
              <span style={{ textAlign: "right" }}>{v.subscores[k]}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="section">
        <h3>Resolution text (L3) — risky clauses highlighted</h3>
        <HighlightedText text={v.l3_text} clauses={v.risky_clauses} />
      </div>

      <div className="section">
        <h3>Governing rule stack</h3>
        <div className="layers">
          <div className="layer">
            <div className="tag" style={{ background: "#3b2a63", color: "#d9c9ff" }}>L1</div>
            <div>
              <div className="lname">{gl.L1.name}</div>
              <div className="ldetail">{gl.L1.detail}</div>
            </div>
            <span className="govbadge gov-pinned">governance {gl.L1.governance}</span>
          </div>
          <div className="layer">
            <div className="tag" style={{ background: "#1e4a63", color: "#bfe9ff" }}>L2</div>
            <div>
              <div className="lname">{gl.L2.name}</div>
              <div className="ldetail">Source: {gl.L2.source}
                {gl.L2.pin_strength != null && ` · pin strength ${gl.L2.pin_strength}`}</div>
            </div>
            <span className={`govbadge ${gl.L2.pinned ? "gov-pinned" : "gov-un"}`}>
              {gl.L2.pinned ? "pinned" : "ungoverned"}
            </span>
          </div>
          <div className="layer">
            <div className="tag" style={{ background: "#2a3340", color: "#c4cad6" }}>L3</div>
            <div>
              <div className="lname">{gl.L3.name}</div>
              <div className="ldetail">{gl.L3.chars} chars of per-market terms a trader reads</div>
            </div>
            <span className="govbadge" style={{ color: "var(--muted-2)" }}>fast-changing</span>
          </div>
        </div>
      </div>

      <div className="section">
        <h3>Atomic conditions — governed vs ungoverned</h3>
        <div className="conds">
          {v.conditions.map((c) => {
            const governed = !!c.governed_by;
            return (
              <div className={`cond ${governed ? "governed" : "ungoverned"}`} key={c.idx}>
                <span className={`cond-tag ${governed ? "tag-gov" : "tag-un"}`}>
                  {governed ? "governed" : "ungoverned"}
                </span>
                <span>
                  {c.text}
                  {c.status === "ambiguous" && (
                    <em style={{ color: "var(--watch)" }}> — ambiguous</em>
                  )}
                  {governed && (
                    <em style={{ color: "var(--clean)" }}> · {c.governed_by}</em>
                  )}
                </span>
              </div>
            );
          })}
          {v.conditions.length === 0 && (
            <div className="ldetail">No decomposable clauses in the per-market text.</div>
          )}
        </div>
      </div>

      <div className="section">
        <h3>Calibration</h3>
        <div className="calib">
          <span>corpus <b>{v.calibration.corpus}</b></span>
          <span>category base rate <b style={{ color: bandColor(v.band) }}>
            {(v.calibration.category_base_rate * 100).toFixed(1)}%</b></span>
          <span>model <b>{v.calibration.model_version}</b></span>
          <span>rules <b>{v.calibration.rules_version}</b></span>
        </div>
      </div>
    </div>
  );
}
