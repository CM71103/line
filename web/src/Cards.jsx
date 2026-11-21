import { useEffect, useState } from "react";
import { api } from "./api.js";

const DONE = new Set(["COMPLETED", "FAILED", "SKIPPED", "CANCELLED"]);
const ROLE = { memory: "Memory", research: "Research", browser: "Browser", webjob: "Web job", phone: "Phone", document: "Document", email: "Email", comms: "Message", reminder: "Reminder" };
const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s || "");

// Progress, not a dashboard: one line says what is happening now. Details are one tap away.
export function Progress({ state }) {
  const agents = state?.agents || [];
  const [open, setOpen] = useState(false);
  const active = agents.filter((a) => !DONE.has(a.status));
  // fold the details back up when a new request starts
  useEffect(() => { setOpen(false); }, [state?.task?.id]);
  if (!state?.task || !agents.length) return null;

  const done = agents.filter((a) => a.status === "COMPLETED").length;
  const failed = agents.filter((a) => a.status === "FAILED");
  const now = active.find((a) => a.status === "RUNNING") || active[0];
  const headline = now
    ? `${ROLE[now.role] || now.role} · ${clip(now.operation || now.title, 84)}`
    : failed.length ? `${done} of ${agents.length} finished · ${failed.length} couldn’t complete` : `All ${agents.length} steps finished`;

  return (
    <section className={`progress ${now ? "live" : "settled"}`} aria-live="polite">
      <button className="summary" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="dots" aria-hidden>{agents.map((a) => <i key={a.id} className={a.status} />)}</span>
        <span className="headline">{headline}</span>
        <span className="count">{done}/{agents.length}</span>
        <svg className={open ? "chev open" : "chev"} width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="m6 9 6 6 6-6" /></svg>
      </button>
      {open && (
        <ol className="steps">
          {agents.map((a) => (
            <li key={a.id} className={a.status}>
              <i />
              <div>
                <strong>{ROLE[a.role] || a.role}</strong> <span>{a.title}</span>
                <p>{a.error || a.summary || a.operation || "Waiting for its turn"}</p>
              </div>
            </li>
          ))}
        </ol>
      )}
      {!now && (state.artifacts || []).length > 0 && (
        <div className="files">{state.artifacts.map((f) => <a key={f.url} href={f.url} target="_blank" rel="noreferrer">{f.name}</a>)}</div>
      )}
    </section>
  );
}

// The one thing that needs the user: shown prominently, everything else steps back (see .convo.blocked).
export function ApprovalCards({ state }) {
  const list = state?.approvals || [];
  const [busy, setBusy] = useState(null);
  const [text, setText] = useState({});
  if (!list.length) return null;
  const decide = async (a, approved, choice) => {
    setBusy(a.id);
    try {
      await api(`/api/v1/approvals/${a.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ approved, choice: choice || null, payload: text[a.id] ? { value: text[a.id] } : null }),
      });
    } finally { setBusy(null); }
  };
  const a = list[0];       // one decision at a time
  const p = a.payload || {};
  const options = a.options || [];
  return (
    <section className="ask" role="alertdialog" aria-label={a.title}>
      <div className="eyebrow">{a.kind === "clarification" ? "Quick question" : "Needs your OK"}{list.length > 1 ? ` · 1 of ${list.length}` : ""}</div>
      <h3>{a.title}</h3>
      {a.target && <p className="muted">{a.target}</p>}
      {p.subject && <p className="subject">{p.subject}</p>}
      {p.message && <pre>{p.message}</pre>}
      {a.kind === "clarification" && !options.length && (
        <input autoFocus placeholder={p.placeholder || "Type your answer"} value={text[a.id] || ""} onChange={(e) => setText({ ...text, [a.id]: e.target.value })}
          onKeyDown={(e) => e.key === "Enter" && decide(a, true)} />
      )}
      <div className="row">
        {options.length ? options.map((o) => (
          <button key={o.id} disabled={busy === a.id} onClick={() => decide(a, true, o.id)} className={o.id === options[0].id ? "primary" : ""}>{o.label}</button>
        )) : (
          <>
            <button className="primary" disabled={busy === a.id} onClick={() => decide(a, true)}>{a.kind === "clarification" ? "Send answer" : "Approve"}</button>
            <button disabled={busy === a.id} onClick={() => decide(a, false)}>{a.kind === "clarification" ? "Skip" : "Decline"}</button>
          </>
        )}
      </div>
    </section>
  );
}

// Suggestions come from the user's own data, not a fixed list: what's pending, what's due.
export function useSuggestions() {
  const [list, setList] = useState(["What do you know about me?"]);
  useEffect(() => {
    let off = false;
    (async () => {
      const out = [];
      try {
        const p = await api("/api/v1/knowledge/pending");
        if (p.pending?.length) out.push(p.pending.length === 1 ? `Do: ${clip(p.pending[0].title, 40)}` : `Do my ${p.pending.length} pending tasks`);
      } catch { /* offline */ }
      try {
        const a = await api("/api/v1/memory/attention?days=7");
        if (a.due?.length) out.push("What's due this week?");
      } catch { /* offline */ }
      out.push("What do you know about me?");
      if (!off) setList([...new Set(out)].slice(0, 3));
    })();
    return () => { off = true; };
  }, []);
  return list;
}
