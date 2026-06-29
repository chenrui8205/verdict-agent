import { useEffect, useRef, useState } from "react";
import { api, MarketSummary, Stats, Verdict } from "./api";
import { DetailPanel } from "./components/DetailPanel";
import { FilterState, Filters, toQuery } from "./components/Filters";
import { MarketList } from "./components/MarketList";
import { TopBar } from "./components/TopBar";

export default function App() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [markets, setMarkets] = useState<MarketSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState<FilterState>({
    platform: "", minScore: 0, conflict: false, sort: "risk", q: "",
  });
  const debounce = useRef<number | undefined>(undefined);

  const loadStats = () => api.stats().then(setStats).catch((e) => setError(String(e)));
  useEffect(() => { loadStats(); }, []);

  // (re)load the feed when filters change, debounced for the search box
  useEffect(() => {
    window.clearTimeout(debounce.current);
    debounce.current = window.setTimeout(() => {
      api.markets(toQuery(filters))
        .then((ms) => {
          setMarkets(ms);
          setError(null);
          if (ms.length && !ms.find((m) => m.id === selected)) setSelected(ms[0].id);
        })
        .catch((e) => setError(String(e)));
    }, 180);
  }, [filters]); // eslint-disable-line react-hooks/exhaustive-deps

  // load full verdict for the selected market
  useEffect(() => {
    if (!selected) { setVerdict(null); return; }
    setLoadingDetail(true);
    api.risk(selected)
      .then((v) => setVerdict(v))
      .catch((e) => setError(String(e)))
      .finally(() => setLoadingDetail(false));
  }, [selected]);

  const onRefresh = async () => {
    setRefreshing(true);
    try {
      await api.refresh();
      await loadStats();
      const ms = await api.markets(toQuery(filters));
      setMarkets(ms);
      if (ms.length) setSelected(ms[0].id);
    } catch (e) {
      setError(String(e));
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="app">
      <TopBar stats={stats} onRefresh={onRefresh} refreshing={refreshing} />
      <Filters state={filters} onChange={setFilters} />
      {error && <div className="error">⚠ {error} — is the API running on :8000?</div>}
      <div className="split">
        <MarketList markets={markets} selectedId={selected} onSelect={setSelected} />
        <DetailPanel v={verdict} loading={loadingDetail} />
      </div>
    </div>
  );
}
