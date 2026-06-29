import { Band, bandColor } from "../api";

export function RiskGauge({ score, band, p }: { score: number; band: Band; p: number }) {
  const color = bandColor(band);
  const r = 34;
  const circ = 2 * Math.PI * r;
  const dash = (score / 100) * circ;
  return (
    <div className="gauge">
      <svg width="92" height="92" viewBox="0 0 92 92">
        <circle cx="46" cy="46" r={r} fill="none" stroke="#1f2738" strokeWidth="8" />
        <circle
          cx="46" cy="46" r={r} fill="none" stroke={color} strokeWidth="8"
          strokeLinecap="round" strokeDasharray={`${dash} ${circ}`}
          transform="rotate(-90 46 46)"
        />
        <text x="46" y="50" textAnchor="middle" fontSize="26" fontWeight="800" fill={color}>
          {score}
        </text>
      </svg>
      <div className="band" style={{ color }}>{band}</div>
      <div className="pdisp">p(dispute) {(p * 100).toFixed(1)}%</div>
    </div>
  );
}
