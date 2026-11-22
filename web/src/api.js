// Token from ?token= or localStorage; this page identifies which device/surface it is (laptop browser or the phone app).
const qs = new URLSearchParams(location.search);
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem("unequal." + k); localStorage.setItem("unequal." + k, v); } catch { return null; } };
export const TOKEN = qs.get("token") || store("token") || "";
if (qs.get("token")) store("token", qs.get("token"));
export const NATIVE = typeof window !== "undefined" ? window.UnequalNative || null : null;   // the Android app's bridge
export const DEVICE = NATIVE ? "phone" : "desktop";
export const SURFACE = NATIVE ? "phone" : "web";
export const BASE = qs.get("api") || "";
const clientId = () => { let id = store("client"); if (!id) { id = Math.random().toString(36).slice(2, 12) + Date.now().toString(36); store("client", id); } return id; };
export const CLIENT = clientId();
// Same origin as the backend (it proxies to the CopilotKit runtime): works on the laptop, the phone and a hosted server.
export const RUNTIME = qs.get("runtime") || `${BASE || location.origin}/copilotkit`;
export const headers = (extra = {}) => ({ "X-Equal-Surface": SURFACE, "X-Equal-Device": DEVICE, "X-Equal-Mic": "2", "X-Equal-Client": CLIENT, ...(TOKEN ? { "X-Equal-Token": TOKEN } : {}), ...extra });

export async function api(path, opt = {}) {
  const r = await fetch(BASE + path, { ...opt, headers: headers({ "content-type": "application/json", ...(opt.headers || {}) }) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}
