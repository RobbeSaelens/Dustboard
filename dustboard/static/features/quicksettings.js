/* Quick settings at the top of the Log, History, Schedule and Options pages. Each control either filters what you see
 * (nothing is saved) or saves a setting right away, the same one you would find under Settings. */
(() => {
  const D = window.Dustboard, { api, esc, toast } = D;
  const { t } = window.I18n;
  const $ = id => document.getElementById(id);
  const seg = (name, opts, cur) => `<div class="seg" role="radiogroup" aria-label="${esc(t(name))}" data-i18n-aria-label="${name}">${opts.map(([v, l]) => `<button type="button" role="radio" aria-checked="${v === cur}" data-v="${esc(v)}" data-i18n="${l}">${esc(t(l))}</button>`).join("")}</div>`;
  const check = (id, label, on) => `<label class="sx-check qs-item" style="margin:0"><input type="checkbox" id="${id}"${on ? " checked" : ""}><span data-i18n="${label}">${esc(t(label))}</span></label>`;
  const strip = html => { const d = document.createElement("div"); d.innerHTML = html; return d; };
  const pick = (root, fn) => root.addEventListener("click", e => { const b = e.target.closest("button[data-v]"); if (!b) return; root.querySelectorAll("button[data-v]").forEach(x => x.setAttribute("aria-checked", String(x === b))); fn(b.dataset.v); });

  // ---------- Log: level filter and the two alerts people toggle most ----------
  const log = strip(`<div class="qs-item"><span data-i18n="f.qs.show">${esc(t("f.qs.show"))}</span> ${seg("f.qs.level", [["all", "f.qs.all"], ["warn", "f.qs.warnings"], ["bad", "f.qs.problems"]], "all")}</div>
    <div id="qsLogToggles" class="qs-item" style="gap:24px"></div>`);
  D.addQuick("log", log);
  pick(log, v => { $("log").dataset.filter = v === "all" ? "" : v; });
  async function loadLogToggles() {
    try {
      const [c, n] = await Promise.all([api("config"), api("notify/settings")]);
      $("qsLogToggles").innerHTML = (c.desktop ? check("qsDesk", "f.qs.desktop_alerts", c.config.desktop_notifications) : "") + check("qsDone", "f.qs.tell_done", n.events.done) + check("qsStuck", "f.qs.tell_stuck", n.events.stuck);
    } catch (_) { $("qsLogToggles").innerHTML = ""; }
  }
  log.addEventListener("change", async e => {
    const id = e.target.id;
    try {
      if (id === "qsDesk") await api("config", { desktop_notifications: e.target.checked }, "PATCH");
      else if (id === "qsDone") await api("notify/settings", { events: { ...(await api("notify/settings")).events, done: e.target.checked } }, "PUT");
      else if (id === "qsStuck") await api("notify/settings", { events: { ...(await api("notify/settings")).events, stuck: e.target.checked } }, "PUT");
      toast(t("f.qs.saved"));
    } catch (err) { toast(t("f.qs.failed", { msg: err.message })); e.target.checked = !e.target.checked; }
  });
  D.onState(() => { if (!$("qsLogToggles").children.length) loadLogToggles(); });

  // ---------- History: how many, which result, who started it ----------
  const hist = strip(`<div class="qs-item"><span data-i18n="f.qs.show">${esc(t("f.qs.show"))}</span> ${seg("f.qs.number_of_cleans", [["15", "f.qs.last_15"], ["45", "f.qs.last_45"]], "15")}</div>
    <div class="qs-item"><span data-i18n="f.qs.result">${esc(t("f.qs.result"))}</span> ${seg("f.qs.result_aria", [["all", "f.qs.all"], ["ok", "f.qs.finished"], ["bad", "f.qs.problems"]], "all")}</div>
    <div class="qs-item"><span data-i18n="f.qs.started_by">${esc(t("f.qs.started_by"))}</span> ${seg("f.qs.started_by_aria", [["all", "f.qs.anyone"], ["App", "f.qs.app"], ["Schedule", "f.qs.schedule"], ["On the robot", "f.qs.robot"]], "all")}</div>`);
  D.addQuick("hist", hist);
  const groups = hist.querySelectorAll(".seg");
  pick(groups[0], v => D.setHistoryLimit(v === "15" ? 0 : Number(v)));
  // a day heading with every row filtered away should not stay behind alone
  let tidying = false;
  function tidyDays() {
    if (tidying) return; tidying = true;
    let head = null, any = false;
    const close = () => { if (head) head.style.display = any ? "" : "none"; };
    for (const li of $("hist").children) {
      if (li.classList.contains("day-h")) { close(); head = li; any = false; }
      else if (getComputedStyle(li).display !== "none") any = true;
    }
    close(); tidying = false;
  }
  new MutationObserver(tidyDays).observe($("hist"), { childList: true });
  pick(groups[1], v => { $("hist").dataset.res = v === "all" ? "" : v; tidyDays(); });
  pick(groups[2], v => { $("hist").dataset.by = v === "all" ? "" : v; tidyDays(); });

  // ---------- Schedule: the robot's quiet hours ----------
  const sched = strip(`<div class="qs-item" id="qsDnd" hidden><span data-i18n="f.qs.quiet_hours">${esc(t("f.qs.quiet_hours"))}</span>
    <span class="qs-row"><input id="qsDndFrom" type="text" inputmode="numeric" placeholder="22:00" aria-label="${esc(t("f.qs.quiet_from"))}" data-i18n-aria-label="f.qs.quiet_from"><span data-i18n="f.qs.to">${esc(t("f.qs.to"))}</span><input id="qsDndTo" type="text" inputmode="numeric" placeholder="07:00" aria-label="${esc(t("f.qs.quiet_until"))}" data-i18n-aria-label="f.qs.quiet_until"></span>
    <span class="qs-row"><button class="sx-btn" type="button" id="qsDndSave" data-i18n="f.qs.save">${esc(t("f.qs.save"))}</button><span class="qs-msg" id="qsDndMsg" role="status"></span></span></div>`);
  D.addQuick("sched", sched);
  const note = text => { $("qsDndMsg").textContent = text || ""; };
  (async () => { try { const d = await api("dnd"); $("qsDnd").hidden = false; if (d.daily) { $("qsDndFrom").value = d.daily.start; $("qsDndTo").value = d.daily.end; } } catch (_) { /* the cloud may not offer it */ } })();
  $("qsDndSave").addEventListener("click", async () => {
    if (!confirm(t("f.qs.quiet_confirm"))) return;
    try { await api("dnd", { start: $("qsDndFrom").value.trim(), end: $("qsDndTo").value.trim() }, "PUT"); note(t("f.qs.saved")); } catch (e) { note(e.message); }
  });

  // ---------- Options: empty-bin room and the non-stop battery floor ----------
  const opts = strip(`<div class="qs-item"><span data-i18n="f.qs.empty_bin_room">${esc(t("f.qs.empty_bin_room"))}</span><span class="qs-row"><select id="qsMap" aria-label="${esc(t("f.qs.map"))}" data-i18n-aria-label="f.qs.map"></select><select id="qsRoom" aria-label="${esc(t("f.qs.room"))}" data-i18n-aria-label="f.qs.room"></select></span><span class="qs-row"><button class="sx-btn" type="button" id="qsRoomSave" data-i18n="f.qs.save">${esc(t("f.qs.save"))}</button></span></div>
    <div class="qs-item"><span data-i18n="f.qs.nonstop">${esc(t("f.qs.nonstop"))}</span><span class="qs-row"><input id="qsBat" type="text" inputmode="numeric" aria-label="${esc(t("f.qs.battery_pct"))}" data-i18n-aria-label="f.qs.battery_pct">%<button class="sx-btn" type="button" id="qsBatSave" data-i18n="f.qs.save">${esc(t("f.qs.save"))}</button></span></div>
    <span class="qs-msg" id="qsOptMsg" role="status"></span>`);
  D.addQuick("opts", opts);
  const maps = () => ((D.state && D.state.maps) || []).filter(m => (m.rooms || []).length);
  function fillRoomSelect(pick) { const m = maps().find(x => x.name === $("qsMap").value); $("qsRoom").innerHTML = m ? m.rooms.map(r => `<option>${esc(r.name)}</option>`).join("") : ""; if (m && pick && m.rooms.some(r => r.name === pick)) $("qsRoom").value = pick; }
  async function loadOpts() {
    try {
      const c = (await api("config")).config, cur = c.empty_bin_room;
      $("qsMap").innerHTML = `<option value="" data-i18n="f.qs.not_set">${esc(t("f.qs.not_set"))}</option>` + maps().map(m => `<option>${esc(m.name)}</option>`).join("");
      if (cur && maps().some(m => m.name === cur.map)) $("qsMap").value = cur.map;
      fillRoomSelect(cur && cur.room); $("qsBat").value = c.non_stop_min_battery;
    } catch (_) { /* leave the controls empty */ }
  }
  $("qsMap").addEventListener("change", () => fillRoomSelect());
  const say = text => { $("qsOptMsg").textContent = text || ""; };
  $("qsRoomSave").addEventListener("click", async () => { try { await api("config", { empty_bin_room: $("qsMap").value ? { map: $("qsMap").value, room: $("qsRoom").value } : null }, "PATCH"); say(t("f.qs.saved")); } catch (e) { say(e.message); } });
  $("qsBatSave").addEventListener("click", async () => { try { await api("config", { non_stop_min_battery: Number($("qsBat").value) }, "PATCH"); say(t("f.qs.saved")); } catch (e) { say(e.message); } });
  document.querySelector('#sideNav [data-nav="opts"]').addEventListener("click", loadOpts);
  document.querySelector('#logTabs [data-tab="opts"]').addEventListener("click", loadOpts);
})();
