/* The right-column "Today" card: what matters at a glance (next run, last clean, overdue rooms, worn parts). */
(() => {
  const D = window.Dustboard, { api, esc } = D;
  const { t, tHtml } = window.I18n;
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
  panel.innerHTML = '<h2 data-i18n="f.today.title">Today</h2><ul class="glance" id="glance"></ul>';
  D.addPanel(panel, "side-bottom");

  function nextRun(sched) {
    const now = new Date(); let best = null;
    for (const s of sched.filter(x => x.enabled)) for (let add = 0; add < 8; add++) {
      const d = new Date(now); d.setDate(now.getDate() + add); d.setHours(s.hour, s.min, 0, 0);
      if (s.days.includes(d.getDay()) && d > now) { if (!best || d < best.at) best = { at: d, name: s.name }; break; }
    }
    return best;
  }
  const dayWord = d => { const m = new Date(); m.setHours(0, 0, 0, 0); const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - m) / 864e5); return diff === 0 ? t("f.today.today") : diff === 1 ? t("f.today.tomorrow") : window.I18n.weekday(d.getDay(), "short"); };

  let last = 0, lastRows = [];
  // each row: [label key, () => value html, class]; kept so a language change can repaint without refetching
  const paint = () => { $("glance").innerHTML = lastRows.map(([k, v, c]) => `<li class="${c || ""}"><span>${esc(t(k))}</span><b>${v()}</b></li>`).join(""); };
  async function glance() {
    if (Date.now() - last < 120000) return; last = Date.now();
    const rows = [];
    const [sched, hist, parts, fresh] = await Promise.all([api("schedules"), api("history"), api("parts"), api("rooms/freshness")].map(p => p.catch(() => null)));
    if (sched) { const n = nextRun(sched); rows.push(["f.today.next_run", () => n ? esc(`${dayWord(n.at)} ${window.I18n.time(n.at)}`) : esc(t(sched.length ? "f.today.none_enabled" : "f.today.none_set"))]); }
    if (hist && hist[0]) { const h = hist[0]; rows.push(["f.today.last_clean", () => `${esc(D.label.what(h.what))} · ${esc(window.I18n.number(h.sqm))} m²`, h.ok ? "" : "warn"]); }
    if (fresh) { const n = Object.values(fresh.maps).flat().filter(r => r.overdue).length; rows.push(["f.today.overdue", () => esc(n ? t("f.today.to_clean", { n }) : t("f.today.none")), n ? "warn" : ""]); }
    if (parts) { const w = parts.filter(p => p.status !== "ok"); rows.push(["f.today.parts", () => w.length ? w.map(p => `${esc(D.label.part(p.name))}${p.status === "replace" ? " " + esc(t("f.today.replace")) : ""}`).join(", ") : esc(t("f.today.all_fine")), w.length ? "warn" : ""]); }
    lastRows = rows; paint();
  }
  window.I18n.onChange(paint);
  D.onState(s => { if (s.connected) glance(); });
})();
