/* Update notice: a dot on the version number in the top bar, and a Settings section to switch the check off or run it now.
 * The command to run is shown on the changelog page. Dustboard only tells you; it never installs anything. */
(() => {
  const D = window.Dustboard, { api, esc } = D;
  const $ = id => document.getElementById(id);

  function paint(u) {
    const chip = $("ver"); if (!chip) return;
    chip.classList.toggle("has-update", !!u.available);
    chip.title = u.available ? `Version ${u.latest} is available. Click to see how to update.` : "What is new in this version";
  }
  async function refresh(force) {
    try { const u = force ? await api("update/check", {}) : await api("update"); paint(u); return u; } catch (_) { return null; }
  }
  refresh(false);
  setInterval(() => refresh(false), 4 * 3600 * 1000);

  const box = document.createElement("div");
  box.innerHTML = `<p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">Dustboard asks GitHub for the newest release at most every four hours and tells you when there is one. It sends nothing about you or your robot and never installs anything by itself.</p>
    <label class="sx-check"><input type="checkbox" id="upCheck"><span>Check for new versions</span></label>
    <p class="sx-facts" id="upLine"></p>
    <div class="sx-row"><button class="sx-btn" type="button" id="upNow">Check now</button><button class="sx-btn" type="button" id="upSee" hidden>How to update</button></div>
    <p class="sx-msg" id="upMsg" role="status"></p>`;
  const line = u => {
    $("upLine").innerHTML = !u.enabled ? "The check is off." : u.error ? esc(u.error) : u.available ? `<b>Version ${esc(u.latest)}</b> is available (you have ${esc(u.current)}).`
      : u.latest ? `You are up to date (${esc(u.current)}).` : `No published release found yet. You have ${esc(u.current)}.`;
    $("upSee").hidden = !u.available; $("upCheck").checked = u.enabled; $("upNow").disabled = !u.enabled;
  };
  D.addSettingsSection("Updates", box, async () => { $("upMsg").textContent = ""; const u = await refresh(false); if (u) line(u); }, { first: true });
  $("upCheck").addEventListener("change", async e => {
    try { const u = await api("update/settings", { enabled: e.target.checked }, "PUT"); paint(u); line(u); } catch (err) { $("upMsg").textContent = err.message; e.target.checked = !e.target.checked; }
  });
  $("upNow").addEventListener("click", async () => {
    $("upMsg").textContent = "Checking…"; const u = await refresh(true);
    if (u) { line(u); $("upMsg").textContent = ""; } else $("upMsg").textContent = "Could not check.";
  });
  $("upSee").addEventListener("click", () => D.openPage("changelog"));
})();
