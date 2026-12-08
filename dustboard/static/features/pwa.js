(() => {
  const D = window.Dustboard, { esc } = D;
  const { t, tHtml } = window.I18n;

  // Make the page installable. The manifest and icons are public files, so this works before and after login.
  const addLink = (rel, href, extra) => {
    const l = document.createElement("link");
    l.rel = rel; l.href = href;
    Object.assign(l, extra || {});
    document.head.appendChild(l);
  };
  addLink("manifest", "/manifest.webmanifest");
  addLink("apple-touch-icon", "/icons/apple-touch-icon.png");
  const theme = document.createElement("meta");
  theme.name = "theme-color"; theme.content = "#171718";
  document.head.appendChild(theme);

  // Browsers only allow service workers and push on https or http://localhost.
  const secure = window.isSecureContext && "serviceWorker" in navigator;
  const registration = secure
    ? navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => navigator.serviceWorker.ready).catch(() => null)
    : Promise.resolve(null);

  let installEvent = null;
  window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); installEvent = e; refresh(); });
  window.addEventListener("appinstalled", () => { installEvent = null; refresh(); });

  const el = document.createElement("div");
  el.innerHTML = `
    <p class="hint" data-i18n-html="f.pwa.intro">${tHtml("f.pwa.intro")}</p>
    <p class="hint" data-k="state"></p>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
      <button class="btn" type="button" data-k="install" data-i18n="f.pwa.install" hidden>${esc(t("f.pwa.install"))}</button>
      <button class="btn" type="button" data-k="push" hidden>${esc(t("f.pwa.enable"))}</button>
      <button class="btn" type="button" data-k="test" data-i18n="f.pwa.test" hidden>${esc(t("f.pwa.test"))}</button>
    </div>
    <p class="hint" data-k="msg" role="status"></p>`;
  const q = k => el.querySelector(`[data-k="${k}"]`);
  const say = text => { q("msg").textContent = text || ""; };

  let status = null, subscription = null;

  function keyBytes(b64) {
    const pad = "=".repeat((4 - (b64.length % 4)) % 4);
    const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, c => c.charCodeAt(0));
  }

  async function refresh() {
    const lines = [];
    const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
    if (standalone) lines.push(t("f.pwa.standalone"));
    else if (!window.isSecureContext) lines.push(t("f.pwa.insecure"));
    else if (!installEvent) lines.push(t("f.pwa.menu_hint"));
    q("install").hidden = !installEvent || standalone;

    try { status = await D.api("push/status"); } catch (_) { status = null; }
    const push = q("push"), test = q("test");
    push.hidden = test.hidden = true;
    if (!status) lines.push(t("f.pwa.status_failed"));
    else if (!status.available) lines.push(t("f.pwa.unavailable", { reason: status.reason }));
    else if (!window.isSecureContext) lines.push(t("f.pwa.needs_https"));
    else if (!("PushManager" in window) || !("Notification" in window)) lines.push(t("f.pwa.unsupported"));
    else {
      const reg = await registration;
      subscription = reg ? await reg.pushManager.getSubscription() : null;
      push.hidden = false;
      push.textContent = subscription ? t("f.pwa.disable") : t("f.pwa.enable");
      test.hidden = !subscription;
      lines.push(t("f.pwa.devices", { n: status.subscribed_count }) + " " + (subscription ? t("f.pwa.this_device_yes") : t("f.pwa.this_device_no")));
      if (Notification.permission === "denied") lines.push(t("f.pwa.blocked"));
    }
    q("state").textContent = lines.join(" ");
  }

  q("install").addEventListener("click", async () => {
    if (!installEvent) return;
    installEvent.prompt();
    await installEvent.userChoice.catch(() => null);
    installEvent = null;
    refresh();
  });

  q("push").addEventListener("click", async () => {
    say("");
    try {
      const reg = await registration;
      if (!reg) throw new Error(t("f.pwa.no_worker"));
      if (subscription) {
        const endpoint = subscription.endpoint;
        await subscription.unsubscribe();
        await D.api("push/unsubscribe", { endpoint });
        say(t("f.pwa.off"));
      } else {
        if ((await Notification.requestPermission()) !== "granted") throw new Error(t("f.pwa.denied"));
        const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(status.public_key) });
        try { await D.api("push/subscribe", sub.toJSON()); } catch (e) { await sub.unsubscribe(); throw e; }
        say(t("f.pwa.on"));
      }
    } catch (e) { say(e.message || t("f.pwa.failed")); }
    refresh();
  });

  q("test").addEventListener("click", async () => {
    say("");
    try { const r = await D.api("push/test", {}); say(r.sent ? t("f.pwa.test_sent") : t("f.pwa.test_none")); } catch (e) { say(e.message); }
  });

  window.I18n.onChange((_, initial) => { if (initial) return; say(""); refresh(); });   // not on load: refresh() just ran
  D.addSettingsSection("f.pwa.section", el, refresh);
  refresh();
})();
