/* Insights: last-cleaned labels and "select overdue", time estimate, Care (parts) tab, Stats tab. */
(() => {
  const D = window.Dustboard, { api, esc, toast } = D;
  const I = window.I18n, { t } = I;
  const shown = el => el.isConnected && el.offsetParent !== null;
  const $ = id => document.getElementById(id);

  const style = document.createElement("style");
  style.textContent = `
    .ago { flex: none; font-size: 12px; color: var(--color-muted); font-variant-numeric: tabular-nums; }
    .room .meta-row { display: flex; gap: 8px; align-items: baseline; }
    .room[data-overdue="1"] .ago { color: var(--color-accent); }
    .est-line { margin: 8px 0 0; text-align: center; color: var(--color-text-2); font-size: 13px; min-height: 20px; }
    .overdue-btn { margin: 0 0 8px; }
    .seg.wide { overflow-x: auto; scrollbar-width: none; grid-auto-columns: minmax(max-content, 1fr); }
    .seg.wide::-webkit-scrollbar { display: none; }
    .seg.wide button { white-space: nowrap; padding: 0 12px; }
    .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(132px, 1fr)); gap: 8px; margin: 0 0 20px; }
    .tile { display: grid; gap: 2px; padding: 16px; border-radius: 12px; background: var(--color-sunk); border: 1px solid var(--color-line); }
    .tile span { font-size: 13px; color: var(--color-text-2); }
    .tile b { font: 500 28px/32px var(--font-figure); font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }
    .tile b small { font-size: 14px; color: var(--color-muted); margin-left: 4px; letter-spacing: 0; }
    .tile em { font-style: normal; font-size: 12px; color: var(--color-muted); }
    .st-card { padding: 16px; border-radius: 12px; background: var(--color-sunk); border: 1px solid var(--color-line); margin: 0 0 12px; }
    .st-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin: 0 0 12px; }
    .st-head b { font-size: 14px; font-weight: 500; }
    .st-head span { font-size: 12px; color: var(--color-muted); }
    .chart { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); gap: 8px; height: 140px; align-items: end;
      border-bottom: 1px solid var(--color-line-2);
      background: repeating-linear-gradient(to top, transparent 0, transparent 34px, var(--color-line) 34px, var(--color-line) 35px); }
    .bc { display: grid; align-content: end; justify-items: center; gap: 4px; height: 100%; min-width: 0; }
    .bc u { text-decoration: none; font-size: 12px; line-height: 16px; color: var(--color-text-2); font-variant-numeric: tabular-nums; }
    .bc i { width: 100%; max-width: 48px; min-height: 2px; border-radius: 4px 4px 0 0; background: var(--color-accent-soft); border-top: 2px solid var(--color-accent); }
    .bc.now i { background: var(--color-accent); }
    .chart-axis { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); gap: 8px; margin-top: 6px; }
    .chart-axis span { text-align: center; font-size: 12px; color: var(--color-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .chart-axis span.now { color: var(--color-accent); }
    .chart-axis.dense span:not(.now):nth-child(even) { visibility: hidden; }
    .split { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }
    .split .st-card { margin: 0; }
    .stm-list { display: grid; gap: 12px; margin: 0; padding: 0; list-style: none; }
    .stm { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; font-size: 14px; color: var(--color-text-2); }
    .stm b { font-weight: 500; color: var(--color-text); font-variant-numeric: tabular-nums; }
    .stm::after { content: ""; grid-column: 1 / -1; height: 6px; border-radius: 3px; background: linear-gradient(to right, var(--bar, var(--color-accent)) var(--w), var(--color-raised) var(--w)); }
    .stm-list.bad { --bar: var(--color-bad); }
    .st-empty { margin: 0; font-size: 13px; color: var(--color-muted); }
    .sub-h { margin: 0 0 8px; font-size: 13px; color: var(--color-muted); font-weight: 400; }
    .part { display: grid; gap: 8px; padding: 12px 0; border-top: 1px solid var(--color-line); }
    .part:first-child { border-top: 0; padding-top: 0; }
    .part-top { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; }
    .part-top b { font-weight: 500; }
    .part-top span { font-size: 13px; color: var(--color-text-2); font-variant-numeric: tabular-nums; }
    .meter { height: 6px; border-radius: 6px; background: var(--color-line-2); overflow: hidden; }
    .meter i { display: block; height: 100%; background: var(--color-good); }
    .part[data-status="soon"] .meter i { background: var(--color-accent); }
    .part[data-status="replace"] .meter i { background: var(--color-bad); }
    .part[data-status="replace"] .part-top span { color: var(--color-bad-text); }
    .part-actions { display: flex; gap: 8px; }
    .mini { height: 32px; padding: 0 12px; border-radius: 8px; border: 1px solid var(--color-line-2); background: var(--color-raised); color: var(--color-text); font: 13px var(--font-ui); cursor: pointer; text-decoration: none; display: inline-grid; place-items: center; }
    .mini:hover { background: var(--color-raised-2); }
  `;
  document.head.appendChild(style);

  // ---------- last cleaned + overdue ----------
  let fresh = null, freshAt = 0;
  let freshBusy = false;
  async function loadFresh(force) {
    if (freshBusy || (!force && Date.now() - freshAt < 300000)) return;      // also after a failure: no retry on every state message
    freshBusy = true; freshAt = Date.now();
    try { fresh = await api("rooms/freshness"); decorate(); } catch (_) { /* history may be unavailable; chips just stay plain */ }
    freshBusy = false;
  }
  function overdueIds() {
    const rows = fresh && fresh.maps[D.mapId]; return rows ? rows.filter(r => r.overdue).map(r => r.id) : [];
  }
  let decorating = false;
  function decorate() {
    if (decorating || !fresh) return;
    decorating = true; obs.disconnect();
    const rows = fresh.maps[D.mapId] || [];
    document.querySelectorAll("#rooms .room[data-room]").forEach(b => {
      const r = rows.find(x => x.id === b.dataset.room); if (!r) return;
      b.dataset.overdue = r.overdue ? "1" : "0";
      let el = b.querySelector(".ago");
      if (!el) { el = document.createElement("span"); el.className = "ago"; b.appendChild(el); }
      el.textContent = r.days == null ? t("f.insights.not_cleaned") : r.days < 1 ? t("f.insights.cleaned_today") : t("f.insights.cleaned_days", { n: Math.floor(r.days) });
    });
    let btn = $("overdueBtn");
    const ids = overdueIds();
    if (!btn) {
      btn = document.createElement("button"); btn.type = "button"; btn.id = "overdueBtn"; btn.className = "linkbtn overdue-btn";
      btn.addEventListener("click", () => {
        const todo = overdueIds();
        for (const id of todo) { const b = document.querySelector(`#rooms .room[data-room="${CSS.escape(id)}"]`); if (b && b.getAttribute("aria-pressed") !== "true" && !b.disabled) b.click(); }
      });
      $("roomGo").parentNode.insertBefore(btn, $("roomGo"));
    }
    btn.hidden = !ids.length;
    btn.textContent = t("f.insights.select_overdue", { n: ids.length });
    decorating = false; obs.observe($("rooms"), { childList: true });
  }
  const obs = new MutationObserver(() => { decorate(); scheduleEstimate(); });
  obs.observe($("rooms"), { childList: true });

  // ---------- time estimate ----------
  let estTimer = null, estKey = "";
  function scheduleEstimate() { clearTimeout(estTimer); estTimer = setTimeout(updateEstimate, 250); }
  async function updateEstimate() {
    let el = $("estLine");
    if (!el) { el = document.createElement("p"); el.id = "estLine"; el.className = "est-line"; $("roomGo").after(el); }
    const ids = [...document.querySelectorAll('#rooms .room[aria-pressed="true"]')].map(b => b.dataset.room);
    const key = D.mapId + "|" + ids.join(",") + "|" + ((D.state && D.state.settings) || {}).suctionLevel;
    if (!ids.length) { el.textContent = ""; estKey = ""; return; }
    if (key === estKey) return;
    estKey = key;
    try {
      const r = await api(`estimate?map=${encodeURIComponent(D.mapId)}&rooms=${ids.join(",")}`);
      el.textContent = r.seconds == null ? "" : t(r.complete ? "f.insights.est_about" : "f.insights.est_least", { min: Math.max(1, Math.round(r.seconds / 60)) });
    } catch (_) { el.textContent = ""; }
  }
  document.addEventListener("click", e => { if (e.target.closest("#rooms")) scheduleEstimate(); });
  I.onChange(() => { decorate(); estKey = ""; updateEstimate(); });
  D.onState(s => { loadFresh(false); if (s.phase === "charge" || s.phase === "hmPostMsn") scheduleEstimate(); });

  // ---------- Stats tab ----------
  const stats = document.createElement("div"); stats.className = "pane";
  let statsDays = 30;
  async function loadStats() {
    stats.innerHTML = `<p class="hint">${esc(t("f.insights.loading"))}</p>`;
    try {
      const s = await api(`stats?days=${statsDays}`);
      const max = Math.max(1, ...s.weeks.map(w => w.sqm)), n = s.weeks.length;
      const wk = w => { const [y, m, d] = w.week.split("-").map(Number); return `${d} ${I.date(new Date(y, m - 1, d), { month: "short" })}`; };
      const meters = (rows, cls) => {
        const top = Math.max(1, ...rows.map(r => r[1]));
        return `<div class="stm-list${cls ? " " + cls : ""}">${rows.map(([k, v, label]) => `<div class="stm" style="--w:${Math.round(100 * v / top)}%"><span>${esc(k)}</span><b>${esc(label ?? v)}</b></div>`).join("")}</div>`;
      };
      const by = Object.entries(s.by).sort((p, q) => q[1] - p[1]).map(([k, v]) => [D.label.by(k), v]);
      stats.innerHTML =
        `<div class="tiles"><div class="tile"><span>${esc(t("f.insights.finished"))}</span><b>${s.finished}</b><em>${esc(t("f.insights.last_days", { n: statsDays }))}</em></div>` +
        `<div class="tile"><span>${esc(t("f.insights.success"))}</span><b>${s.success_pct == null ? "–" : s.success_pct + "<small>%</small>"}</b><em>${esc(t("f.insights.of_runs", { finished: s.finished, runs: s.cleans }))}</em></div>` +
        `<div class="tile"><span>${esc(t("f.insights.area"))}</span><b>${Math.round(s.sqm)}<small>m²</small></b><em>${esc(t("f.insights.finished_runs"))}</em></div>` +
        `<div class="tile"><span>${esc(t("f.insights.time"))}</span><b>${I.number(s.hours)}<small>h</small></b><em>${esc(t("f.insights.finished_runs"))}</em></div></div>` +
        `<div class="st-card"><div class="st-head"><b>${esc(t("f.insights.per_week"))}</b><span>${esc(t("f.insights.per_week_unit"))}</span></div>` +
        `<div class="chart" style="--n:${n}" role="img" aria-label="${esc(t("f.insights.per_week_aria"))}">${s.weeks.map((w, i) => `<div class="bc${i === n - 1 ? " now" : ""}" title="${esc(t("f.insights.bar_title", { week: wk(w), sqm: I.number(w.sqm), n: w.cleans }))}"><u>${w.sqm ? Math.round(w.sqm) : ""}</u><i style="height:${w.sqm ? Math.max(4, Math.round(88 * w.sqm / max)) : 2}px"></i></div>`).join("")}</div>` +
        `<div class="chart-axis${n > 8 ? " dense" : ""}" style="--n:${n}">${s.weeks.map((w, i) => `<span${i === n - 1 ? ' class="now"' : ""}>${i === n - 1 ? esc(t("f.insights.this_week")) : esc(wk(w))}</span>`).join("")}</div></div>` +
        `<div class="split"><div class="st-card"><div class="st-head"><b>${esc(t("f.insights.started_by"))}</b><span>${esc(t("f.insights.runs", { n: s.cleans }))}</span></div>` +
        (by.length ? meters(by) : `<p class="st-empty">${esc(t("f.insights.no_runs"))}</p>`) + `</div>` +
        `<div class="st-card"><div class="st-head"><b>${esc(t("f.insights.stuck_most"))}</b><span>${esc(t("f.insights.stuck_total", { n: s.stuck_rooms.reduce((a, r) => a + r.count, 0) }))}</span></div>` +
        (s.stuck_rooms.length ? meters(s.stuck_rooms.map(r => [r.name === "Unknown" ? t("common.unknown") : D.label.what(r.name), r.count, r.count + "×"]), "bad") : `<p class="st-empty">${esc(t("f.insights.no_stuck"))}</p>`) + `</div></div>`;
    } catch (e) { stats.innerHTML = `<p class="hint">${esc(e.message)}</p>`; }
  }
  D.addTab("stats", "f.insights.tab_stats", stats, loadStats);
  const statsQs = document.createElement("div");
  statsQs.innerHTML = `<div class="qs-item"><span data-i18n="f.insights.period">Period</span> <div class="seg" role="radiogroup" aria-label="Period" data-i18n-aria-label="f.insights.period"><button type="button" role="radio" aria-checked="false" data-v="7">7 days</button><button type="button" role="radio" aria-checked="true" data-v="30">30 days</button><button type="button" role="radio" aria-checked="false" data-v="90">90 days</button></div></div>
    <div class="qs-item"><span data-i18n="f.insights.overdue_after">A room is overdue after</span><span class="qs-row"><input id="qsOverdue" type="text" inputmode="numeric" aria-label="Days" data-i18n-aria-label="f.insights.days_aria"><span data-i18n="f.insights.days_unit">days</span><button class="sx-btn" type="button" id="qsOverdueSave" data-i18n="f.insights.save">Save</button></span><span class="qs-msg" id="qsOverdueMsg" role="status"></span></div>`;
  const periodText = () => statsQs.querySelectorAll("button[data-v]").forEach(b => { b.textContent = t("f.insights.days", { n: Number(b.dataset.v) }); });
  periodText();
  D.addQuick("stats", statsQs);
  statsQs.addEventListener("click", e => {
    const b = e.target.closest("button[data-v]"); if (!b) return;
    statsQs.querySelectorAll("button[data-v]").forEach(x => x.setAttribute("aria-checked", String(x === b))); statsDays = Number(b.dataset.v); loadStats();
  });
  (async () => { try { $("qsOverdue").value = (await api("insights/settings")).overdue_days; } catch (_) { /* shown empty */ } })();
  $("qsOverdueSave").addEventListener("click", async () => {
    const m = $("qsOverdueMsg");
    try { await api("insights/settings", { overdue_days: Number($("qsOverdue").value) }, "PUT"); m.textContent = t("f.insights.saved_short"); loadFresh(true); } catch (e) { m.textContent = e.message; }
  });

  // ---------- Care tab ----------
  const care = document.createElement("div"); care.className = "pane";
  const UNITS = { h: "f.insights.unit_h", cleans: "f.insights.unit_cleans", empties: "f.insights.unit_empties" };
  async function loadCare() {
    care.innerHTML = `<p class="hint">${esc(t("f.insights.loading"))}</p>`;
    try {
      const parts = await api("parts");
      care.innerHTML = parts.map(p => `<div class="part" data-status="${esc(p.status)}" data-id="${esc(p.id)}">` +
        `<div class="part-top"><b>${esc(D.label.part(p.name))}${p.sku ? ` <small style="font-weight:400;color:var(--color-muted)">${esc(t("f.insights.part_sku", { sku: p.sku }))}</small>` : ""}</b><span>${p.status === "replace" ? esc(t("f.insights.replace_now")) : p.left == null ? "" : esc(t("f.insights.left", { left: p.left, unit: UNITS[p.unit] ? t(UNITS[p.unit]) : p.unit }))}</span></div>` +
        `<div class="meter" role="img" aria-label="${esc(t("f.insights.used_aria", { n: p.used }))}"><i style="width:${p.used}%"></i></div>` +
        `<div class="part-actions">${p.buy_url ? `<a class="mini" href="${esc(p.buy_url)}" target="_blank" rel="noopener noreferrer">${esc(t("f.insights.shop"))}</a>` : ""}` +
        `<button type="button" class="mini" data-reset>${esc(t("f.insights.mark_replaced"))}</button></div></div>`).join("") || `<p class="hint">${esc(t("f.insights.no_parts"))}</p>`;
    } catch (e) { care.innerHTML = `<p class="hint">${esc(e.message)}</p>`; }
  }
  care.addEventListener("click", async e => {
    const b = e.target.closest("[data-reset]"); if (!b) return;
    const row = b.closest(".part"), name = row.querySelector("b").textContent;
    if (!confirm(t("f.insights.confirm_reset", { name }))) return;
    b.disabled = true;
    try { await api(`parts/${encodeURIComponent(row.dataset.id)}/reset`, { confirm: true }); toast(t("f.insights.counter_reset")); } catch (err) { toast(t("f.insights.failed", { error: err.message })); }
    loadCare();
  });
  D.addTab("care", "f.insights.tab_care", care, loadCare);
  const careQs = document.createElement("div");
  careQs.innerHTML = `<div class="qs-item"><span data-i18n="f.insights.flag_worn">Flag a part as worn at</span><span class="qs-row"><input id="qsSoon" type="text" inputmode="numeric" aria-label="Percent used" data-i18n-aria-label="f.insights.pct_aria"><span data-i18n="f.insights.pct_used">% used</span><button class="sx-btn" type="button" id="qsSoonSave" data-i18n="f.insights.save">Save</button></span><span class="qs-msg" id="qsSoonMsg" role="status"></span></div>`;
  D.addQuick("care", careQs);
  (async () => { try { $("qsSoon").value = (await api("insights/settings")).soon_pct; } catch (_) { /* shown empty */ } })();
  $("qsSoonSave").addEventListener("click", async () => {
    const m = $("qsSoonMsg");
    try { await api("insights/settings", { soon_pct: Number($("qsSoon").value) }, "PUT"); m.textContent = t("f.insights.saved_short"); loadCare(); } catch (e) { m.textContent = e.message; }
  });


  // ---------- Settings: overdue threshold ----------
  const box = document.createElement("div");
  box.innerHTML = `<p data-i18n="f.insights.overdue_intro" style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">A room counts as overdue when it was last cleaned this many days ago or never.</p>
    <div class="sx-field"><label for="sxOverdue" data-i18n="f.insights.overdue_label">Overdue after (days)</label><input id="sxOverdue" type="text" inputmode="numeric" autocomplete="off"></div>
    <div class="sx-row"><button class="sx-btn" type="button" id="sxOverdueSave" data-i18n="f.insights.save">Save</button></div><p class="sx-msg" id="sxOverdueMsg" role="alert"></p>`;
  D.addSettingsSection("f.insights.rooms_title", box, async () => { try { $("sxOverdue").value = (await api("insights/settings")).overdue_days; } catch (_) {} });
  box.querySelector("#sxOverdueSave").addEventListener("click", async () => {
    const msg = $("sxOverdueMsg"), n = Number($("sxOverdue").value);
    try { await api("insights/settings", { overdue_days: n }, "PUT"); msg.textContent = t("f.insights.saved"); msg.className = "sx-msg ok"; loadFresh(true); }
    catch (e) { msg.textContent = e.message; msg.className = "sx-msg"; }
  });

  const retext = () => { I.apply(statsQs); I.apply(careQs); I.apply(box); periodText(); };
  retext();
  I.onChange(() => {
    retext();
    if (shown(stats)) loadStats();
    if (shown(care)) loadCare();
  });
})();
