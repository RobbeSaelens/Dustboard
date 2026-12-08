/* Quick clean: one-tap presets (named room selections), saved from the Rooms panel, managed in Settings. */
(() => {
  const D = window.Dustboard, { api, esc, toast } = D;
  const { t, tHtml } = window.I18n;
  const $ = id => document.getElementById(id);
  let items = [];

  const style = document.createElement("style");
  style.textContent = `
    .quick .quick-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px; }
    .quick-btn { display: grid; gap: 2px; min-height: 52px; padding: 8px 12px; text-align: left; border-radius: 10px; border: 1px solid var(--color-line); background: var(--color-raised); color: var(--color-text); font: 500 14px var(--font-ui); cursor: pointer; transition: background-color var(--dur-micro) var(--ease), transform var(--dur-micro) var(--ease); }
    .quick-btn small { font-weight: 400; font-size: 12px; color: var(--color-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .quick-btn:hover:not(:disabled) { background: var(--color-raised-2); }
    .quick-btn:active:not(:disabled) { transform: scale(0.98); }
    .quick-btn:disabled { cursor: not-allowed; background: var(--color-disabled); color: var(--color-muted); }
    #savePreset { margin: 8px 0 0; }
  `;
  document.head.appendChild(style);

  const panel = document.createElement("section");
  panel.className = "panel quick"; panel.hidden = true;
  panel.innerHTML = '<div class="panel-head"><h2 data-i18n="f.presets.title">Quick clean</h2></div><div class="quick-grid" id="quickGrid"></div>';
  D.addPanel(panel, "side-top");

  let idle = false;
  const isIdle = s => !!s && s.connected && !s.error && (s.phase === "charge" || (s.phase === "stop" && s.cycle === "none"));
  function render() {
    panel.hidden = !items.length;
    $("quickGrid").innerHTML = items.map(p => `<button type="button" class="quick-btn" data-id="${esc(p.id)}"${idle ? "" : " disabled"}>${esc(p.name)}<small>${esc(p.rooms.join(", "))}</small></button>`).join("");
  }
  async function load() { try { items = await api("presets"); } catch (_) { items = []; } render(); renderSettings(); }
  D.onState(s => { const now = isIdle(s); if (now !== idle) { idle = now; render(); } });
  $("quickGrid").addEventListener("click", async e => {
    const b = e.target.closest("button[data-id]"); if (!b || b.disabled) return;
    b.disabled = true;
    try { const r = await api(`presets/${encodeURIComponent(b.dataset.id)}/run`, {}); toast(r.ok ? t("f.presets.started") : t("f.presets.unconfirmed")); }
    catch (err) { toast(t("f.presets.failed", { msg: err.message })); }
    render();
  });

  // "Save as preset" under the Rooms card's Clean button
  const save = document.createElement("button");
  save.type = "button"; save.id = "savePreset"; save.className = "linkbtn"; save.textContent = t("f.presets.save"); save.dataset.i18n = "f.presets.save"; save.hidden = true;
  $("roomGo").after(save);
  const selected = () => [...document.querySelectorAll('#rooms .room[aria-pressed="true"]')];
  new MutationObserver(() => { save.hidden = !selected().length; }).observe($("rooms"), { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-pressed"] });
  save.addEventListener("click", async () => {
    const map = ((D.state && D.state.maps) || []).find(m => m.id === D.mapId), picks = selected().map(b => b.title).filter(Boolean);
    if (!map || !picks.length) return;
    const name = (prompt(t("f.presets.name_prompt"), picks.length === 1 ? picks[0] : "") || "").trim();
    if (!name) return;
    try { items = await api("presets", { items: [...items, { name, map: map.name, rooms: picks }] }, "PUT"); toast(t("f.presets.saved")); render(); renderSettings(); }
    catch (err) { toast(t("f.presets.failed", { msg: err.message })); }
  });

  // Settings: list and delete
  const box = document.createElement("div");
  const list = document.createElement("div");
  box.append(list);
  function renderSettings() {
    list.innerHTML = items.length
      ? items.map(p => `<div class="sx-row" style="justify-content:space-between"><span><b style="font-weight:500">${esc(p.name)}</b><br><span style="font-size:13px;color:var(--color-muted)">${esc(p.map)}: ${esc(p.rooms.join(", "))}</span></span><button type="button" class="sx-btn" data-del="${esc(p.id)}">${esc(t("f.presets.delete"))}</button></div>`).join("")
      : `<p style="margin:0;color:var(--color-text-2);font-size:14px">${esc(t("f.presets.none"))}</p>`;
  }
  list.addEventListener("click", async e => {
    const b = e.target.closest("button[data-del]"); if (!b) return;
    try { items = await api("presets", { items: items.filter(p => p.id !== b.dataset.del) }, "PUT"); render(); renderSettings(); } catch (err) { toast(t("f.presets.failed", { msg: err.message })); }
  });
  window.I18n.onChange(() => { render(); renderSettings(); });
  D.addSettingsSection("f.presets.section", box, load);
  load();
})();
