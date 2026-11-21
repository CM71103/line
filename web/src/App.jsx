import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import Thread from "./Thread.jsx";
import { ApprovalCards, Progress, usePendingApprovals, useSuggestions } from "./Cards.jsx";
import { activityBegin, activityEnd, useActivity } from "./activity.js";
import { api, NATIVE } from "./api.js";
import Today from "./pages/Today.jsx";
import You from "./pages/You.jsx";
import Activity from "./pages/Activity.jsx";
import Trace from "./pages/Trace.jsx";
import Evals from "./pages/Evals.jsx";
import { isSpeaking, speak, startConversation, startRecording, stopSpeaking, transcribe } from "./voice.js";

const LINKS = [["Today", "today"], ["You", "you"], ["Activity", "activity"], ["Trace", "trace"], ["Evals", "evals"]];
const DEV_ONLY = new Set(["trace", "evals"]);       // developer pages: shown on the PC, hidden in the phone app / on small screens
const isPhone = () => Boolean(NATIVE) || matchMedia("(max-width: 760px)").matches;
const PAGES = { today: Today, you: You, activity: Activity, trace: Trace, evals: Evals };
const ACTIVE_TASKS = new Set(["CREATED", "PLANNING", "RUNNING", "SYNTHESIZING"]);
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const greeting = () => { const h = new Date().getHours(); return h < 5 ? "Still up?" : h < 12 ? "Good morning." : h < 17 ? "Good afternoon." : h < 21 ? "Good evening." : "Good night."; };

// Web app | The Line: where voice and typing happen. The other surface mirrors the same session.
function ModeSwitch({ busyLocal }) {
  const [s, setS] = useState({ available: false, visible: false, busy: false, locked: false });
  const [error, setError] = useState("");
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
    setError("");
    try {
      const r = await api("/api/v1/line", { method: "PUT", body: JSON.stringify({ visible: !s.visible }) });
      setS({ ...r, busy: false });
    } catch (err) {
      setS((p) => ({ ...p, busy: false }));
      setError(err.message);
    }
  };
  return (
    <div>
    <button className="mode" role="switch" aria-checked={s.visible} aria-pressed={s.visible} disabled={s.busy || locked} onClick={flip}
      title={locked ? "Finish the current call or recording first" : "Choose where you talk to Unequal"}>
      <span className="web">Web app</span>
      <span className="line">The Line</span>
    </button>
    {error && <p role="alert">{error}</p>}
    </div>
  );
}

export default function App() {
  const [state, setState] = useState({});
  const [shown, setShown] = useState([]);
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
  const busy = useRef(false);
  const reqId = useRef(0);
  const convoOn = useRef(false);
  const micOpening = useRef(false);

  const [working, setWorking] = useState(false);
  const pending = usePendingApprovals(state?.approvals || []).length > 0;
  const lastUser = shown.map((m) => m.role).lastIndexOf("user");

  const syncTurns = useCallback(async () => {
    const { turns } = await api("/api/v1/session/turns");
    setShown(turns.map((turn) => ({ id: turn.seq, role: turn.role, content: turn.text })));
  }, []);
  useEffect(() => {
    const refresh = () => { if (!busy.current) syncTurns().catch(() => {}); };
    refresh();
    const timer = setInterval(refresh, 2500);
    return () => clearInterval(timer);
  }, [syncTurns]);

  const feed = useActivity();
  const feedSize = feed.steps.length + feed.agents.length + feed.approvals.length;
  useEffect(() => {
    // keep the newest thing in view: a reply, a progress row, or an approval card (never hidden behind the message box)
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [shown.length, feedSize, working]);

  const send = async (t, byVoice = false, language) => {
    const v = (t ?? text).trim();
    if (!v) return;
    stopSpeaking();                              // a new request cuts off the old answer
    const id = ++reqId.current;                  // a new request is always accepted; the screen follows the newest one
    busy.current = true;
    setWorking(true);
    activityBegin();                  // live steps + approvals for this request, polled while the request runs
    setText("");
    setMood("thinking");
    setStatus("Working…");
    setState({});
    try {
      let task = await api("/api/v1/tasks", { method: "POST",
        body: JSON.stringify({ instruction: v, source: byVoice ? "voice" : "text", language }) });
      await syncTurns();
      const deadline = Date.now() + 12 * 60 * 1000;
      while (ACTIVE_TASKS.has(task.status) && Date.now() < deadline) {
        if (id !== reqId.current) return;        // superseded: it keeps running in the backend
        task = await api("/api/v1/tasks/" + encodeURIComponent(task.id));
        const approvals = (task.approvals || []).filter((item) => item.status === "pending");
        setState({
          task, approvals, artifacts: task.artifacts,
          agents: (task.agents || []).map((item) => ({
            ...item, operation: item.current_operation, summary: item.output?.summary,
          })),
        });
        setMood(approvals.length ? "needs" : "thinking");
        setStatus(approvals.length ? "Waiting for your OK" : "Working…");
        if (ACTIVE_TASKS.has(task.status)) await delay(800);
      }
      await syncTurns();
      if (id !== reqId.current) return;
      const reply = task.result?.spoken || task.error;
      if (byVoice && reply && task.source !== "background") {
        setMood("speaking");
        setStatus("Speaking…");
        await new Promise((resolve) => speak(reply, (l) => (level.current = l), resolve, task.language || language));
      }
      setMood("done");
      setStatus(task.error || (task.status === "WAITING_DEVICE" ? "Queued for the device" :
        ACTIVE_TASKS.has(task.status) ? "See progress in Activity" : "Done"));
    } catch (e) {
      setMood("idle");
      setStatus("Unequal couldn’t finish the request — " + e.message);
    } finally {
      if (id === reqId.current) {
        busy.current = false;
        setWorking(false);
        activityEnd();
      }
    }
  };

  // Hands-free: one sentence heard -> transcribe -> send, then straight back to listening.
  const heard = async (blob) => {
    setMood("thinking");
    setStatus("Understanding…");
    try {
      const j = await transcribe(blob);
      if (j.error) throw new Error(j.error);
      if (j.text) await send(j.text, true, j.language_code);
    } catch (e) {
      setStatus("Couldn't hear that — " + e.message);
    }
    if (convoOn.current && !busy.current) { setMood("listening"); setStatus("Listening…"); }
  };

  const toggleMic = async () => {
    if (micOpening.current) return;              // the mic works while a request runs; speaking replaces it
    if (rec?.conversation && isSpeaking()) { stopSpeaking(); return; }     // tap while it talks: just stop talking, keep listening
    stopSpeaking();                              // pressing the mic while it talks interrupts it
    micOpening.current = true;
    try {
    if (rec?.conversation) {                     // tap again: turn the mic off
      const stop = rec;
      setRec(null);
      convoOn.current = false;
      await stop();
      level.current = 0;
      setMood("idle");
      setStatus("Mic off");
      return;
    }
    if (!rec && !NATIVE) {                       // browsers: hands-free conversation
      try {
        const stop = await startConversation({
          onLevel: (l) => (level.current = l),
          onHeard: () => { if (!busy.current) setStatus("Hearing you…"); },
          onUtterance: heard,
        });
        convoOn.current = true;
        setRec(() => stop);
        setMood("listening");
        setStatus("Listening…");
      } catch {
        setStatus("Microphone blocked");
      }
      return;
    }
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
        if (j.text) await send(j.text, true, j.language_code);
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
    } finally {
      micOpening.current = false;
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
          <span className="dot" /> Unequal
        </div>
      </nav>
      {view !== "talk" && PAGES[view] && <main className="scroll">{(() => { const P = PAGES[view]; return <P />; })()}</main>}
      <main style={{ display: view === "talk" ? "flex" : "none" }}>
        <ModeSwitch busyLocal={Boolean(rec) || mood === "speaking"} />
        <div className="stage" onClick={toggleMic} onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleMic(); }
        }} role="button" tabIndex={0} aria-label="Tap to talk">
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
              {i === lastUser && <Progress thinking={working} />}
            </Fragment>
          ))}
          {lastUser < 0 && <Progress thinking={working} />}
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
