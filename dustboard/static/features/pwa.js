(() => {
  const D = window.Dustboard;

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
    <p class="hint">Install Dustboard to open it like an app, without the browser bars. Installing and push notifications need
      <b>https</b> or <b>http://localhost</b>. A plain <b>http://</b> address on your home network will not work for either.
      See docs/INSTALL_AS_APP.md.</p>
    <p class="hint" data-k="state"></p>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
      <button class="btn" type="button" data-k="install" hidden>Install app</button>
      <button class="btn" type="button" data-k="push" hidden>Enable push</button>
      <button class="btn" type="button" data-k="test" hidden>Send test push</button>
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
    if (standalone) lines.push("Dustboard is running as an app.");
    else if (!window.isSecureContext) lines.push("This address is not secure (http), so the browser will not offer to install it or allow push. Open Dustboard over https, or on the computer that runs it at http://localhost:8799.");
    else if (!installEvent) lines.push("If your browser offers it, use its menu: \"Install app\" or \"Add to Home Screen\".");
    q("install").hidden = !installEvent || standalone;

    try { status = await D.api("push/status"); } catch (_) { status = null; }
    const push = q("push"), test = q("test");
    push.hidden = test.hidden = true;
    if (!status) lines.push("Could not read the push status.");
    else if (!status.available) lines.push("Push is not installed on this Dustboard (" + status.reason + ").");
    else if (!window.isSecureContext) lines.push("Push needs https or http://localhost.");
    else if (!("PushManager" in window) || !("Notification" in window)) lines.push("This browser does not support push. On iPhone, add Dustboard to the Home Screen first.");
    else {
      const reg = await registration;
      subscription = reg ? await reg.pushManager.getSubscription() : null;
      push.hidden = false;
      push.textContent = subscription ? "Disable push" : "Enable push";
      test.hidden = !subscription;
      lines.push(status.subscribed_count + " device" + (status.subscribed_count === 1 ? "" : "s") + " get push. " + (subscription ? "This device is one of them." : "This device is not."));
      if (Notification.permission === "denied") lines.push("Notifications are blocked for this site in the browser settings.");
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
      if (!reg) throw new Error("The service worker is not running. Push needs https or http://localhost.");
      if (subscription) {
        const endpoint = subscription.endpoint;
        await subscription.unsubscribe();
        await D.api("push/unsubscribe", { endpoint });
        say("Push is off for this device.");
      } else {
        if ((await Notification.requestPermission()) !== "granted") throw new Error("The browser did not allow notifications.");
        const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(status.public_key) });
        try { await D.api("push/subscribe", sub.toJSON()); } catch (e) { await sub.unsubscribe(); throw e; }
        say("Push is on for this device.");
      }
    } catch (e) { say(e.message || "That did not work."); }
    refresh();
  });

  q("test").addEventListener("click", async () => {
    say("");
    try { const r = await D.api("push/test", {}); say(r.sent ? "Test sent." : "Nothing was delivered. Check the Dustboard log."); } catch (e) { say(e.message); }
  });

  D.addSettingsSection("Install as an app and push", el, refresh);
  refresh();
})();
