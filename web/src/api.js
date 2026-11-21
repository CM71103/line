// Same conventions as the classic app: token from ?token= or localStorage, identify this surface.
const qs = new URLSearchParams(location.search);
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem("unequal." + k); localStorage.setItem("unequal." + k, v); } catch { return null; } };
export const TOKEN = qs.get("token") || store("token") || "";
if (qs.get("token")) store("token", qs.get("token"));
export const BASE = qs.get("api") || "";
export const RUNTIME = qs.get("runtime") || `${location.protocol}//${location.hostname}:4000/copilotkit`;
export const headers = (extra = {}) => ({ "X-Equal-Surface": "web", "X-Equal-Device": "desktop", ...(TOKEN ? { "X-Equal-Token": TOKEN } : {}), ...extra });

export async function api(path, opt = {}) {
  const r = await fetch(BASE + path, { ...opt, headers: headers({ "content-type": "application/json", ...(opt.headers || {}) }) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}
