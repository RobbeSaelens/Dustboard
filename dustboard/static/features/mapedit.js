/* Settings: rename maps (this changes the name at iRobot too). */
(() => {
  const D = window.Dustboard, { api, esc, toast } = D;
  const { t } = window.I18n;
  const box = document.createElement("div");
  function render() {
    const maps = (D.state && D.state.maps) || [];
    box.innerHTML = '<p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">' + esc(t("f.mapedit.intro")) + '</p>' +
      maps.map(m => `<div class="sx-row"><input type="text" data-name="${esc(m.id)}" value="${esc(m.name)}" maxlength="30" style="flex:1;min-width:0;height:40px;padding:0 12px;border-radius:10px;border:1px solid var(--color-line-2);background:var(--color-sunk);color:var(--color-text);font:inherit" aria-label="${esc(t("f.mapedit.aria_name", { name: m.name }))}"><button class="sx-btn" type="button" data-rename="${esc(m.id)}">${esc(t("f.mapedit.rename"))}</button></div>`).join("") +
      '<p class="sx-msg" id="meMsg" role="alert"></p>';
  }
  box.addEventListener("click", async e => {
    const b = e.target.closest("button[data-rename]"); if (!b) return;
    const input = box.querySelector(`input[data-name="${CSS.escape(b.dataset.rename)}"]`), msg = box.querySelector("#meMsg");
    b.disabled = true;
    try { const r = await api(`maps/${encodeURIComponent(b.dataset.rename)}/rename`, { name: input.value }); msg.textContent = t("f.mapedit.saved"); msg.className = "sx-msg ok"; toast(t("f.mapedit.toast")); setTimeout(render, 600); }
    catch (err) { msg.textContent = err.message; msg.className = "sx-msg"; }
    b.disabled = false;
  });
  window.I18n.onChange(() => {                        // new texts, but keep what is being typed
    const typed = {}; box.querySelectorAll("input[data-name]").forEach(i => { typed[i.dataset.name] = i.value; });
    render();
    box.querySelectorAll("input[data-name]").forEach(i => { if (i.dataset.name in typed) i.value = typed[i.dataset.name]; });
  });
  D.addSettingsSection("f.mapedit.title", box, render);
})();
