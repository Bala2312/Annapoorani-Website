// Front Worker for https://annapoorani.bala-apps.workers.dev (Workers Free).
//
// Static pages never reach this code: the assets layer serves them with the
// headers in frontend/_headers. Only /api/*, the health routes and /favicon.ico
// run here (assets.run_worker_first). Public, read-only API answers are kept in
// Cloudflare's cache for a short time so customers browsing the menu rarely
// start the Python API; everything else is passed straight to it.
//
// The Python API runs in one Durable Object (KitchenApi in
// backend/cloudflare_worker.py), which has 30 s of CPU per request on the free
// plan instead of a Worker's 10 ms. If it restarts in the middle of a request,
// callApi() below repeats the request when that is safe.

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

const RETRY_DELAYS_MS = [150, 600];

// Requests that can be repeated without doing something twice: reads, and
// placing an order (the API returns the first order when the same basket
// arrives again within two minutes).
function canRepeat(request, url) {
  if (["GET", "HEAD"].includes(request.method)) return true;
  return request.method === "POST" && url.pathname === "/api/orders/public";
}

function kitchenApi(env) {
  // A stub is unusable after it throws, so get a new one for every attempt.
  return env.KITCHEN_API.getByName("main", { locationHint: "apac" });
}

function unavailable(repeated) {
  const detail = repeated
    ? "The kitchen server is busy. Please try again in a few seconds."
    : "The connection to the kitchen dropped. Please refresh to check whether this was saved, then try again.";
  return Response.json({ detail }, { status: 503, headers: { "Cache-Control": "no-store", "Retry-After": "5" } });
}

async function callApi(request, env, url) {
  const repeat = canRepeat(request, url);
  // A body can be read only once, so keep a copy when it may be sent again.
  const body = repeat && request.body ? await request.arrayBuffer() : null;
  const headers = new Headers(request.headers);
  // Always set here, so a visitor cannot send their own value.
  headers.set("X-Visitor-IP", request.headers.get("CF-Connecting-IP") || "");
  const copy = () => (body ? new Request(request.url, { method: request.method, headers, body }) : new Request(request, { headers }));
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await kitchenApi(env).fetch(copy());
    } catch (error) {
      console.error(`API call failed: ${request.method} ${url.pathname} attempt ${attempt + 1}: ${error}`);
      if (!repeat || error.overloaded || attempt >= RETRY_DELAYS_MS.length) return unavailable(repeat);
      await new Promise((resolve) => setTimeout(resolve, RETRY_DELAYS_MS[attempt]));
    }
  }
}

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
      const response = await callApi(request, env, url);
      if (response.ok && changesPublicData(request, url)) ctx.waitUntil(purgePublicCache(url));
      return response;
    }

    const cache = caches.default;
    // Key on the URL only: these answers are the same for every visitor.
    const key = new Request(url.toString(), { method: "GET" });
    const hit = await cache.match(key);
    if (hit) return forBrowser(hit);

    const response = await callApi(request, env, url);
    if (response.status !== 200 || response.headers.has("Set-Cookie")) return response;

    // Only Cloudflare keeps the copy (s-maxage); browsers always ask again,
    // so a purge after an admin change reaches customers at once.
    const stored = new Response(response.body, response);
    stored.headers.set("Cache-Control", `public, max-age=0, s-maxage=${ttl}`);
    ctx.waitUntil(cache.put(key, stored.clone()));
    return forBrowser(stored);
  },

  async scheduled(controller, env) {
    await kitchenApi(env).run_hourly();
  },
};
