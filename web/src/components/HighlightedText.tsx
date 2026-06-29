import { Condition } from "../api";

// Render L3 text with risky (ambiguous + ungoverned) clauses highlighted inline.
export function HighlightedText({ text, clauses }: { text: string; clauses: Condition[] }) {
  const spans = clauses
    .filter((c) => c.span_start != null && c.span_end != null)
    .map((c) => ({ start: c.span_start!, end: c.span_end!, why: c.text }))
    .sort((a, b) => a.start - b.start);

  if (!text) return <div className="l3">(no per-market text)</div>;
  if (spans.length === 0) return <div className="l3">{text}</div>;

  const parts: React.ReactNode[] = [];
  let cursor = 0;
  spans.forEach((s, i) => {
    if (s.start < cursor) return; // skip overlaps
    if (s.start > cursor) parts.push(text.slice(cursor, s.start));
    parts.push(
      <mark key={i} title="Ambiguous and ungoverned — dispute exposure">
        {text.slice(s.start, s.end)}
      </mark>,
    );
    cursor = s.end;
  });
  if (cursor < text.length) parts.push(text.slice(cursor));
  return <div className="l3">{parts}</div>;
}
