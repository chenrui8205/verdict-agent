import { bandColor, fmtVol, MarketSummary } from "../api";

function Row({ m, selected, onClick }: {
  m: MarketSummary; selected: boolean; onClick: () => void;
}) {
  return (
    <div className={`row${selected ? " sel" : ""}`} onClick={onClick}>
      <div className="score-badge" style={{ background: bandColor(m.band) }}>
        {m.score}
        <small>{m.band}</small>
      </div>
      <div className="row-main">
        <div className="row-q">{m.question}</div>
        <div className="row-meta">
          <span className={`chip ${m.platform === "polymarket" ? "poly" : "kalshi"}`}>
            {m.platform === "polymarket" ? "Polymarket" : "Kalshi"}
          </span>
          <span className="chip">{m.category}</span>
          <span className="chip">{fmtVol(m.volume_usd)}</span>
          {m.cross_layer_conflict && <span className="pip">⚡ conflict</span>}
          {m.actual_disputed && <span className="pip actual">‼ disputed</span>}
        </div>
      </div>
    </div>
  );
}

export function MarketList({ markets, selectedId, onSelect }: {
  markets: MarketSummary[]; selectedId: string | null; onSelect: (id: string) => void;
}) {
  return (
    <div className="list">
      <div className="list-head">{markets.length} markets · ranked by resolution risk</div>
      {markets.map((m) => (
        <Row key={m.id} m={m} selected={m.id === selectedId} onClick={() => onSelect(m.id)} />
      ))}
      {markets.length === 0 && <div className="loading">No markets match the filters.</div>}
    </div>
  );
}
