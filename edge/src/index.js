// Front Worker for https://annapoorani.bala-apps.workers.dev (Workers Free).
//
// Static pages never reach this code: the assets layer serves them with the
// headers in frontend/_headers. Only /api/*, the health routes and /favicon.ico
// run here (assets.run_worker_first). Public, read-only API answers are kept in
// Cloudflare's cache for a short time so customers browsing the menu rarely
// start the Python Worker; everything else is passed straight to it.

const PUBLIC_CACHE = [
  // [pattern, seconds]
  [/^\/api\/menu\/today$/, 60],
  [/^\/api\/menu\/top$/, 300],
  [/^\/api\/settings\/public$/, 60],
  [/^\/api\/policies$/, 300],
  [/^\/api\/policies\/files\/[a-f0-9]{32}\.pdf$/, 3600],
  [/^\/api\/sop\/images\/dish-\d+-[a-f0-9]{32}\.(?:jpg|png|webp)$/, 86400],
];

// Writes that change what the cached public answers say. After one of these
// succeeds, the cached copies are dropped so the customer sees the change on
// the next request instead of up to a minute later.
const PUBLIC_DATA_WRITES = [
  /^\/api\/menu\//,
  /^\/api\/settings\//,
  /^\/api\/orders\/(?:lock|unlock|public)$/,
  /^\/api\/payments\/razorpay\/(?:verify|webhook)$/,
  /^\/api\/sop\//,
  /^\/api\/policies/,
];
const PURGE_ON_WRITE = ["/api/menu/today", "/api/menu/top", "/api/settings/public", "/api/policies"];

function changesPublicData(request, url) {
  if (["GET", "HEAD", "OPTIONS"].includes(request.method)) return false;
  return PUBLIC_DATA_WRITES.some((pattern) => pattern.test(url.pathname));
}

async function purgePublicCache(url) {
  const cache = caches.default;
  await Promise.all(PURGE_ON_WRITE.map((path) => cache.delete(new Request(new URL(path, url).toString(), { method: "GET" }))));
}

function cacheSeconds(request, url) {
  if (request.method !== "GET" || url.search) return 0;
  for (const [pattern, seconds] of PUBLIC_CACHE) {
    if (pattern.test(url.pathname)) return seconds;
  }
  return 0;
}

function forBrowser(response) {
  const out = new Response(response.body, response);
  out.headers.set("Cache-Control", "no-cache");
  return out;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const ttl = cacheSeconds(request, url);
    if (!ttl) {
      const response = await env.API.fetch(request);
      if (response.ok && changesPublicData(request, url)) ctx.waitUntil(purgePublicCache(url));
      return response;
    }

    const cache = caches.default;
    // Key on the URL only: these answers are the same for every visitor.
    const key = new Request(url.toString(), { method: "GET" });
    const hit = await cache.match(key);
    if (hit) return forBrowser(hit);

    const response = await env.API.fetch(request);
    if (response.status !== 200 || response.headers.has("Set-Cookie")) return response;

    // Only Cloudflare keeps the copy (s-maxage); browsers always ask again,
    // so a purge after an admin change reaches customers at once.
    const stored = new Response(response.body, response);
    stored.headers.set("Cache-Control", `public, max-age=0, s-maxage=${ttl}`);
    ctx.waitUntil(cache.put(key, stored.clone()));
    return forBrowser(stored);
  },
};
