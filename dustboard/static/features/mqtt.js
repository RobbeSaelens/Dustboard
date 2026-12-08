(() => {
  const D = window.Dustboard;
  const { t } = window.I18n;
  const el = document.createElement("div");
  el.innerHTML = `<form class="sx-plain" autocomplete="off"><input type="text" name="username" autocomplete="username" hidden tabindex="-1" aria-hidden="true">
    <p class="sx-msg" data-i18n="f.mqtt.intro" style="color:var(--color-text-2)">Publish your robot to Home Assistant (or any MQTT client). Home Assistant finds it by itself.</p>
    <label class="sx-check"><input type="checkbox" id="mqEnabled"><span data-i18n="f.mqtt.enable">Turn the MQTT bridge on</span></label>
    <div class="sx-field"><label for="mqHost" data-i18n="f.mqtt.host">Broker host name or IP address</label><input id="mqHost" type="text" autocomplete="off" spellcheck="false" placeholder="homeassistant.local"></div>
    <div class="sx-field"><label for="mqPort" data-i18n="f.mqtt.port">Port</label><input id="mqPort" type="number" min="1" max="65535" value="1883"></div>
    <label class="sx-check"><input type="checkbox" id="mqTls"><span data-i18n="f.mqtt.tls">Use TLS (an encrypted connection, usually port 8883)</span></label>
    <div class="sx-field"><label for="mqUser" data-i18n="f.mqtt.user">Username (optional)</label><input id="mqUser" type="text" autocomplete="off" spellcheck="false"></div>
    <div class="sx-field"><label for="mqPass" data-i18n="f.mqtt.pass">Password</label><input id="mqPass" type="password" autocomplete="new-password"></div>
    <div class="sx-field"><label for="mqPrefix" data-i18n="f.mqtt.prefix">Topic prefix</label><input id="mqPrefix" type="text" autocomplete="off" spellcheck="false" placeholder="dustboard"></div>
    <div class="sx-field"><label for="mqDisc" data-i18n="f.mqtt.disc">Discovery prefix (Home Assistant's default is homeassistant)</label><input id="mqDisc" type="text" autocomplete="off" spellcheck="false" placeholder="homeassistant"></div>
    <div class="sx-row"><button class="sx-btn" id="mqSave" type="button" data-i18n="f.mqtt.save">Save</button><button class="sx-btn" id="mqTest" type="button" data-i18n="f.mqtt.test">Test connection</button></div>
    <p class="sx-msg" id="mqStatus" role="status"></p>
    <p data-i18n="f.mqtt.warning" style="margin:12px 0 0;color:var(--color-text-2);font-size:13px">Anyone who can publish to this broker can start, stop and dock the robot. Use a broker that needs a username and password, and TLS when it is not on this computer.</p></form>`;
  el.querySelector("form").addEventListener("submit", e => e.preventDefault());
  const $ = id => el.querySelector("#" + id);
  // The status line is kept as a function so it can be redrawn in another language.
  let statusFn = null, hasPw = false;
  const say = (text, good, neutral) => {
    statusFn = typeof text === "function" ? text : () => text;
    const m = $("mqStatus"); m.textContent = statusFn(); m.classList.toggle("ok", !!good); m.style.color = neutral ? "var(--color-text-2)" : "";
  };
  const redraw = () => { window.I18n.apply(el); $("mqPass").placeholder = hasPw ? t("f.mqtt.pass_saved") : ""; if (statusFn) $("mqStatus").textContent = statusFn(); };
  window.I18n.onChange(redraw);
  window.I18n.apply(el);

  function form() {
    // An empty password means "keep the saved one": the server decides, the browser never sees it.
    return {
      enabled: $("mqEnabled").checked, host: $("mqHost").value.trim(), port: Number($("mqPort").value),
      tls: $("mqTls").checked, username: $("mqUser").value, password: $("mqPass").value,
      prefix: $("mqPrefix").value.trim(), discovery_prefix: $("mqDisc").value.trim(),
    };
  }

  function show(s) {
    $("mqEnabled").checked = s.enabled; $("mqHost").value = s.host; $("mqPort").value = s.port;
    $("mqTls").checked = s.tls; $("mqUser").value = s.username; $("mqPass").value = "";
    hasPw = !!s.has_password; $("mqPass").placeholder = hasPw ? t("f.mqtt.pass_saved") : "";
    $("mqPrefix").value = s.prefix; $("mqDisc").value = s.discovery_prefix;
    const st = s.status || {};
    if (!s.enabled || !s.host) say(() => t("f.mqtt.off"), false, true);
    else if (st.connected) say(() => t("f.mqtt.connected"), true);
    else say(st.error ? () => t("f.mqtt.not_connected", { error: st.error }) : () => t("f.mqtt.connecting"), false, true);
  }

  async function load() {
    try { show(await D.api("mqtt")); } catch (e) { say(e.message); }
  }

  async function run(btn, fn) {
    btn.disabled = true;
    try { await fn(); } catch (e) { say(e.message); } finally { btn.disabled = false; }
  }

  $("mqSave").addEventListener("click", e => run(e.currentTarget, async () => {
    show(await D.api("mqtt", form(), "PUT"));
    D.toast(t("f.mqtt.toast"));
  }));
  $("mqTest").addEventListener("click", e => run(e.currentTarget, async () => {
    say(() => t("f.mqtt.testing"), false, true);
    const r = await D.api("mqtt/test", form());
    say(r.ok ? () => t("f.mqtt.test_ok") : () => t("f.mqtt.test_fail", { error: r.error || t("f.mqtt.unknown_error") }), r.ok);
  }));

  D.addSettingsSection("f.mqtt.title", el, load);
})();
