/* Notification events, quiet hours, Telegram and Discord. Secrets are write-only: the page never gets them back. */
(() => {
  const D = window.Dustboard, { api, esc } = D;
  const { t } = window.I18n;
  const $ = id => document.getElementById(id);
  const box = document.createElement("div");
  box.innerHTML = `<form class="sx-plain" autocomplete="off"><input type="text" name="username" autocomplete="username" hidden tabindex="-1" aria-hidden="true">
    <p data-i18n="f.notify.intro" style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">Choose what is worth a notification. This applies to desktop notifications, ntfy, Telegram and Discord.</p>
    <div id="nvKinds"></div>
    <label class="sx-check"><input type="checkbox" id="nvQuiet"><span data-i18n="f.notify.quiet">Quiet hours: stay silent between</span></label>
    <div class="sx-row"><input id="nvFrom" type="text" style="width:96px" inputmode="numeric" placeholder="22:00" aria-label="Quiet from" data-i18n-aria-label="f.notify.from"><span data-i18n="f.notify.and" style="color:var(--color-text-2)">and</span><input id="nvTo" type="text" style="width:96px" inputmode="numeric" placeholder="07:00" aria-label="Quiet until" data-i18n-aria-label="f.notify.until"></div>
    <label class="sx-check"><input type="checkbox" id="nvUrgent"><span data-i18n="f.notify.urgent">Still tell me when the robot is stuck, has an error or the bin is missing</span></label>
    <div class="sx-field"><label for="nvTgToken" data-i18n="f.notify.tg_token">Telegram bot token (optional)</label><input id="nvTgToken" type="password" autocomplete="off" placeholder="Leave empty to keep the saved one" data-i18n-placeholder="f.notify.keep_saved"></div>
    <div class="sx-field"><label for="nvTgChat" data-i18n="f.notify.tg_chat">Telegram chat id</label><input id="nvTgChat" type="text" autocomplete="off" placeholder="123456789"></div>
    <div class="sx-field"><label for="nvDiscord" data-i18n="f.notify.discord">Discord webhook address (optional)</label><input id="nvDiscord" type="password" autocomplete="off" placeholder="Leave empty to keep the saved one" data-i18n-placeholder="f.notify.keep_saved"></div>
    <div class="sx-row"><button class="sx-btn" type="button" id="nvSave" data-i18n="f.notify.save">Save</button><button class="sx-btn" type="button" id="nvTest" data-i18n="f.notify.test">Send test to Telegram and Discord</button><button class="sx-btn danger" type="button" id="nvClear" data-i18n="f.notify.clear">Remove Telegram and Discord</button></div>
    <p class="sx-msg" id="nvMsg" role="alert"></p></form>`;
  box.querySelector("form").addEventListener("submit", e => e.preventDefault());
  const say = (text, ok) => { $("nvMsg").textContent = text || ""; $("nvMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  let cur = null;
  // The server sends English labels for the event kinds; translate the known ones, show others as sent.
  const kindLabel = (k, label) => window.I18n.has("f.notify.kind." + k) ? t("f.notify.kind." + k) : label;
  function placeholders() {
    if (!cur) return;
    $("nvTgToken").placeholder = cur.telegram.configured ? t("f.notify.tg_saved") : t("f.notify.tg_new");
    $("nvDiscord").placeholder = cur.discord ? t("f.notify.discord_saved") : "https://discord.com/api/webhooks/...";
  }
  window.I18n.onChange(() => {
    window.I18n.apply(box);
    if (cur) { const on = {}; box.querySelectorAll("[data-kind]").forEach(c => { on[c.dataset.kind] = c.checked; }); $("nvKinds").innerHTML = kindsHtml(cur.kinds, on); placeholders(); }
  });
  window.I18n.apply(box);
  const kindsHtml = (kinds, on) => Object.entries(kinds).map(([k, label]) => `<label class="sx-check"><input type="checkbox" data-kind="${esc(k)}"${on[k] ? " checked" : ""}><span>${esc(kindLabel(k, label))}</span></label>`).join("");
  function fill(s) {
    cur = s;
    $("nvKinds").innerHTML = kindsHtml(s.kinds, s.events);
    $("nvQuiet").checked = s.quiet.enabled; $("nvFrom").value = s.quiet.start; $("nvTo").value = s.quiet.end; $("nvUrgent").checked = s.quiet.urgent_ok;
    $("nvTgChat").value = s.telegram.chat_id || "";
    placeholders();
    $("nvTgToken").value = ""; $("nvDiscord").value = "";
  }
  D.addSettingsSection("f.notify.title", box, async () => { say(""); try { fill(await api("notify/settings")); } catch (e) { say(e.message); } });
  $("nvSave").addEventListener("click", async () => {
    const events = {}; box.querySelectorAll("[data-kind]").forEach(c => { events[c.dataset.kind] = c.checked; });
    const body = { events, quiet: { enabled: $("nvQuiet").checked, start: $("nvFrom").value.trim(), end: $("nvTo").value.trim(), urgent_ok: $("nvUrgent").checked } };
    if ($("nvTgToken").value || $("nvTgChat").value) body.telegram = { token: $("nvTgToken").value.trim(), chat_id: $("nvTgChat").value.trim() };
    if ($("nvDiscord").value) body.discord_url = $("nvDiscord").value.trim();
    try { fill(await api("notify/settings", body, "PUT")); say(t("f.notify.saved"), true); } catch (e) { say(e.message); }
  });
  $("nvTest").addEventListener("click", async () => {
    try { const r = await api("notify/extra-test", {}); say(r.ok ? t("f.notify.sent") : t("f.notify.failed", { list: r.failed.join(", ") }), r.ok); } catch (e) { say(e.message); }
  });
  $("nvClear").addEventListener("click", async () => {
    if (!confirm(t("f.notify.confirm_clear"))) return;
    try { fill(await api("notify/settings", { telegram: { clear: true }, clear_discord: true }, "PUT")); say(t("f.notify.removed"), true); } catch (e) { say(e.message); }
  });
})();
