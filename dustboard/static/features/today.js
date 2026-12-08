/* The right-column "Today" card: what matters at a glance (next run, last clean, overdue rooms, worn parts). */
(() => {
  const D = window.Dustboard, { api, esc } = D;
  const $ = id => document.getElementById(id);

  const style = document.createElement("style");
  style.textContent = `
    .today h2 { margin: 0 0 12px; }
    .glance { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; font-size: 14px; }
    .glance li { display: flex; justify-content: space-between; gap: 12px; color: var(--color-text-2); }
    .glance li b { font-weight: 400; color: var(--color-text); text-align: right; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .glance li.warn b { color: var(--color-accent); }
  `;
  document.head.appendChild(style);

  const panel = document.createElement("section");
  panel.className = "panel fill today";
  panel.innerHTML = '<h2>Today</h2><ul class="glance" id="glance"></ul>';
  D.addPanel(panel, "side-bottom");

  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  function nextRun(sched) {
    const now = new Date(); let best = null;
    for (const s of sched.filter(x => x.enabled)) for (let add = 0; add < 8; add++) {
      const d = new Date(now); d.setDate(now.getDate() + add); d.setHours(s.hour, s.min, 0, 0);
      if (s.days.includes(d.getDay()) && d > now) { if (!best || d < best.at) best = { at: d, name: s.name }; break; }
    }
    return best;
  }
  const dayWord = d => { const t = new Date(); t.setHours(0, 0, 0, 0); const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - t) / 864e5); return diff === 0 ? "today" : diff === 1 ? "tomorrow" : DAYS[d.getDay()]; };

  let last = 0;
  async function glance() {
    if (Date.now() - last < 120000) return; last = Date.now();
    const rows = [];
    const [sched, hist, parts, fresh] = await Promise.all([api("schedules"), api("history"), api("parts"), api("rooms/freshness")].map(p => p.catch(() => null)));
    if (sched) { const n = nextRun(sched); rows.push(["Next scheduled run", n ? `${dayWord(n.at)} ${n.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : (sched.length ? "none enabled" : "none set")]); }
    if (hist && hist[0]) { const h = hist[0]; rows.push(["Last clean", `${esc(h.what)} · ${h.sqm} m²`, h.ok ? "" : "warn"]); }
    if (fresh) { const n = Object.values(fresh.maps).flat().filter(r => r.overdue).length; rows.push(["Rooms overdue", n ? `${n} to clean` : "none", n ? "warn" : ""]); }
    if (parts) { const w = parts.filter(p => p.status !== "ok"); rows.push(["Parts", w.length ? w.map(p => `${esc(p.name)}${p.status === "replace" ? " (replace)" : ""}`).join(", ") : "all fine", w.length ? "warn" : ""]); }
    $("glance").innerHTML = rows.map(([k, v, c]) => `<li class="${c || ""}"><span>${esc(k)}</span><b>${v}</b></li>`).join("");
  }
  D.onState(s => { if (s.connected) glance(); });
})();
