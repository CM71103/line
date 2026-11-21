import { useState } from "react";
import { api } from "../api.js";
import { Empty, Page, ago, useApi } from "../ui.jsx";

const LIVE = new Set(["CREATED", "PLANNING", "RUNNING", "SYNTHESIZING"]);
const FILTERS = [["all", "All"], ["live", "Running"], ["wait", "Waiting"], ["done", "Done"]];
const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");

function Detail({ id }) {
  const { data } = useApi(`/api/v1/tasks/${id}`, { every: 3000 });
  if (!data) return <p className="muted pad">Loading…</p>;
  const r = data.result || {};
  return (
    <div className="detail">
      {(data.agents || []).map((a) => (
        <div className={`mini ${a.status}`} key={a.id}><i /><div><b>{a.role}</b> {a.title}<small>{a.error || (a.output && a.output.summary) || a.current_operation || ""}</small></div></div>
      ))}
      {r.details_markdown && r.details_markdown !== r.spoken && <p className="long">{r.details_markdown}</p>}
      {(data.artifacts || []).map((f) => <a className="chip" key={f.id || f.url} href={f.url} target="_blank" rel="noreferrer">{f.name || "file"}</a>)}
      {data.error && <p className="muted">{data.error}</p>}
    </div>
  );
}

export default function Activity() {
  const { data, reload } = useApi("/api/v1/tasks?limit=40", { every: 4000 });
  const [filter, setFilter] = useState("all");
  const [open, setOpen] = useState(null);
  const tasks = (data || []).filter((t) => t.source !== "system").filter((t) =>
    filter === "all" ? true : filter === "live" ? LIVE.has(t.status) : filter === "wait" ? t.status === "WAITING_DEVICE" : t.status === "COMPLETED");
  const cancel = async (id) => { await api(`/api/v1/tasks/${id}/cancel`, { method: "POST" }); reload(); };

  return (
    <Page title="Activity" sub="Everything Unequal has done or is doing for you.">
      <div className="filters">{FILTERS.map(([k, l]) => <button key={k} className={`chip ${filter === k ? "on" : ""}`} onClick={() => setFilter(k)}>{l}</button>)}</div>
      {tasks.length === 0 ? <Empty hint="Ask for something on the Talk screen.">Nothing here yet.</Empty> : (
        <div className="list">
          {tasks.map((t) => (
            <article key={t.id} className={`task ${t.status}`}>
              <button className="head" onClick={() => setOpen(open === t.id ? null : t.id)} aria-expanded={open === t.id}>
                <i className={`dot ${LIVE.has(t.status) ? "live" : t.status === "COMPLETED" ? "done" : ""}`} />
                <div><strong>{clip(t.instruction, 90)}</strong>{t.spoken && <small>{clip(t.spoken, 120)}</small>}</div>
                <time>{ago(t.created_at)}</time>
              </button>
              {LIVE.has(t.status) && <button className="link stop" onClick={() => cancel(t.id)}>Stop</button>}
              {open === t.id && <Detail id={t.id} />}
            </article>
          ))}
        </div>
      )}
    </Page>
  );
}
