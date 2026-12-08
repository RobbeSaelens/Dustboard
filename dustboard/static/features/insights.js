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
    .tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 0 0 16px; }
    .tile { padding: 12px; border-radius: 10px; background: var(--color-sunk); border: 1px solid var(--color-line); }
    .tile b { display: block; font: 500 20px/24px var(--font-figure); font-variant-numeric: tabular-nums; }
    .tile span { font-size: 12px; color: var(--color-muted); }
    .bars { display: flex; align-items: flex-end; gap: 4px; height: 72px; margin: 4px 0 4px; }
    .bars i { flex: 1; min-height: 2px; border-radius: 3px 3px 0 0; background: var(--color-accent-soft); border-top: 2px solid var(--color-accent); }
    .bars-axis { display: flex; justify-content: space-between; font-size: 12px; color: var(--color-muted); margin-bottom: 16px; }
    .kv { display: grid; gap: 8px; margin: 0 0 16px; padding: 0; list-style: none; font-size: 14px; }
    .kv li { display: flex; justify-content: space-between; gap: 12px; color: var(--color-text-2); }
    .kv b { font-weight: 400; color: var(--color-text); }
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
      const max = Math.max(1, ...s.weeks.map(w => w.sqm));
      stats.innerHTML =
        `<div class="tiles"><div class="tile"><b>${s.finished}</b><span>finished cleans, ${statsDays} days</span></div>` +
        `<div class="tile"><b>${s.success_pct == null ? "–" : s.success_pct + "%"}</b><span>of runs finished</span></div>` +
        `<div class="tile"><b>${Math.round(s.sqm)}</b><span>m² cleaned</span></div><div class="tile"><b>${s.hours}</b><span>hours cleaning</span></div></div>` +
        `<p class="sub-h">Area per week</p><div class="bars" role="img" aria-label="Area cleaned per week">${s.weeks.map(w => `<i style="height:${Math.round(100 * w.sqm / max)}%" title="${esc(w.week)}: ${w.sqm} m², ${w.cleans} cleans"></i>`).join("")}</div>` +
        `<div class="bars-axis"><span>${esc(s.weeks[0].week.slice(5))}</span><span>this week</span></div>` +
        `<p class="sub-h">Started by</p><ul class="kv">${Object.entries(s.by).map(([k, v]) => `<li>${esc(k)}<b>${v}</b></li>`).join("") || "<li>No runs yet</li>"}</ul>` +
        (s.stuck_rooms.length ? `<p class="sub-h">Gets stuck most in</p><ul class="kv">${s.stuck_rooms.map(r => `<li>${esc(r.name)}<b>${r.count}×</b></li>`).join("")}</ul>` : "");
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
