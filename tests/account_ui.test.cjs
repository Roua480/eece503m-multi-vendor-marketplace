// Browser controller behavior, using Node's standard test runner and DOM/HTTP doubles.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const {webcrypto} = require("node:crypto");
const source = fs.readFileSync("marketplace/assets/accounts.js", "utf8");

function browser(storage = new Map()) {
  const node = (extra = {}) => ({textContent: "", handlers: {}, addEventListener(type, fn) {this.handlers[type] = fn;}, ...extra});
  const inputs = [{value: "1", max: "5", dataset: {product: "product-a", seller: "seller-a"}}];
  const form = node({dataset: {buyer: "buyer-a"}, elements: {shipping_address: {value: "Test address"}, coupon_code: {value: ""}, test_card_label: {value: "TEST-APPROVE"}}, querySelectorAll: () => inputs});
  const nodes = {checkout: form, result: node(), quote: node(), preview: node(), pay: node(), "new-order": node({hidden: true})};
  const requests = [];
  let status = 201;
  const context = {
    document: {getElementById: id => nodes[id] || null},
    sessionStorage: {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)},
    crypto: webcrypto, TextEncoder,
    location: {reload() {}, assign() {}},
    fetch: async (path, options) => {
      if (path === "/api/auth/csrf") return {ok: true, json: async () => ({csrf_token: "csrf"})};
      requests.push({path, options, payload: JSON.parse(options.body)});
      if (status === 0) throw new Error("Connection lost");
      if (path === "/api/coupons/preview") return {ok: true, status: 200, json: async () => ({subtotal_cents: 2000, discount_cents: 500, total_cents: 1500, currency: "USD"})};
      return {ok: status < 400, status, json: async () => status < 400 ? {order: {id: "order-a", status: "Paid", total_cents: 1234}, replayed: requests.length > 1} : {error: {message: "Rejected"}}};
    },
  };
  vm.runInNewContext(source, context);
  return {nodes, inputs, storage, requests, setStatus(value) {status = value;}, submit: () => form.handlers.submit({preventDefault() {}})};
}

test("checkout sends only contract inputs and CSRF; identical retries retain the key", async () => {
  const ui = browser();
  await ui.submit();
  await ui.submit();
  const [first, second] = ui.requests;
  assert.deepEqual(Object.keys(first.payload).sort(), ["idempotency_key", "items", "shipping_address", "test_card_label"]);
  assert.equal(first.options.headers["X-CSRFToken"], "csrf");
  assert.equal(first.payload.idempotency_key, second.payload.idempotency_key);
  assert.match(ui.nodes.result.textContent, /Paid.*12.34.*existing order/);
});

test("uncertain payment retains binding across reload and prevents changed requests", async () => {
  const ui = browser();
  ui.setStatus(0);
  await ui.submit();
  const key = ui.requests[0].payload.idempotency_key;
  const reloaded = browser(ui.storage);
  reloaded.inputs[0].value = "2";
  await reloaded.submit();
  assert.equal(reloaded.requests.length, 0);
  reloaded.inputs[0].value = "1";
  await reloaded.submit();
  assert.equal(reloaded.requests[0].payload.idempotency_key, key);
  assert.ok(!JSON.stringify([...ui.storage.values()]).includes("Test address"));
});

test("different sellers and fractional quantities never reach the payment API", async () => {
  const ui = browser();
  ui.inputs.push({value: "1", max: "5", dataset: {product: "product-b", seller: "seller-b"}});
  await ui.submit();
  assert.equal(ui.requests.length, 0);
  ui.inputs.pop();
  ui.inputs[0].value = "1.5";
  await ui.submit();
  assert.equal(ui.requests.length, 0);
});

test("unavailable integration is explained and a rejected attempt can be corrected", async () => {
  const ui = browser();
  ui.setStatus(501);
  await ui.submit();
  assert.match(ui.nodes.result.textContent, /awaiting service integration/);
  ui.inputs[0].value = "2";
  ui.setStatus(201);
  await ui.submit();
  assert.equal(ui.requests.length, 2);
  assert.notEqual(ui.requests[0].payload.idempotency_key, ui.requests[1].payload.idempotency_key);
});

test("coupon preview displays server totals without charging or sending an address", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.coupon_code.value = "FIXED500";
  await ui.nodes.preview.handlers.click();
  assert.equal(ui.requests[0].path, "/api/coupons/preview");
  assert.deepEqual(Object.keys(ui.requests[0].payload).sort(), ["coupon_code", "items"]);
  assert.match(ui.nodes.quote.textContent, /20.00.*5.00.*15.00/);
});

test("double-clicking Pay submits one request", async () => {
  const ui = browser();
  await Promise.all([ui.submit(), ui.submit()]);
  assert.equal(ui.requests.length, 1);
});
