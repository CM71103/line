import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { ago } from "./ui.jsx";

const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");

// Conversations, the same list on the web app and the phone. The newest-active one is "current" for every surface, so
// opening a chat here makes the phone (and The Line) continue in it too.
export default function Chats({ onChange }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState({ current: null, chats: [] });
  const box = useRef(null);
  const load = () => api("/api/v1/chats").then(setData).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, []);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  const act = async (path) => { await api(path, { method: "POST" }).catch(() => {}); setOpen(false); await load(); onChange?.(); };
  const current = data.chats.find((c) => c.id === data.current);
  return (
    <div className="chats" ref={box}>
      <button type="button" className="chip" onClick={() => act("/api/v1/chats")} aria-label="Start a new chat">+ New chat</button>
      <button type="button" className="chip" onClick={() => { load(); setOpen(!open); }} aria-expanded={open}>
        Chats{data.chats.length ? ` · ${data.chats.length}` : ""}
      </button>
      {open && (
        <div className="chatlist" role="listbox" aria-label="Your chats">
          {data.chats.length === 0 && <p className="muted pad">No chats yet.</p>}
          {data.chats.map((c) => (
            <button key={c.id} type="button" role="option" aria-selected={c.id === data.current}
              className={`chatrow ${c.id === data.current ? "on" : ""}`} onClick={() => act(`/api/v1/chats/${c.id}/open`)}>
              <strong>{clip(c.title || "New chat", 60)}</strong>
              <small>{clip(c.last, 70)}</small>
              <time>{ago(c.last_active)} · {c.turns} messages{(c.devices || []).length > 1 ? " · web + phone" : ""}</time>
            </button>
          ))}
        </div>
      )}
      {!open && current && <span className="chatnow" title={current.title}>{clip(current.title, 38)}</span>}
    </div>
  );
}
