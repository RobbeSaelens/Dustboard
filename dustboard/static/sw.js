/* Dustboard service worker.
   It keeps only the static shell (fonts, theme, logo, icons) and shows a small offline page when a page
   cannot load. It never touches /api/*, never stores a login-protected page, and shows push notifications. */
const CACHE = "dustboard-shell-v1";
const SHELL = ["/theme.css", "/logo.svg", "/icons/icon-192.png", "/icons/icon-512.png", "/fonts/ibm-plex-sans-latin.woff2"];

const OFFLINE = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dustboard</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#171718;color:#e8e8ea;font:16px system-ui,sans-serif;text-align:center;padding:24px}
button{margin-top:16px;padding:10px 18px;border:0;border-radius:10px;background:#F2B25C;color:#171718;font:inherit;font-weight:600}</style></head>
<body><main><h1>Dustboard is not reachable</h1><p>Check that you are on the home network and that Dustboard is running.</p>
<button onclick="location.reload()">Try again</button></main></body></html>`;

function isShell(url) {
  return url.origin === self.location.origin &&
    (SHELL.includes(url.pathname) || url.pathname.startsWith("/fonts/") || url.pathname.startsWith("/icons/"));
}

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.allSettled(SHELL.map(u => c.add(u)))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

async function shell(request) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(request);
  const fresh = fetch(request).then(res => {
    if (res.ok && res.type === "basic" && !res.redirected) cache.put(request, res.clone());
    return res;
  });
  if (hit) { fresh.catch(() => {}); return hit; }
  return fresh;
}

self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;                       // live data and the login: never ours
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => new Response(OFFLINE, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } })));
    return;
  }
  if (isShell(url)) e.respondWith(shell(req));
});

self.addEventListener("push", e => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch (_) { /* plain text or empty */ }
  e.waitUntil(self.registration.showNotification(data.title || "Dustboard", {
    body: data.body || "", tag: data.tag || "dustboard", icon: "/icons/icon-192.png", badge: "/icons/icon-192.png",
  }));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
    for (const c of list) if ("focus" in c) return c.focus();
    return self.clients.openWindow("/");
  }));
});
