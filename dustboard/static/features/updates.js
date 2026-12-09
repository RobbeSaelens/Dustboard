/* Update notice: a dot on the version number in the top bar, and a Settings section to switch the check off or run it now.
 * The command to run is shown on the changelog page. Dustboard only tells you; it never installs anything.
 * Once you ran it, the server still runs the old code: then Settings shows a "Restart now" button. */
(() => {
  const D = window.Dustboard, { api, esc } = D;
  const { t, tHtml } = window.I18n;
  let cur = null;   // last update status, so the texts can be repainted on a language change
  const $ = id => document.getElementById(id);

  function paint(u) {
    cur = u;
    const chip = $("ver"); if (!chip) return;
    chip.classList.toggle("has-update", !!(u.available || u.restart_pending));
    chip.title = u.restart_pending ? t("f.updates.chip_restart", { installed: u.installed }) : u.available ? t("f.updates.chip_available", { latest: u.latest }) : t("f.updates.chip_new");
  }
  async function refresh(force) {
    try { const u = force ? await api("update/check", {}) : await api("update"); paint(u); return u; } catch (_) { return null; }
  }
  refresh(false);
  setInterval(() => refresh(false), 4 * 3600 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(false); });   // a local call: notices an update you just installed

  const box = document.createElement("div");
  box.innerHTML = `<p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px" data-i18n="f.updates.intro">${esc(t("f.updates.intro"))}</p>
    <label class="sx-check"><input type="checkbox" id="upCheck"><span data-i18n="f.updates.check_label">${esc(t("f.updates.check_label"))}</span></label>
    <p class="sx-facts" id="upLine"></p>
    <div class="sx-row"><button class="sx-btn" type="button" id="upNow" data-i18n="f.updates.check_now">${esc(t("f.updates.check_now"))}</button><button class="sx-btn" type="button" id="upSee" data-i18n="f.updates.how" hidden>${esc(t("f.updates.how"))}</button><button class="sx-btn" type="button" id="upRestart" data-i18n="f.updates.restart" hidden>${esc(t("f.updates.restart"))}</button></div>
    <p class="sx-msg" id="upMsg" role="status"></p>`;
  const line = u => {
    $("upLine").innerHTML = u.restart_pending ? tHtml("f.updates.restart_pending", { installed: u.installed, current: u.current }) : !u.enabled ? esc(t("f.updates.off")) : u.error ? esc(u.error) : u.available ? tHtml("f.updates.available", { latest: u.latest, current: u.current })
      : u.latest ? esc(t("f.updates.up_to_date", { current: u.current })) : esc(t("f.updates.none_yet", { current: u.current }));
    $("upRestart").hidden = !(u.restart_pending && u.can_restart); $("upSee").hidden = !u.available || u.restart_pending; $("upCheck").checked = u.enabled; $("upNow").disabled = !u.enabled;
  };
  D.addSettingsSection("f.updates.section", box, async () => { $("upMsg").textContent = ""; const u = await refresh(false); if (u) line(u); }, { first: true });
  $("upCheck").addEventListener("change", async e => {
    try { const u = await api("update/settings", { enabled: e.target.checked }, "PUT"); paint(u); line(u); } catch (err) { $("upMsg").textContent = err.message; e.target.checked = !e.target.checked; }
  });
  $("upNow").addEventListener("click", async () => {
    $("upMsg").textContent = t("f.updates.checking"); const u = await refresh(true);
    if (u) { line(u); $("upMsg").textContent = ""; } else $("upMsg").textContent = t("f.updates.check_failed");
  });
  window.I18n.onChange(() => { if (cur) { paint(cur); line(cur); } $("upMsg").textContent = ""; });
  $("upRestart").addEventListener("click", async () => {
    const b = $("upRestart"); b.disabled = true; $("upMsg").textContent = t("f.updates.restarting");
    try { await api("update/restart", {}); } catch (err) { b.disabled = false; $("upMsg").textContent = err.message || t("f.updates.restart_failed"); return; }
    // The server stops and starts again in place. Wait until it answers with the new version, then load the new page.
    const began = Date.now();
    const poll = async () => {
      try { const r = await fetch("/api/update", { credentials: "same-origin", cache: "no-store" }); if (r.ok && !(await r.json()).restart_pending) { location.reload(); return; } } catch (_) { /* still restarting */ }
      if (Date.now() - began > 60000) { b.disabled = false; $("upMsg").textContent = t("f.updates.restart_failed"); return; }
      setTimeout(poll, 1000);
    };
    setTimeout(poll, 1500);
  });
  $("upSee").addEventListener("click", () => D.openPage("changelog"));
})();
