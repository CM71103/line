import { useState } from "react";
import { api } from "../api.js";
import { Card, Empty, Page, ago, useApi } from "../ui.jsx";

const AREAS = [["family", "Family"], ["health", "Health"], ["money", "Money"], ["work", "Work"], ["personal", "Personal"]];
const native = typeof window !== "undefined" ? window.UnequalNative : null;

function Ask() {
  const [q, setQ] = useState("");
  const [out, setOut] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    try { setOut(await api("/api/v1/memory/ask", { method: "POST", body: JSON.stringify({ question: q }) })); }
    catch (err) { setOut({ answer: err.message, sources: [] }); }
    finally { setBusy(false); }
  };
  return (
    <div>
      <form className="askbox" onSubmit={submit}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask your memory — “Rent entha Raj uncle ki?”" aria-label="Ask your memory" />
        <button className="chip primary" disabled={busy}>{busy ? "…" : "Ask"}</button>
      </form>
      {out && (
        <section className="answer">
          <p>{out.answer}</p>
          {out.abstained && <small>I didn’t guess: nothing I know says this.</small>}
          {(out.sources || []).map((s) => <div className="source" key={s.n}><span>{s.n}</span><div><small>{s.source}</small>{s.content}</div></div>)}
        </section>
      )}
    </div>
  );
}

function Priorities({ model, reload }) {
  const set = async (k, v) => { await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ priorities: { [k]: v } }) }); reload(); };
  return AREAS.map(([k, label]) => (
    <div className="prio" key={k}>
      <span>{label}</span>
      <div role="radiogroup" aria-label={label}>
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} role="radio" aria-checked={(model.priorities?.[k] || 3) === n} className={(model.priorities?.[k] || 3) >= n ? "on" : ""} onClick={() => set(k, n)} aria-label={`${label} ${n}`} />
        ))}
      </div>
    </div>
  ));
}

function Chips({ title, field, values, reload }) {
  const [v, setV] = useState("");
  const add = async (e) => { e.preventDefault(); if (!v.trim()) return; await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ [field]: [v.trim()] }) }); setV(""); reload(); };
  return (
    <div className="chiprow">
      <h3>{title}</h3>
      <div>{(values || []).map((x) => <span className="tag" key={x}>{x}</span>)}
        <form onSubmit={add}><input value={v} onChange={(e) => setV(e.target.value)} placeholder="Add…" aria-label={`Add ${title}`} /></form></div>
    </div>
  );
}

export default function You() {
  const um = useApi("/api/v1/knowledge/user-model");
  const ents = useApi("/api/v1/entities");
  const mem = useApi("/api/v1/memory/timeline?limit=40", { every: 30000 });
  const [history, setHistory] = useState(false);
  const model = um.data?.model;
  const people = (ents.data || []).filter((e) => e.type === "person");
  const facts = (mem.data || []).filter((m) => m.status !== "quarantined" && m.category !== "calendar" && (history || !m.invalid_at));

  return (
    <Page title="You" sub="What Unequal knows, where it came from, and how to change it. Old versions are kept, never overwritten.">
      <Ask />
      {native && (
        <Card title="This phone">
          <div className="actions">
            <button className="chip" onClick={() => native.openAccessibility()}>Phone hands</button>
            <button className="chip" onClick={() => native.openNotificationAccess()}>Notifications</button>
            <button className="chip" onClick={() => native.syncNow()}>Sync now</button>
            <button className="chip" onClick={() => native.openSettings()}>Server</button>
          </div>
        </Card>
      )}
      {model && (
        <Card title="What matters to you" aside={<small className="muted">Used to order your pending work</small>}>
          <Priorities model={model} reload={um.reload} />
          <Chips title="Routines" field="routines" values={model.routines} reload={um.reload} />
          <Chips title="Rules for me" field="constraints" values={model.constraints} reload={um.reload} />
        </Card>
      )}
      <Card title="People">
        {people.length === 0 ? <Empty hint="Contacts appear after your phone syncs, or tell me about someone.">No people yet.</Empty> :
          <div className="people">{people.map((p) => <div className="person" key={p.id}><b>{p.canonical_name}</b><small>{p.relationship || "contact"}</small></div>)}</div>}
      </Card>
      <Card title="Facts" aside={<button className="link" onClick={() => setHistory(!history)}>{history ? "Hide old versions" : "Show old versions"}</button>}>
        {facts.length === 0 ? <Empty hint="Facts are learned from your messages, calls, calendar and our conversations.">Nothing learned yet.</Empty> :
          facts.map((m) => (
            <div className="row" key={m.id}>
              <time className="muted">{ago(m.occurred_at || m.created_at)}</time>
              <div><span className={m.invalid_at ? "old" : ""}>{m.content}</span><small>{m.source}{m.invalid_at ? " · replaced by a newer fact" : ""}{m.status === "proposed" ? " · awaiting your OK" : ""}</small></div>
            </div>
          ))}
      </Card>
    </Page>
  );
}
