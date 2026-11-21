import { useMemo, useState } from "react";
import { Empty, Page, fmtClock, useApi } from "../ui.jsx";

const FILTERS = [["all", "All"], ["voice", "Conversation"], ["tool", "Tools"], ["agent", "Agents"], ["task", "Tasks"], ["approval", "Approvals"], ["device", "Devices"]];
const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");

// Turn raw events into readable rows. Anything unknown is skipped, so the trace stays signal, not noise.
function rows(tr) {
  const out = [], agents = Object.fromEntries((tr.agents || []).map((a) => [a.id, a])), calls = {};
  for (const e of tr.events || []) {
    const d = e.data || {}, a = agents[e.agent_id];
    const push = (kind, cat, title, detail = "", extra = {}) => out.push({ key: e.seq, ts: e.ts, kind, cat, title, detail, ...extra });
    switch (e.type) {
      case "session.turn": push(d.role === "user" ? "You" : "Unequal", "voice", d.text, d.surface ? `via ${d.surface}` : "", { device: d.device }); break;
      case "mcp.call": calls[d.tool] = out.length; push("Tool", "tool", d.tool, "", { device: d.device, args: d.args }); break;
      case "mcp.result": { const i = calls[d.tool]; if (i !== undefined) { out[i].ms = d.ms; out[i].result = d.result; out[i].ok = d.ok; delete calls[d.tool]; } break; }
      case "agent.step": if (d.calls) push("Agent", "agent", `Step ${d.step}: ${d.calls.map((c) => c.tool).join(", ")}`, d.calls.filter((c) => !c.ok).map((c) => `${c.tool} ${c.failure}`).join("; ")); break;
      case "task.created": push("Task", "task", "New task: " + (d.instruction || ""), d.source ? "from " + d.source : ""); break;
      case "task.queued": push("Queued", "device", `Waiting for your ${d.target_device}: ${d.instruction}`, "asked from " + (d.origin_device || "?")); break;
      case "plan.created": push("Plan", "task", `${(d.steps || []).length} agents planned`, (d.steps || []).map((s) => `${s.agent}: ${s.title}`).join(" · ")); break;
      case "agent.created": push("Spawn", "agent", `${d.role || ""} · ${d.title || ""}`, d.depends_on?.length ? "waits for " + d.depends_on.join(", ") : "runs in parallel"); break;
      case "agent.status": if (["COMPLETED", "FAILED", "SKIPPED", "CANCELLED"].includes(d.status) && a) push("Agent", "agent", `${a.title} — ${d.status.toLowerCase()}`, d.summary || d.error || ""); break;
      case "approval.requested": push("Ask", "approval", d.title, d.target || "", { args: d.payload }); break;
      case "approval.decided": push("Answer", "approval", d.approved ? "Approved" : "Declined", d.note || (d.choice ? "chose " + d.choice : "")); break;
      case "device.online": push("Device", "device", `${d.device || "device"} came online`, d.name || ""); break;
      case "security.quarantined": push("Blocked", "approval", "Blocked a suspicious message", d.reason || ""); break;
      case "security.blocked": push("Blocked", "approval", "Policy blocked " + d.action, (d.denied || []).join(", ")); break;
      case "consolidate.done": push("Memory", "task", "Conversation learned", `${d.facts || 0} facts · ${d.commitments || 0} to-dos`); break;
      case "task.completed": push("Done", "task", d.spoken || "Task finished"); break;
      default: break;
    }
  }
  return out;
}

export default function Trace() {
  const list = useApi("/api/v1/sessions");
  const [sid, setSid] = useState(null);
  const [cat, setCat] = useState("all");
  const [open, setOpen] = useState(null);
  const id = sid || list.data?.current || list.data?.sessions?.[0]?.id;
  const tr = useApi(id ? `/api/v1/sessions/${id}/trace` : "/api/v1/sessions", { every: id ? 4000 : 0 });
  const all = useMemo(() => (tr.data?.events ? rows(tr.data) : []), [tr.data]);
  const shown = all.filter((r) => cat === "all" || r.cat === cat);

  return (
    <Page title="Trace" sub="One conversation across your devices: what was said, every tool call, every agent."
      action={list.data?.sessions?.length > 1 && (
        <select value={id || ""} onChange={(e) => setSid(e.target.value)} aria-label="Session">
          {list.data.sessions.map((s) => <option key={s.id} value={s.id}>{(s.title || "Untitled").slice(0, 40)}</option>)}
        </select>)}>
      <div className="filters">{FILTERS.map(([k, l]) => <button key={k} className={`chip ${cat === k ? "on" : ""}`} onClick={() => setCat(k)}>{l}</button>)}</div>
      {shown.length === 0 ? <Empty>No events yet.</Empty> : (
        <div className="trace">
          {shown.map((r) => (
            <div key={r.key} className={`trow ${r.ok === false ? "bad" : ""}`}>
              <time>{fmtClock(r.ts)}</time>
              <span className="kind">{r.kind}</span>
              <div>
                <button className="t" onClick={() => setOpen(open === r.key ? null : r.key)}>{clip(r.title, 160)}{r.ms != null ? <small> · {r.ms} ms</small> : null}{r.device ? <small> · {r.device}</small> : null}</button>
                {r.detail && <small className="d">{clip(r.detail, 200)}</small>}
                {open === r.key && (r.args || r.result) && <pre>{JSON.stringify({ args: r.args, result: r.result }, null, 1)}</pre>}
              </div>
            </div>
          ))}
        </div>
      )}
    </Page>
  );
}
