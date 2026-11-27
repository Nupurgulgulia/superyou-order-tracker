import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, Meta } from "./api";
import { Layout } from "./components/Layout";
import { Empty } from "./components/ui";
import "./index.css";
import { OrderScreen } from "./screens/OrderScreen";
import { QualityScreen } from "./screens/QualityScreen";
import { WeekScreen } from "./screens/WeekScreen";

function useRoute() {
  const read = () => window.location.hash.replace(/^#\/?/, "") || "week";
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => { setRoute(read()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

function App() {
  const route = useRoute();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.meta().then(setMeta).catch((e) => setErr(String(e))); }, []);

  let body;
  if (err) body = <Empty>Cannot reach the tracker API. Is the backend running? ({err})</Empty>;
  else if (!meta) body = <p className="text-sm text-ink-muted">Loading…</p>;
  else if (!meta.loaded) body = <Empty>No data loaded. Run <code>python scripts/load.py --synthetic</code> in backend/.</Empty>;
  else if (route.startsWith("order")) body = <OrderScreen poId={decodeURIComponent(route.split("/")[1] ?? "") || undefined} />;
  else if (route.startsWith("quality")) body = <QualityScreen />;
  else body = <WeekScreen meta={meta} />;

  return <Layout route={route} meta={meta}>{body}</Layout>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
