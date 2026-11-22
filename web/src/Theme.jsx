import { useEffect, useState } from "react";

const KEY = "unequal.theme";
const read = () => { try { return localStorage.getItem(KEY) || "light"; } catch { return "light"; } };
const apply = (t) => document.documentElement.setAttribute("data-theme", t);

export function initTheme() { apply(read()); }

// Light or dark, one tap. Light stays the default; the choice is remembered on this device.
export default function Theme() {
  const [theme, setTheme] = useState(read);
  useEffect(() => { apply(theme); }, [theme]);
  const flip = () => {
    const next = theme === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch { /* private mode: it just will not be remembered */ }
    setTheme(next);
  };
  return (
    <button type="button" className="themebtn" onClick={flip} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {theme === "dark"
          ? <><circle cx="12" cy="12" r="4" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" /></>
          : <path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" />}
      </svg>
      {theme === "dark" ? "Light" : "Dark"}
    </button>
  );
}
