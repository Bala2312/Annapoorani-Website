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

function cacheSeconds(request, url) {
  if (request.method !== "GET" || url.search) return 0;
  for (const [pattern, seconds] of PUBLIC_CACHE) {
    if (pattern.test(url.pathname)) return seconds;
  }
  return 0;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const ttl = cacheSeconds(request, url);
    if (!ttl) return env.API.fetch(request);

    const cache = caches.default;
    // Key on the URL only: these answers are the same for every visitor.
    const key = new Request(url.toString(), { method: "GET" });
    const hit = await cache.match(key);
    if (hit) return hit;

    const response = await env.API.fetch(request);
    if (response.status !== 200 || response.headers.has("Set-Cookie")) return response;

    const stored = new Response(response.body, response);
    stored.headers.set("Cache-Control", `public, max-age=${ttl}`);
    ctx.waitUntil(cache.put(key, stored.clone()));
    return stored;
  },
};
