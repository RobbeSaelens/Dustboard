/* Insights: last-cleaned labels and "select overdue", time estimate, Care (parts) tab, Stats tab. */
(() => {
  const D = window.Dustboard, { api, esc, toast } = D;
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
  const ago = d => d == null ? "never" : d < 1 ? "today" : d < 2 ? "1 d" : `${Math.floor(d)} d`;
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
      el.textContent = r.days == null ? "not cleaned yet" : `cleaned ${ago(r.days)}${ago(r.days) === "today" ? "" : " ago"}`;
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
    btn.textContent = `Select overdue (${ids.length})`;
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
      el.textContent = r.seconds == null ? "" : `${r.complete ? "About" : "At least"} ${Math.max(1, Math.round(r.seconds / 60))} min`;
    } catch (_) { el.textContent = ""; }
  }
  document.addEventListener("click", e => { if (e.target.closest("#rooms")) scheduleEstimate(); });
  D.onState(s => { loadFresh(false); if (s.phase === "charge" || s.phase === "hmPostMsn") scheduleEstimate(); });

  // ---------- Stats tab ----------
  const stats = document.createElement("div"); stats.className = "pane";
  let statsDays = 30;
  async function loadStats() {
    stats.innerHTML = '<p class="hint">Loading</p>';
    try {
      const s = await api(`stats?days=${statsDays}`);
      const max = Math.max(1, ...s.weeks.map(w => w.sqm)), n = s.weeks.length;
      const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      const wk = w => { const [, m, d] = w.week.split("-").map(Number); return `${d} ${MON[m - 1]}`; };
      const meters = (rows, cls) => {
        const top = Math.max(1, ...rows.map(r => r[1]));
        return `<div class="stm-list${cls ? " " + cls : ""}">${rows.map(([k, v, label]) => `<div class="stm" style="--w:${Math.round(100 * v / top)}%"><span>${esc(k)}</span><b>${esc(label ?? v)}</b></div>`).join("")}</div>`;
      };
      const by = Object.entries(s.by).sort((p, q) => q[1] - p[1]);
      stats.innerHTML =
        `<div class="tiles"><div class="tile"><span>Finished cleans</span><b>${s.finished}</b><em>last ${statsDays} days</em></div>` +
        `<div class="tile"><span>Success rate</span><b>${s.success_pct == null ? "–" : s.success_pct + "<small>%</small>"}</b><em>${s.finished} of ${s.cleans} runs</em></div>` +
        `<div class="tile"><span>Area cleaned</span><b>${Math.round(s.sqm)}<small>m²</small></b><em>finished runs</em></div>` +
        `<div class="tile"><span>Cleaning time</span><b>${s.hours}<small>h</small></b><em>finished runs</em></div></div>` +
        `<div class="st-card"><div class="st-head"><b>Area per week</b><span>m² of finished cleans</span></div>` +
        `<div class="chart" style="--n:${n}" role="img" aria-label="Area cleaned per week">${s.weeks.map((w, i) => `<div class="bc${i === n - 1 ? " now" : ""}" title="${esc(wk(w))}: ${w.sqm} m², ${w.cleans} ${w.cleans === 1 ? "clean" : "cleans"}"><u>${w.sqm ? Math.round(w.sqm) : ""}</u><i style="height:${w.sqm ? Math.max(4, Math.round(88 * w.sqm / max)) : 2}px"></i></div>`).join("")}</div>` +
        `<div class="chart-axis${n > 8 ? " dense" : ""}" style="--n:${n}">${s.weeks.map((w, i) => `<span${i === n - 1 ? ' class="now"' : ""}>${i === n - 1 ? "This week" : esc(wk(w))}</span>`).join("")}</div></div>` +
        `<div class="split"><div class="st-card"><div class="st-head"><b>Started by</b><span>${s.cleans} runs</span></div>` +
        (by.length ? meters(by) : '<p class="st-empty">No runs in this period</p>') + `</div>` +
        `<div class="st-card"><div class="st-head"><b>Gets stuck most in</b><span>${s.stuck_rooms.reduce((a, r) => a + r.count, 0)}× in total</span></div>` +
        (s.stuck_rooms.length ? meters(s.stuck_rooms.map(r => [r.name, r.count, r.count + "×"]), "bad") : '<p class="st-empty">Nothing got stuck in this period</p>') + `</div></div>`;
    } catch (e) { stats.innerHTML = `<p class="hint">${esc(e.message)}</p>`; }
  }
  D.addTab("stats", "Stats", stats, loadStats);
  const statsQs = document.createElement("div");
  statsQs.innerHTML = `<div class="qs-item">Period <div class="seg" role="radiogroup" aria-label="Period"><button type="button" role="radio" aria-checked="false" data-v="7">7 days</button><button type="button" role="radio" aria-checked="true" data-v="30">30 days</button><button type="button" role="radio" aria-checked="false" data-v="90">90 days</button></div></div>
    <div class="qs-item"><span>A room is overdue after</span><span class="qs-row"><input id="qsOverdue" type="text" inputmode="numeric" aria-label="Days">days<button class="sx-btn" type="button" id="qsOverdueSave">Save</button></span><span class="qs-msg" id="qsOverdueMsg" role="status"></span></div>`;
  D.addQuick("stats", statsQs);
  statsQs.addEventListener("click", e => {
    const b = e.target.closest("button[data-v]"); if (!b) return;
    statsQs.querySelectorAll("button[data-v]").forEach(x => x.setAttribute("aria-checked", String(x === b))); statsDays = Number(b.dataset.v); loadStats();
  });
  (async () => { try { $("qsOverdue").value = (await api("insights/settings")).overdue_days; } catch (_) { /* shown empty */ } })();
  $("qsOverdueSave").addEventListener("click", async () => {
    const m = $("qsOverdueMsg");
    try { await api("insights/settings", { overdue_days: Number($("qsOverdue").value) }, "PUT"); m.textContent = "Saved"; loadFresh(true); } catch (e) { m.textContent = e.message; }
  });

  // ---------- Care tab ----------
  const care = document.createElement("div"); care.className = "pane";
  async function loadCare() {
    care.innerHTML = '<p class="hint">Loading</p>';
    try {
      const parts = await api("parts");
      care.innerHTML = parts.map(p => `<div class="part" data-status="${esc(p.status)}" data-id="${esc(p.id)}">` +
        `<div class="part-top"><b>${esc(p.name)}${p.sku ? ` <small style="font-weight:400;color:var(--color-muted)">part ${esc(p.sku)}</small>` : ""}</b><span>${p.status === "replace" ? "Replace now" : p.left == null ? "" : `${p.left} ${esc(p.unit)} left`}</span></div>` +
        `<div class="meter" role="img" aria-label="${p.used}% used"><i style="width:${p.used}%"></i></div>` +
        `<div class="part-actions">${p.buy_url ? `<a class="mini" href="${esc(p.buy_url)}" target="_blank" rel="noopener noreferrer">Find in shop</a>` : ""}` +
        `<button type="button" class="mini" data-reset>Mark as replaced</button></div></div>`).join("") || '<p class="hint">No parts reported.</p>';
    } catch (e) { care.innerHTML = `<p class="hint">${esc(e.message)}</p>`; }
  }
  care.addEventListener("click", async e => {
    const b = e.target.closest("[data-reset]"); if (!b) return;
    const row = b.closest(".part"), name = row.querySelector("b").textContent;
    if (!confirm(`Mark "${name}" as replaced? This resets its counter at iRobot and cannot be undone.`)) return;
    b.disabled = true;
    try { await api(`parts/${encodeURIComponent(row.dataset.id)}/reset`, { confirm: true }); toast("Counter reset"); } catch (err) { toast("Failed: " + err.message); }
    loadCare();
  });
  D.addTab("care", "Care", care, loadCare);
  const careQs = document.createElement("div");
  careQs.innerHTML = `<div class="qs-item"><span>Flag a part as worn at</span><span class="qs-row"><input id="qsSoon" type="text" inputmode="numeric" aria-label="Percent used">% used<button class="sx-btn" type="button" id="qsSoonSave">Save</button></span><span class="qs-msg" id="qsSoonMsg" role="status"></span></div>`;
  D.addQuick("care", careQs);
  (async () => { try { $("qsSoon").value = (await api("insights/settings")).soon_pct; } catch (_) { /* shown empty */ } })();
  $("qsSoonSave").addEventListener("click", async () => {
    const m = $("qsSoonMsg");
    try { await api("insights/settings", { soon_pct: Number($("qsSoon").value) }, "PUT"); m.textContent = "Saved"; loadCare(); } catch (e) { m.textContent = e.message; }
  });


  // ---------- Settings: overdue threshold ----------
  const box = document.createElement("div");
  box.innerHTML = `<p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">A room counts as overdue when it was last cleaned this many days ago or never.</p>
    <div class="sx-field"><label for="sxOverdue">Overdue after (days)</label><input id="sxOverdue" type="text" inputmode="numeric" autocomplete="off"></div>
    <div class="sx-row"><button class="sx-btn" type="button" id="sxOverdueSave">Save</button></div><p class="sx-msg" id="sxOverdueMsg" role="alert"></p>`;
  D.addSettingsSection("Rooms", box, async () => { try { $("sxOverdue").value = (await api("insights/settings")).overdue_days; } catch (_) {} });
  box.querySelector("#sxOverdueSave").addEventListener("click", async () => {
    const msg = $("sxOverdueMsg"), n = Number($("sxOverdue").value);
    try { await api("insights/settings", { overdue_days: n }, "PUT"); msg.textContent = "Saved."; msg.className = "sx-msg ok"; loadFresh(true); }
    catch (e) { msg.textContent = e.message; msg.className = "sx-msg"; }
  });
})();
