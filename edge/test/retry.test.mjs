// Run: node --test edge/test/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";

const source = readFileSync(new URL("../src/index.js", import.meta.url), "utf8");
const { default: edge } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

const SITE = "https://annapoorani.bala-apps.workers.dev";
let calls;
let hourly;

beforeEach(() => {
  calls = [];
  hourly = 0;
  console.error = () => {};
  globalThis.caches = { default: { match: async () => undefined, put: async () => {}, delete: async () => true } };
});

// The API throws for the first `failures` calls, as it does when it is reset.
function env(failures, error = new Error("Durable Object was reset")) {
  return {
    KITCHEN_API: {
      getByName: () => ({
        fetch: async (request) => {
          calls.push({ method: request.method, body: await request.text(), ip: request.headers.get("x-visitor-ip") });
          if (calls.length <= failures) throw error;
          return Response.json({ ok: true });
        },
        run_hourly: async () => { hourly += 1; },
      }),
    },
  };
}
const send = (path, init, environment) => edge.fetch(new Request(SITE + path, init), environment, { waitUntil() {} });

test("a read survives two resets", async () => {
  assert.equal((await send("/api/orders/mine", {}, env(2))).status, 200);
  assert.equal(calls.length, 3);
});

test("a public menu read survives a reset", async () => {
  assert.equal((await send("/api/menu/today", {}, env(1))).status, 200);
});

test("placing an order is repeated with the same body", async () => {
  const response = await send("/api/orders/public", { method: "POST", body: '{"a":1}' }, env(1));
  assert.equal(response.status, 200);
  assert.deepEqual(calls.map((call) => call.body), ['{"a":1}', '{"a":1}']);
});

test("other writes are sent once and answer with a clear 503", async () => {
  const response = await send("/api/orders/3/status", { method: "POST", body: "{}" }, env(1));
  assert.equal(response.status, 503);
  assert.match((await response.json()).detail, /check whether this was saved/);
  assert.equal(calls.length, 1);
});

test("an overloaded API is not hammered", async () => {
  const response = await send("/api/orders/mine", {}, env(9, Object.assign(new Error("overloaded"), { overloaded: true })));
  assert.equal(response.status, 503);
  assert.equal(calls.length, 1);
});

test("the visitor address comes from Cloudflare, not the visitor", async () => {
  await send("/api/orders/mine", { headers: { "X-Visitor-IP": "6.6.6.6", "CF-Connecting-IP": "1.2.3.4" } }, env(0));
  assert.equal(calls[0].ip, "1.2.3.4");
});

test("the hourly schedule runs the API's hourly job", async () => {
  await edge.scheduled({}, env(0));
  assert.equal(hourly, 1);
});
