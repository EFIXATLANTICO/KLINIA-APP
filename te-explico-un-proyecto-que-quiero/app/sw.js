const KLINIA_CACHE = "klinia-clinical-integrity-4";
const KLINIA_PWA_ASSET_CACHE = "klinia-pwa-assets-20260728-icons-v2";
const APP_SHELL = [
  "./",
  "./index.html",
  "./styles.css?v=20260806-legal-representatives",
  "./app.js?v=clinical-integrity-4",
  "./offline.html",
  "./assets/klinia-logo.svg"
];
const PWA_ASSETS = [
  "/manifest.webmanifest?v=20260728-pwa-icons-v2",
  "/favicon.ico?v=20260728-pwa-icons-v2",
  "/icons/favicon-16x16.png?v=20260728-pwa-icons-v2",
  "/icons/favicon-32x32.png?v=20260728-pwa-icons-v2",
  "/icons/favicon-48x48.png?v=20260728-pwa-icons-v2",
  "/icons/apple-touch-icon.png?v=20260728-pwa-icons-v2",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-192.png",
  "/icons/icon-maskable-512.png",
  "/icons/mstile-150x150.png?v=20260728-pwa-icons-v2"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    Promise.all([
      caches.open(KLINIA_CACHE).then((cache) => cache.addAll(APP_SHELL)),
      caches.open(KLINIA_PWA_ASSET_CACHE).then((cache) => cache.addAll(PWA_ASSETS))
    ])
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  // Preserve previous caches for offline recovery; never serve them.
  event.waitUntil(self.clients.claim());
});

async function currentAsset(request, name = KLINIA_CACHE) {
  const cache = await caches.open(name);
  return (await cache.match(request)) || (await caches.open(KLINIA_CACHE)).match("./offline.html");
}

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;

  const requestUrl = new URL(event.request.url);
  if (requestUrl.origin !== self.location.origin) return;
  if (event.request.headers.has("Authorization") || requestUrl.pathname.startsWith("/api/")) return;

  if (event.request.mode === "navigate" && ["/", "/index.html"].includes(requestUrl.pathname) && !requestUrl.search) {
    event.respondWith(
      fetch(event.request, { cache: "no-store" })
        .then((response) => {
          const copy = response.clone();
          caches.open(KLINIA_CACHE).then((cache) => cache.put("./index.html", copy)).catch(() => null);
          return response;
        })
        .catch(() => currentAsset("./offline.html"))
    );
    return;
  }

  if (
    requestUrl.pathname === "/manifest.webmanifest" ||
    requestUrl.pathname === "/favicon.ico" ||
    requestUrl.pathname.startsWith("/icons/")
  ) {
    event.respondWith(
      fetch(event.request, { cache: "no-store" })
        .then((response) => {
          const copy = response.clone();
          caches.open(KLINIA_PWA_ASSET_CACHE).then((cache) => cache.put(event.request, copy)).catch(() => null);
          return response;
        })
        .catch(() => currentAsset(event.request, KLINIA_PWA_ASSET_CACHE))
    );
    return;
  }

  if (["script", "style", "worker"].includes(event.request.destination)) {
    event.respondWith(
      fetch(event.request, { cache: "no-store" })
        .then((response) => {
          const copy = response.clone();
          caches.open(KLINIA_CACHE).then((cache) => cache.put(event.request, copy)).catch(() => null);
          return response;
        })
        .catch(() => currentAsset(event.request))
    );
    return;
  }

  if (requestUrl.pathname === "/assets/klinia-logo.svg") {
    event.respondWith(fetch(event.request).catch(() => currentAsset(event.request)));
  }
});
