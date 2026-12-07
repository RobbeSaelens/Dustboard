/* Notification events, quiet hours, Telegram and Discord. Secrets are write-only: the page never gets them back. */
(() => {
  const D = window.Dustboard, { api, esc } = D;
  const $ = id => document.getElementById(id);
  const box = document.createElement("div");
  box.innerHTML = `
    <p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">Choose what is worth a notification. This applies to desktop notifications, ntfy, Telegram and Discord.</p>
    <div id="nvKinds"></div>
    <label class="sx-check"><input type="checkbox" id="nvQuiet"><span>Quiet hours: stay silent between</span></label>
    <div class="sx-row"><input id="nvFrom" type="text" style="width:96px" inputmode="numeric" placeholder="22:00" aria-label="Quiet from"><span style="color:var(--color-text-2)">and</span><input id="nvTo" type="text" style="width:96px" inputmode="numeric" placeholder="07:00" aria-label="Quiet until"></div>
    <label class="sx-check"><input type="checkbox" id="nvUrgent"><span>Still tell me when the robot is stuck, has an error or the bin is missing</span></label>
    <div class="sx-field"><label for="nvTgToken">Telegram bot token (optional)</label><input id="nvTgToken" type="password" autocomplete="off" placeholder="Leave empty to keep the saved one"></div>
    <div class="sx-field"><label for="nvTgChat">Telegram chat id</label><input id="nvTgChat" type="text" autocomplete="off" placeholder="123456789"></div>
    <div class="sx-field"><label for="nvDiscord">Discord webhook address (optional)</label><input id="nvDiscord" type="password" autocomplete="off" placeholder="Leave empty to keep the saved one"></div>
    <div class="sx-row"><button class="sx-btn" type="button" id="nvSave">Save</button><button class="sx-btn" type="button" id="nvTest">Send test to Telegram and Discord</button><button class="sx-btn danger" type="button" id="nvClear">Remove Telegram and Discord</button></div>
    <p class="sx-msg" id="nvMsg" role="alert"></p>`;
  const say = (t, ok) => { $("nvMsg").textContent = t || ""; $("nvMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  let kinds = {};
  function fill(s) {
    kinds = s.kinds;
    $("nvKinds").innerHTML = Object.entries(s.kinds).map(([k, label]) => `<label class="sx-check"><input type="checkbox" data-kind="${esc(k)}"${s.events[k] ? " checked" : ""}><span>${esc(label)}</span></label>`).join("");
    $("nvQuiet").checked = s.quiet.enabled; $("nvFrom").value = s.quiet.start; $("nvTo").value = s.quiet.end; $("nvUrgent").checked = s.quiet.urgent_ok;
    $("nvTgChat").value = s.telegram.chat_id || ""; $("nvTgToken").placeholder = s.telegram.configured ? "Saved. Type a new token to replace it" : "Bot token from @BotFather";
    $("nvDiscord").placeholder = s.discord ? "Saved. Paste a new address to replace it" : "https://discord.com/api/webhooks/...";
    $("nvTgToken").value = ""; $("nvDiscord").value = "";
  }
  D.addSettingsSection("Notification events", box, async () => { say(""); try { fill(await api("notify/settings")); } catch (e) { say(e.message); } });
  $("nvSave").addEventListener("click", async () => {
    const events = {}; box.querySelectorAll("[data-kind]").forEach(c => { events[c.dataset.kind] = c.checked; });
    const body = { events, quiet: { enabled: $("nvQuiet").checked, start: $("nvFrom").value.trim(), end: $("nvTo").value.trim(), urgent_ok: $("nvUrgent").checked } };
    if ($("nvTgToken").value || $("nvTgChat").value) body.telegram = { token: $("nvTgToken").value.trim(), chat_id: $("nvTgChat").value.trim() };
    if ($("nvDiscord").value) body.discord_url = $("nvDiscord").value.trim();
    try { fill(await api("notify/settings", body, "PUT")); say("Saved.", true); } catch (e) { say(e.message); }
  });
  $("nvTest").addEventListener("click", async () => {
    try { const r = await api("notify/extra-test", {}); say(r.ok ? "Sent. Check Telegram and Discord." : "Failed: " + r.failed.join(", "), r.ok); } catch (e) { say(e.message); }
  });
  $("nvClear").addEventListener("click", async () => {
    if (!confirm("Remove the saved Telegram and Discord details?")) return;
    try { fill(await api("notify/settings", { telegram: { clear: true }, clear_discord: true }, "PUT")); say("Removed.", true); } catch (e) { say(e.message); }
  });
})();
