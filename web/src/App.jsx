import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { useAgent, useCopilotKit } from "@copilotkit/react-core/v2";
import Thread from "./Thread.jsx";
import { ApprovalCards, Progress, useSuggestions } from "./Cards.jsx";
import { api, DEVICE, NATIVE, SURFACE } from "./api.js";
import Today from "./pages/Today.jsx";
import You from "./pages/You.jsx";
import Activity from "./pages/Activity.jsx";
import Trace from "./pages/Trace.jsx";
import Evals from "./pages/Evals.jsx";
import { speak, startRecording, transcribe } from "./voice.js";

const LINKS = [["Today", "today"], ["You", "you"], ["Activity", "activity"], ["Trace", "trace"], ["Evals", "evals"]];
const DEV_ONLY = new Set(["trace", "evals"]);       // developer pages: shown on the PC, hidden in the phone app / on small screens
const isPhone = () => Boolean(NATIVE) || matchMedia("(max-width: 760px)").matches;
const PAGES = { today: Today, you: You, activity: Activity, trace: Trace, evals: Evals };
const greeting = () => { const h = new Date().getHours(); return h < 5 ? "Still up?" : h < 12 ? "Good morning." : h < 17 ? "Good afternoon." : h < 21 ? "Good evening." : "Good night."; };

// Web app | The Line: where voice and typing happen. The other surface mirrors the same session.
function ModeSwitch({ busyLocal }) {
  const [s, setS] = useState({ available: false, visible: false, busy: false, locked: false });
  const refresh = useCallback(async () => {
    try {
      const r = await api("/api/v1/line");
      setS((p) => ({ ...p, ...r }));
    } catch {
      /* offline */
    }
  }, []);
  useEffect(() => {
    refresh();
    const i = setInterval(refresh, 5000);
    return () => clearInterval(i);
  }, [refresh]);
  if (!s.available || NATIVE) return null;        // The Line lives on the laptop; the phone app has no such switch
  const locked = s.locked || busyLocal;
  const flip = async () => {
    if (locked) return;
    setS((p) => ({ ...p, busy: true }));
    try {
      const r = await api("/api/v1/line", { method: "PUT", body: JSON.stringify({ visible: !s.visible }) });
      setS({ ...r, busy: false });
    } catch {
      setS((p) => ({ ...p, busy: false }));
    }
  };
  return (
    <button className="mode" role="switch" aria-checked={s.visible} aria-pressed={s.visible} disabled={s.busy || locked} onClick={flip}
      title={locked ? "Finish the current call or recording first" : "Choose where you talk to Unequal"}>
      <span className="web">Web app</span>
      <span className="line">The Line</span>
    </button>
  );
}

export default function App() {
  const { agent } = useAgent({ agentId: "unequal" });
  const { copilotkit } = useCopilotKit();
  const state = agent.state || {};
  const isLoading = Boolean(agent.isRunning);
  const visibleMessages = agent.messages || [];
  const suggestions = useSuggestions();
  const [view, setView] = useState(() => {
    const v = location.hash.slice(1) || "talk";
    return isPhone() && DEV_ONLY.has(v) ? "talk" : v;
  });
  const [phone, setPhone] = useState(isPhone);
  useEffect(() => {
    const m = matchMedia("(max-width: 760px)"), on = () => setPhone(isPhone());
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  const go = (v) => { setView(v); history.replaceState(null, "", v === "talk" ? location.pathname + location.search : `#${v}`); };
  const [mood, setMood] = useState("idle");
  const [status, setStatus] = useState("Tap the line to talk");
  const [text, setText] = useState("");
  const [rec, setRec] = useState(null);
  const level = useRef(0);
  const endRef = useRef(null);
  const lastSpoken = useRef("");
  const sentByVoice = useRef(false);

  const shown = (visibleMessages || [])
    .filter((m) => ["user", "assistant"].includes(String(m.role).toLowerCase()) && typeof m.content === "string" && m.content.trim())
    .map((m) => ({ id: m.id, role: String(m.role).toLowerCase(), content: m.content }));
  const pending = (state?.approvals || []).length > 0;
  const lastUser = shown.map((m) => m.role).lastIndexOf("user");

  useEffect(() => {
    if (pending) {
      setMood("needs");
      setStatus("Waiting for your OK");
    } else if (isLoading) {
      setMood("thinking");
      setStatus("Working…");
    } else if (mood === "thinking" || mood === "needs") {
      setMood("done");
      setStatus("Done");
    }
  }, [isLoading, pending]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [shown.length, state]);

  // speak the reply when the request came by voice
  useEffect(() => {
    const last = [...shown].reverse().find((m) => m.role === "assistant");
    if (!last || isLoading || last.id === lastSpoken.current) return;
    lastSpoken.current = last.id;
    if (!sentByVoice.current) return;
    sentByVoice.current = false;
    setMood("speaking");
    setStatus("");
    speak(last.content, (l) => (level.current = l), () => {
      setMood("done");
      setStatus("Done");
    });
  }, [shown, isLoading]);

  const send = (t, byVoice = false) => {
    const v = (t ?? text).trim();
    if (!v) return;
    sentByVoice.current = byVoice;
    setText("");
    agent.setState({ ...(agent.state || {}), device: DEVICE, surface: SURFACE });   // which device is talking
    agent.addMessage({ id: crypto.randomUUID(), role: "user", content: v });
    copilotkit.runAgent({ agent }).catch((e) => setStatus("Couldn’t reach Unequal — " + e.message));
  };

  const toggleMic = async () => {
    if (rec) {
      const stop = rec;
      setRec(null);
      level.current = 0;
      setMood("thinking");
      setStatus("Understanding…");
      try {
        const got = await stop();
        const j = got instanceof Blob ? await transcribe(got) : got;      // the phone app returns the transcript itself
        if (j.error) throw new Error(j.error);
        if (j.text) send(j.text, true);
        else {
          setMood("idle");
          setStatus("Didn't catch that");
        }
      } catch (e) {
        setMood("idle");
        setStatus("Couldn't hear that — " + e.message);
      }
      return;
    }
    try {
      const stop = await startRecording((l) => (level.current = l));
      setRec(() => stop);
      setMood("listening");
      setStatus("Listening…");
    } catch {
      setStatus("Microphone blocked");
    }
  };

  return (
    <div className="app">
      <nav className="side">
        <div className="brand">Unequal</div>
        <button className={`nav ${view === "talk" ? "on" : ""}`} onClick={() => go("talk")}>Talk</button>
        {LINKS.filter(([, v]) => !(phone && DEV_ONLY.has(v))).map(([l, v]) => (
          <button key={v} className={`nav ${view === v ? "on" : ""}`} onClick={() => go(v)}>
            {l}
          </button>
        ))}
        <div className="foot">
          <span className="dot" /> CopilotKit · AG-UI
        </div>
      </nav>
      {view !== "talk" && PAGES[view] && <main className="scroll">{(() => { const P = PAGES[view]; return <P />; })()}</main>}
      <main style={{ display: view === "talk" ? "flex" : "none" }}>
        <ModeSwitch busyLocal={Boolean(rec) || mood === "speaking"} />
        <div className="stage" onClick={toggleMic} role="button" tabIndex={0} aria-label="Tap to talk">
          <Thread mood={mood} levelRef={level} />
          <div className="state">{status}</div>
        </div>
        <div className={`convo ${pending ? "blocked" : ""}`}>
          {!shown.length && (
            <div className="welcome">
              <h2>{greeting()}</h2>
              <p>Tap the line and talk, or try:</p>
              <div className="chips">
                {suggestions.map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}
              </div>
            </div>
          )}
          {shown.map((m, i) => (
            <Fragment key={m.id}>
              <div className={`msg ${m.role}`}>
                <b>{m.role === "user" ? "You" : "Unequal"}</b>
                <span>{m.content}</span>
              </div>
              {i === lastUser && <Progress state={state} />}
            </Fragment>
          ))}
          {lastUser < 0 && <Progress state={state} />}
          <ApprovalCards state={state} />
          <div ref={endRef} />
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask Unequal anything…" aria-label="Message" />
          <button type="submit" className="go" aria-label="Send">→</button>
          <button type="button" className={`mic ${rec ? "rec" : ""}`} onClick={toggleMic} aria-label="Microphone">●</button>
        </form>
      </main>
    </div>
  );
}
