// Service worker: cache the app shell so JobPilot opens offline.
// API calls always go to the network (data must be fresh), falling back to an error JSON.
const CACHE = "jobpilot-v2";
const SHELL = ["/", "/static/app.css", "/static/app.js", "/static/phase2.js", "/manifest.webmanifest",
               "/static/icons/icon-192.png", "/static/icons/icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin || e.request.method !== "GET") return;
  if (url.pathname.startsWith("/api/")) {
    e.respondWith(fetch(e.request).catch(() =>
      new Response(JSON.stringify({ error: "offline" }), { status: 503, headers: { "Content-Type": "application/json" } })));
    return;
  }
  if (url.pathname === "/share-target") {  // Android share sheet -> open app on Home with the text
    e.respondWith(Response.redirect("/?share=" + encodeURIComponent(
      [url.searchParams.get("title"), url.searchParams.get("text"), url.searchParams.get("url")].filter(Boolean).join("\n")), 303));
    return;
  }
  // network-first for the shell so updates show up, cache as fallback
  e.respondWith(fetch(e.request).then((r) => {
    const copy = r.clone();
    caches.open(CACHE).then((c) => c.put(e.request, copy));
    return r;
  }).catch(() => caches.match(e.request).then((r) => r || caches.match("/"))));
});
