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
  const nodes = {checkout: form, result: node(), quote: node(), preview: node(), pay: node(), "new-order": node({hidden: true}), "change-checkout": node({hidden: true}), "retry-payment": node({hidden: true}), "payment-recovery": node({hidden: true})};
  const requests = [];
  let status = 201;
  let paymentAttempted;
  let checkoutRetired;
  let errorCode;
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
      return {ok: status < 400, status, json: async () => status < 400 ? {order: {id: "11111111-1111-4111-8111-111111111111", status: "Paid", total_cents: 1234}, replayed: requests.length > 1} : {error: {code: errorCode, message: "Rejected", details: {payment_attempted: paymentAttempted, checkout_retired: checkoutRetired}}}};
    },
  };
  vm.runInNewContext(source, context);
  return {context, nodes, inputs, storage, requests, setStatus(value, attempted) {status = value; paymentAttempted = attempted;}, setRetired(value, code) {checkoutRetired = value; errorCode = code;}, submit: () => form.handlers.submit({preventDefault() {}}), retry: () => nodes["retry-payment"].handlers.click()};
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

test("unavailable integration preserves the dispatched attempt", async () => {
  const ui = browser();
  ui.setStatus(501);
  await ui.submit();
  assert.match(ui.nodes.result.textContent, /service is currently unavailable/);
  const original = ui.requests[0].payload;
  ui.inputs[0].value = "2";
  await ui.submit();
  assert.equal(ui.requests.length, 1);
  ui.setStatus(201);
  await ui.retry();
  assert.deepEqual(ui.requests[1].payload, original);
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

for (const status of [400, 401, 403, 409, 422, 429, 501]) {
  test(`an uncertain payment retains its original key after retry HTTP ${status}`, async () => {
    const ui = browser();
    ui.setStatus(0);
    await ui.submit();
    const original = ui.requests[0].payload;
    ui.setStatus(status);
    await ui.retry();
    const reloaded = browser(ui.storage);
    await reloaded.retry();
    assert.deepEqual(reloaded.requests[0].payload, original);
  });
}

for (const status of [400, 401, 403, 409, 422, 429, 501, 502, 500]) {
  test(`first HTTP ${status} with payment_attempted=false cannot retire a peer's charged attempt`, async () => {
    const ui = browser();
    // Model a peer that already charged under this key, while this request failed.
    ui.setStatus(status, false);
    await ui.submit();
    const original = ui.requests[0].payload;
    assert.equal(ui.storage.size, 1);
    assert.equal(ui.nodes["new-order"].hidden, true);
    ui.nodes["new-order"].handlers.click();
    ui.inputs[0].value = "2";
    await ui.submit();
    assert.equal(ui.requests.length, 1);
    const reloaded = browser(ui.storage);
    reloaded.setStatus(201);
    await reloaded.retry();
    assert.deepEqual(reloaded.requests[0].payload, original);
    assert.match(reloaded.nodes.result.textContent, /Paid/);
  });
}

for (const [status, attempted] of [[422, true], [422, undefined], [403, true], [403, undefined], [409, true], [409, undefined]]) {
  test(`first-request HTTP ${status} with payment_attempted=${attempted} preserves recovery`, async () => {
    const ui = browser();
    ui.setStatus(status, attempted);
    await ui.submit();
    const original = ui.requests[0].payload;
    ui.setStatus(201);
    await ui.retry();
    assert.deepEqual(ui.requests[1].payload, original);
  });
}

test("a last-unit purchase can be recovered after reload without a catalog item", async () => {
  const ui = browser();
  ui.setStatus(0);
  await ui.submit();
  const original = ui.requests[0].payload;
  const reloaded = browser(ui.storage);
  reloaded.inputs.length = 0;
  reloaded.nodes.checkout.elements.shipping_address.value = "";
  await reloaded.retry();
  assert.equal(reloaded.requests.length, 0);
  reloaded.nodes.checkout.elements.shipping_address.value = "Wrong address";
  await reloaded.retry();
  assert.equal(reloaded.requests.length, 0);
  reloaded.nodes.checkout.elements.shipping_address.value = "Test address";
  await reloaded.retry();
  assert.deepEqual(reloaded.requests[0].payload, original);
  assert.match(reloaded.nodes.result.textContent, /Paid/);
  assert.ok(!JSON.stringify([...ui.storage.values()]).includes("Test address"));
});

test("recovery uses the original items coupon and card after the visible form changes", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.coupon_code.value = "FIXED500";
  ui.nodes.checkout.elements.test_card_label.value = "TEST-DECLINE";
  ui.setStatus(0);
  await ui.submit();
  const original = ui.requests[0].payload;
  ui.inputs[0].value = "3";
  ui.nodes.checkout.elements.coupon_code.value = "OTHER";
  ui.nodes.checkout.elements.test_card_label.value = "TEST-APPROVE";
  ui.setStatus(201);
  await ui.retry();
  assert.deepEqual(ui.requests[1].payload, original);
});

test("older saved attempts remain bound and upgrade when the original form is resubmitted", async () => {
  const ui = browser();
  ui.setStatus(0);
  await ui.submit();
  const [storageKey, value] = [...ui.storage][0];
  const saved = JSON.parse(value);
  delete saved.request;
  ui.storage.set(storageKey, JSON.stringify(saved));
  const reloaded = browser(ui.storage);
  await reloaded.retry();
  assert.equal(reloaded.requests.length, 0);
  await reloaded.submit();
  assert.equal(reloaded.requests[0].payload.idempotency_key, saved.key);
});

test("a confirmed order survives reload and only an explicit new purchase clears it", async () => {
  const ui = browser();
  await ui.submit();
  const reloaded = browser(ui.storage);
  assert.match(reloaded.nodes.result.textContent, /11111111-1111-4111-8111-111111111111.*Paid/);
  assert.equal(reloaded.nodes["new-order"].hidden, false);
  reloaded.nodes["new-order"].handlers.click();
  assert.equal(ui.storage.size, 0);
});

test("an unresolved attempt cannot be cleared by the new-order handler", async () => {
  const ui = browser();
  ui.setStatus(0);
  await ui.submit();
  const before = [...ui.storage.values()];
  ui.nodes["new-order"].handlers.click();
  assert.deepEqual([...ui.storage.values()], before);
});

test("unavailable or damaged storage prevents a new payment", async () => {
  for (const storage of [new Map([["checkout-attempt-buyer-a", "not-json"]]), {get() {throw new Error("Storage blocked");}}]) {
    const ui = browser(storage);
    await ui.submit();
    assert.equal(ui.requests.length, 0);
    assert.equal(ui.nodes.pay.disabled, true);
  }
  const ui = browser();
  ui.context.sessionStorage.setItem = () => {throw new Error("Quota exceeded");};
  await ui.submit();
  assert.equal(ui.requests.length, 0);
});

function deferPreviews(ui) {
  const pending = [];
  const original = ui.context.fetch;
  ui.context.fetch = (path, options) => {
    if (path !== "/api/coupons/preview") return original(path, options);
    return new Promise(resolve => pending.push({resolve, payload: JSON.parse(options.body)}));
  };
  const waitFor = async count => {
    for (let tries = 0; pending.length < count && tries < 100; tries += 1) {
      await new Promise(resolve => setImmediate(resolve));
    }
    assert.ok(pending.length >= count, "Expected preview request did not start");
  };
  const complete = (index, total, status = 200) => pending[index].resolve({
    ok: status < 400, status,
    json: async () => status < 400 ? {subtotal_cents: total, discount_cents: 0, total_cents: total} : {error: {message: "Old quote error"}},
  });
  return {pending, waitFor, complete};
}

test("editing the cart discards a late coupon quote", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.coupon_code.value = "FIXED500";
  const deferred = deferPreviews(ui);
  const preview = ui.nodes.preview.handlers.click();
  await deferred.waitFor(1);
  ui.inputs[0].value = "2";
  ui.nodes.checkout.handlers.input();
  deferred.complete(0, 1500);
  await preview;
  assert.equal(ui.nodes.quote.textContent, "");
});

test("the latest preview wins when responses arrive out of order", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.coupon_code.value = "FIXED500";
  const deferred = deferPreviews(ui);
  const first = ui.nodes.preview.handlers.click();
  await deferred.waitFor(1);
  ui.inputs[0].value = "2";
  ui.nodes.checkout.handlers.change();
  const second = ui.nodes.preview.handlers.click();
  await deferred.waitFor(2);
  deferred.complete(1, 4000);
  await second;
  deferred.complete(0, 2000);
  await first;
  assert.match(ui.nodes.quote.textContent, /40.00/);
  assert.doesNotMatch(ui.nodes.quote.textContent, /20.00/);
});

test("a stale preview failure cannot overwrite a payment outcome", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.coupon_code.value = "FIXED500";
  const deferred = deferPreviews(ui);
  const preview = ui.nodes.preview.handlers.click();
  await deferred.waitFor(1);
  await ui.submit();
  deferred.complete(0, 0, 422);
  await preview;
  assert.match(ui.nodes.result.textContent, /Paid/);
  assert.equal(ui.nodes.quote.textContent, "");
});


test("phone forms send protected contract inputs and clear sensitive fields on success", async () => {
  const requests = [];
  const result = {textContent: ""};
  function form(fields) {
    return {fields, resetCount: 0, button: {disabled: false}, handlers: {},
      querySelector() {return this.button;}, reset() {this.resetCount++;},
      addEventListener(event, callback) {this.handlers[event] = callback;}};
  }
  const send = form({phone: "+96170123456", current_password: "Test password"});
  const verify = form({code: "123456"});
  const nodes = {result, "phone-start": send, "phone-check": verify};
  const context = {
    document: {getElementById: id => nodes[id] || null},
    FormData: class {constructor(form) {return Object.entries(form.fields)[Symbol.iterator]();}},
    fetch: async (path, options) => {
      if (path === "/api/auth/csrf") return {ok: true, json: async () => ({csrf_token: "fresh-token"})};
      requests.push({path, options});
      return {ok: true, status: 200, json: async () => ({status: "pending"})};
    },
  };
  vm.runInNewContext(source, context);
  await send.handlers.submit({preventDefault() {}});
  assert.equal(requests[0].path, "/api/auth/phone/verification");
  assert.deepEqual(JSON.parse(requests[0].options.body), send.fields);
  assert.equal(requests[0].options.headers["X-CSRFToken"], "fresh-token");
  assert.equal(send.resetCount, 1);
  assert.equal(send.button.disabled, false);
  assert.match(result.textContent, /Code sent/);
  await verify.handlers.submit({preventDefault() {}});
  assert.equal(requests[1].path, "/api/auth/phone/verification/check");
  assert.deepEqual(JSON.parse(requests[1].options.body), {code: "123456"});
  assert.equal(verify.resetCount, 1);
  assert.match(result.textContent, /Phone verified/);
});


for (const status of [403, 409, 422]) {
  test(`pre-charge rejection HTTP ${status} on an uncertain retry retains the original key`, async () => {
    const ui = browser();
    ui.setStatus(0);
    await ui.submit();
    const original = ui.requests[0].payload;
    ui.setStatus(status, false);
    await ui.retry();
    assert.equal(ui.storage.size, 1);
    const reloaded = browser(ui.storage);
    await reloaded.retry();
    assert.deepEqual(reloaded.requests[0].payload, original);
  });
}

test("local validation before dispatch permits correction without saving an attempt", async () => {
  const ui = browser();
  ui.inputs[0].value = "1.5";
  await ui.submit();
  assert.equal(ui.requests.length, 0);
  assert.equal(ui.storage.size, 0);
  ui.inputs[0].value = "1";
  await ui.submit();
  assert.equal(ui.requests.length, 1);
});


for (const status of [403, 409, 422]) {
  test(`server-confirmed retirement HTTP ${status} permits a corrected checkout`, async () => {
    const ui = browser();
    ui.nodes.checkout.elements.coupon_code.value = "EXPIRED10";
    ui.setStatus(status, false);
    ui.setRetired(true);
    await ui.submit();
    const key = ui.requests[0].payload.idempotency_key;
    assert.equal(ui.storage.size, 0);
    ui.nodes.checkout.elements.coupon_code.value = "";
    ui.setStatus(201);
    await ui.submit();
    assert.notEqual(ui.requests[1].payload.idempotency_key, key);
    assert.match(ui.nodes.result.textContent, /Paid/);
  });
}

test("a retired-key response resolves even an earlier uncertain attempt", async () => {
  const ui = browser();
  ui.setStatus(0);
  await ui.submit();
  ui.setStatus(409, false);
  ui.setRetired(undefined, "checkout_retired");
  await ui.retry();
  assert.equal(ui.storage.size, 0);
  assert.match(ui.nodes.result.textContent, /No payment was made/);
});

for (const value of [false, "true", undefined]) {
  test(`unconfirmed retirement value ${value} cannot release a key`, async () => {
    const ui = browser();
    ui.setStatus(422, false);
    ui.setRetired(value);
    await ui.submit();
    assert.equal(ui.storage.size, 1);
  });
}

test("failure to clear recovery storage after retirement keeps the original key", async () => {
  const ui = browser();
  ui.context.sessionStorage.removeItem = () => {throw new Error("Storage blocked");};
  ui.setStatus(422, false);
  ui.setRetired(true);
  await ui.submit();
  assert.equal(ui.storage.size, 1);
  assert.match(ui.nodes.result.textContent, /Unable to save/);
});


test("malformed coupon input is correctable before any key is dispatched", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.coupon_code.value = "INVALID!";
  await ui.submit();
  assert.equal(ui.requests.length, 0);
  assert.equal(ui.storage.size, 0);
  ui.nodes.checkout.elements.coupon_code.value = "";
  await ui.submit();
  assert.equal(ui.requests.length, 1);
  assert.match(ui.nodes.result.textContent, /Paid/);
});

test("unsupported address control characters do not dispatch or bind a checkout", async () => {
  const ui = browser();
  ui.nodes.checkout.elements.shipping_address.value = "Building\tStreet";
  await ui.submit();
  assert.equal(ui.requests.length, 0);
  assert.equal(ui.storage.size, 0);
  ui.nodes.checkout.elements.shipping_address.value = "Building, Street";
  await ui.submit();
  assert.equal(ui.requests.length, 1);
});


function retirementResponse(ui, status = 200, data = {checkout_retired: true}) {
  const original = ui.context.fetch;
  ui.context.fetch = async (path, options) => {
    if (path === "/api/checkout/retire") {
      ui.requests.push({path, options, payload: JSON.parse(options.body)});
      return {ok: status < 400, status, json: async () => data};
    }
    return original(path, options);
  };
}

const validOrder = {id: "11111111-1111-4111-8111-111111111111", status: "Paid", total_cents: 1234};
const malformedOrders = [
  undefined, null, [], {},
  ...[undefined, null, "", "order-a", 123, validOrder.id.toUpperCase().replace("11111111", "AAAAAAAA")].map(id => ({...validOrder, id})),
  ...[undefined, null, "Pending", "paid", true].map(status => ({...validOrder, status})),
  ...[undefined, null, "1234", true, -1, 1.5, 9000000000001, Number.MAX_SAFE_INTEGER + 1].map(total_cents => ({...validOrder, total_cents})),
];

for (const [index, order] of malformedOrders.entries()) {
  test(`malformed successful order ${index} preserves recovery across reload`, async () => {
    const ui = browser();
    const originalFetch = ui.context.fetch;
    ui.context.fetch = async (path, options) => {
      const response = await originalFetch(path, options);
      return path === "/api/checkout" ? {...response, json: async () => ({order})} : response;
    };
    await ui.submit();
    const original = ui.requests[0].payload;
    assert.match(ui.nodes.result.textContent, /Unable to confirm the order response/);
    assert.equal(JSON.parse([...ui.storage.values()][0]).order, undefined);
    assert.equal(ui.nodes["new-order"].hidden, true);
    ui.nodes["new-order"].handlers.click();
    const reloaded = browser(ui.storage);
    reloaded.inputs[0].value = "2";
    await reloaded.submit();
    assert.equal(reloaded.requests.length, 0);
    await reloaded.retry();
    assert.deepEqual(reloaded.requests[0].payload, original);
    assert.match(reloaded.nodes.result.textContent, /Paid/);
  });
}

for (const status of ["Paid", "Failed", "Shipped", "Delivered"]) {
  test(`contract order status ${status} and money boundaries permit explicit new purchase`, async () => {
    for (const total_cents of [0, 9000000000000]) {
      const ui = browser();
      const originalFetch = ui.context.fetch;
      ui.context.fetch = async (path, options) => {
        const response = await originalFetch(path, options);
        return path === "/api/checkout" ? {...response, json: async () => ({order: {...validOrder, status, total_cents}, replayed: true})} : response;
      };
      await ui.submit();
      const reloaded = browser(ui.storage);
      assert.match(reloaded.nodes.result.textContent, new RegExp(status));
      assert.equal(reloaded.nodes["new-order"].hidden, false);
      reloaded.nodes["new-order"].handlers.click();
      assert.equal(ui.storage.size, 0);
    }
  });
}

test("malformed saved order cannot authorize a new payment", async () => {
  const ui = browser();
  await ui.submit();
  const [key, value] = [...ui.storage][0];
  for (const order of malformedOrders.filter(value => value !== undefined)) {
    ui.storage.set(key, JSON.stringify({...JSON.parse(value), order}));
    const reloaded = browser(ui.storage);
    assert.equal(reloaded.nodes.pay.disabled, true);
    reloaded.nodes["new-order"].handlers.click();
    await reloaded.submit();
    assert.equal(reloaded.requests.length, 0);
    assert.equal(ui.storage.size, 1);
  }
});

test("a guard-rejected key can be closed before selecting another product", async () => {
  const ui = browser();
  ui.setStatus(403, false);
  await ui.submit();
  const key = ui.requests[0].payload.idempotency_key;
  retirementResponse(ui);
  await ui.nodes["change-checkout"].handlers.click();
  assert.deepEqual(ui.requests[1].payload, {idempotency_key: key});
  assert.equal(ui.requests[1].options.headers["X-CSRFToken"], "csrf");
  assert.equal(ui.storage.size, 0);
  assert.equal(ui.nodes["change-checkout"].hidden, true);
  ui.inputs[0].dataset.product = "another-product";
  ui.setStatus(201);
  await ui.submit();
  assert.notEqual(ui.requests[2].payload.idempotency_key, key);
  assert.match(ui.nodes.result.textContent, /Paid/);
});

for (const [status, data] of [[409, {error: {message: "May have charged"}}], [500, {}], [200, {}], [200, {checkout_retired: "true"}]]) {
  test(`unconfirmed key closure (${status}, ${JSON.stringify(data)}) keeps recovery`, async () => {
    const ui = browser();
    ui.setStatus(0);
    await ui.submit();
    const original = ui.requests[0].payload;
    retirementResponse(ui, status, data);
    await ui.nodes["change-checkout"].handlers.click();
    assert.equal(ui.storage.size, 1);
    const reloaded = browser(ui.storage);
    await reloaded.retry();
    assert.deepEqual(reloaded.requests[0].payload, original);
  });
}

test("key closure is serialized against Pay and repeated closure clicks", async () => {
  const ui = browser();
  ui.setStatus(403, false);
  await ui.submit();
  retirementResponse(ui);
  await Promise.all([ui.nodes["change-checkout"].handlers.click(), ui.submit(), ui.nodes["change-checkout"].handlers.click()]);
  assert.equal(ui.requests.length, 2);
});
