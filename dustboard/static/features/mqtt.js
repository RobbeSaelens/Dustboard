(() => {
  const D = window.Dustboard;
  const el = document.createElement("div");
  el.innerHTML = `
    <p class="sx-msg" style="color:var(--color-text-2)">Publish your robot to Home Assistant (or any MQTT client). Home Assistant finds it by itself.</p>
    <label class="sx-check"><input type="checkbox" id="mqEnabled"><span>Turn the MQTT bridge on</span></label>
    <div class="sx-field"><label for="mqHost">Broker host name or IP address</label><input id="mqHost" type="text" autocomplete="off" spellcheck="false" placeholder="homeassistant.local"></div>
    <div class="sx-field"><label for="mqPort">Port</label><input id="mqPort" type="number" min="1" max="65535" value="1883"></div>
    <label class="sx-check"><input type="checkbox" id="mqTls"><span>Use TLS (an encrypted connection, usually port 8883)</span></label>
    <div class="sx-field"><label for="mqUser">Username (optional)</label><input id="mqUser" type="text" autocomplete="off" spellcheck="false"></div>
    <div class="sx-field"><label for="mqPass">Password</label><input id="mqPass" type="password" autocomplete="new-password"></div>
    <div class="sx-field"><label for="mqPrefix">Topic prefix</label><input id="mqPrefix" type="text" autocomplete="off" spellcheck="false" placeholder="dustboard"></div>
    <div class="sx-field"><label for="mqDisc">Discovery prefix (Home Assistant's default is homeassistant)</label><input id="mqDisc" type="text" autocomplete="off" spellcheck="false" placeholder="homeassistant"></div>
    <div class="sx-row"><button class="sx-btn" id="mqSave" type="button">Save</button><button class="sx-btn" id="mqTest" type="button">Test connection</button></div>
    <p class="sx-msg" id="mqStatus" role="status"></p>
    <p style="margin:12px 0 0;color:var(--color-text-2);font-size:13px">Anyone who can publish to this broker can start, stop and dock the robot. Use a broker that needs a username and password, and TLS when it is not on this computer.</p>`;
  const $ = id => el.querySelector("#" + id);
  const say = (text, good, neutral) => { const m = $("mqStatus"); m.textContent = text; m.classList.toggle("ok", !!good); m.style.color = neutral ? "var(--color-text-2)" : ""; };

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
    $("mqPass").placeholder = s.has_password ? "Saved. Leave empty to keep it." : "";
    $("mqPrefix").value = s.prefix; $("mqDisc").value = s.discovery_prefix;
    const st = s.status || {};
    if (!s.enabled || !s.host) say("The bridge is off.", false, true);
    else if (st.connected) say("Connected to the broker.", true);
    else say(st.error ? "Not connected: " + st.error : "Connecting...", false, true);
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
    D.toast("MQTT settings saved");
  }));
  $("mqTest").addEventListener("click", e => run(e.currentTarget, async () => {
    say("Testing...", false, true);
    const r = await D.api("mqtt/test", form());
    say(r.ok ? "Test passed: the broker accepted the connection." : "Test failed: " + (r.error || "unknown error"), r.ok);
  }));

  D.addSettingsSection("Home Assistant (MQTT)", el, load);
})();
