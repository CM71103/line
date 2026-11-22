import { useEffect, useState } from "react";
import { api } from "./api.js";
import { Card, useApi } from "./ui.jsx";

const FIELDS = [
  { key: "name", label: "Your name", placeholder: "Sai Preetham" },
  { key: "call_me", label: "What should I call you?", placeholder: "Preetham" },
  { key: "city", label: "Your city (optional)", placeholder: "Hyderabad", hint: "Only used when you ask for places nearby. Never detected, only what you type." },
  { key: "work", label: "What you do (optional)", placeholder: "Building AI agents" },
  { key: "about", label: "Anything else I should know (optional)", placeholder: "I like short answers. I am vegetarian.", long: true },
];

// Who you are, in your own words. Saved to the profile the agent reads on every request AND to memory, so "who am I" works.
export function AboutYou() {
  const { data, reload } = useApi("/api/v1/profile");
  const [form, setForm] = useState({});
  const [state, setState] = useState("");
  useEffect(() => { if (data) setForm(data); }, [data]);
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setState(""); };
  const save = async (e) => {
    e.preventDefault();
    setState("Saving…");
    try {
      await api("/api/v1/profile", { method: "PUT", body: JSON.stringify(Object.fromEntries(FIELDS.map((f) => [f.key, form[f.key] || ""]))) });
      setState("Saved. Unequal knows this now.");
      reload?.();
    } catch (err) { setState("Couldn’t save: " + err.message); }
  };
  const known = Boolean((data?.name || "").trim());
  return (
    <Card title="About you" aside={<small className="muted">{known ? `Hi, ${data.call_me || data.name}` : "Unequal doesn’t know you yet"}</small>}>
      <form onSubmit={save} className="aboutform">
        {FIELDS.map((f) => (
          <label key={f.key}>
            <span>{f.label}</span>
            {f.long
              ? <textarea rows={2} value={form[f.key] || ""} onChange={set(f.key)} placeholder={f.placeholder} maxLength={300} />
              : <input value={form[f.key] || ""} onChange={set(f.key)} placeholder={f.placeholder} maxLength={120} autoComplete="off" />}
            {f.hint && <small className="muted">{f.hint}</small>}
          </label>
        ))}
        <div className="memrow">
          <button className="chip primary" type="submit">Save</button>
          {state && <small className="muted" role="status">{state}</small>}
        </div>
      </form>
    </Card>
  );
}
