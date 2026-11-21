import { useEffect, useRef } from "react";

// "Thread": one living line. Moods: idle | listening | thinking | speaking | needs | done. `level` is audio level 0..1.
export default function Thread({ mood, levelRef }) {
  const ref = useRef(null);
  const st = useRef({ lv: 0, t: 0 });
  useEffect(() => {
    const c = ref.current, g = c.getContext("2d");
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf;
    const draw = () => {
      const W = c.width, H = c.height, s = st.current;
      s.lv += ((levelRef?.current || 0) - s.lv) * 0.22;
      s.t += reduce ? 0 : 0.016;
      const t = s.t, m = mood, lv = s.lv;
      g.clearRect(0, 0, W, H);
      const cy = H / 2, span = W * 0.9, x0 = (W - span) / 2;
      const speed = { idle: 1.4, listening: 3.2, thinking: 5.5, speaking: 3.4, needs: 2, done: 2.4 }[m] || 1.4;
      const base = { idle: H * 0.015, listening: H * 0.03, thinking: H * 0.06, speaking: H * 0.03, needs: H * 0.05, done: H * 0.02 }[m] || H * 0.015;
      const lines = m === "idle" ? 2 : 4;
      for (let i = 0; i < lines; i++) {
        const A = (base + H * 0.36 * lv) * (1 - i * 0.22);
        g.beginPath();
        for (let k = 0; k <= 220; k++) {
          const u = k / 220, env = Math.pow(1 - Math.pow(2 * u - 1, 2), 2);
          const wob = m === "idle" ? Math.sin(t * 1.2 + i) * H * 0.006 : 0;
          const y = cy + A * env * Math.sin(u * (9 + i * 1.7) + t * (speed + i * 0.6) + i * 1.3) + wob;
          const x = x0 + u * span; k ? g.lineTo(x, y) : g.moveTo(x, y);
        }
        g.strokeStyle = `rgba(10,10,10,${0.92 - i * 0.2})`;
        g.lineWidth = (i ? 1.4 : 2.6) * (W / 900);
        g.lineCap = "round";
        g.stroke();
      }
      if (m === "needs") { const r = (5 + 2 * Math.sin(t * 4)) * (W / 900); g.fillStyle = "#0a0a0a"; g.beginPath(); g.arc(W / 2, cy - H * 0.32, r, 0, Math.PI * 2); g.fill(); }
      raf = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [mood, levelRef]);
  return <canvas ref={ref} width={900} height={220} className="thread" aria-label="Unequal" />;
}
