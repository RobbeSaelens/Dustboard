/* Settings: the robot's own Do Not Disturb hours. Hidden when iRobot's cloud does not answer. */
(() => {
  const D = window.Dustboard, { api } = D;
  const { t } = window.I18n;
  const $ = id => document.getElementById(id);
  const box = document.createElement("div");
  box.innerHTML = `<p data-i18n="f.dnd.intro" style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">The robot stays quiet and does not start cleans from schedules between these times. This is stored at iRobot, so the iRobot app sees it too.</p>
    <p id="dndNow" style="margin:0 0 12px;font-size:14px"></p>
    <div class="sx-row"><input id="dndFrom" type="text" inputmode="numeric" placeholder="22:00" style="width:96px" aria-label="Quiet from" data-i18n-aria-label="f.dnd.from"><span data-i18n="f.dnd.to" style="color:var(--color-text-2)">to</span><input id="dndTo" type="text" inputmode="numeric" placeholder="07:00" style="width:96px" aria-label="Quiet until" data-i18n-aria-label="f.dnd.until"><button class="sx-btn" type="button" id="dndSave" data-i18n="f.dnd.save">Save</button></div>
    <p class="sx-msg" id="dndMsg" role="alert"></p>`;
  const sec = document.createElement("div"); sec.append(box);
  const say = (text, ok) => { $("dndMsg").textContent = text || ""; $("dndMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  let last = null, lastErr = "";
  const renderNow = () => { $("dndNow").textContent = last ? (last.daily ? t("f.dnd.now", { start: last.daily.start, end: last.daily.end }) : t("f.dnd.none")) : lastErr; };
  function show(d) {
    last = d; lastErr = "";
    renderNow();
    if (d.daily) { $("dndFrom").value = d.daily.start; $("dndTo").value = d.daily.end; }
  }
  window.I18n.onChange(() => { window.I18n.apply(box); renderNow(); });
  window.I18n.apply(box);
  D.addSettingsSection("f.dnd.title", sec, async () => {
    say("");
    try { show(await api("dnd")); sec.hidden = false; } catch (e) { last = null; lastErr = e.message; renderNow(); }
  });
  $("dndSave").addEventListener("click", async () => {
    if (!confirm(t("f.dnd.confirm"))) return;
    try { show(await api("dnd", { start: $("dndFrom").value.trim(), end: $("dndTo").value.trim() }, "PUT")); say(t("f.dnd.saved"), true); } catch (e) { say(e.message); }
  });
})();
