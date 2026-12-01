const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync("marketplace/assets/seller.js", "utf8");

function browser(fetch, kinds = ["create", "edit", "publish", "ship"]) {
  let reloads = 0;
  const forms = kinds.map((kind) => {
    const fieldset = { disabled: true };
    // Any HTML-writing regression fails the test, including malicious error replies.
    const feedback = { textContent: "", set innerHTML(value) { throw new Error("Unsafe HTML write"); } };
    return {
      dataset: { sellerForm: kind, ...(kind === "edit" ? { method: "PATCH" } : kind === "image" ? { method: "PUT" } : kind === "remove-image" ? { method: "DELETE" } : {}) },
      action: kind === "create" ? "/api/seller/products" :
        kind === "ship" ? "/api/seller/orders/order-id/ship" :
          "/api/seller/products/product-id" + (kind === "publish" ? "/publish" : ["image", "remove-image"].includes(kind) ? "/image" : ""),
      elements: { ...Object.fromEntries(Object.entries({
        name: '<script>alert("product")</script>',
        description: '</textarea><img src=x onerror=alert(1)>',
        price_usd: "12.05", stock: "3", tracking_number: '<script>alert("tracking")</script>',
      }).map(([key, value]) => [key, { value }])), image: { files: [] } },
      fieldset, feedback,
      querySelector(selector) { return selector === "fieldset" ? fieldset : feedback; },
      addEventListener(event, handler) { assert.equal(event, "submit"); this.submit = () => handler({ preventDefault() {} }); },
    };
  });
  runInNewContext(source, {
    fetch, window: { location: { reload() { reloads++; } } },
    document: {
      querySelector(selector) { assert.equal(selector, 'meta[name="csrf-token"]'); return { content: "seller-csrf" }; },
      querySelectorAll(selector) { assert.equal(selector, "[data-seller-form]"); return forms; },
    },
  });
  return { forms, get reloads() { return reloads; } };
}

test("all Seller forms send exact API fields with CSRF and refresh after verified success", async () => {
  for (const kind of ["create", "edit", "publish", "ship"]) {
    let sent;
    const ui = browser(async (url, options) => {
      sent = { url, options };
      return { ok: true, json: async () => kind === "ship" ? { order: { status: "Shipped" } } : { product: { id: "saved-id", status: kind === "publish" ? "Published" : "Draft" } } };
    }, [kind]);
    const [form] = ui.forms;
    if (kind === "edit") {
      form.elements.name.value = "Updated name";
      form.elements.description.value = "Updated description";
      form.elements.stock.value = "4";
      form.elements.price_usd.value = "012.05";
    }
    assert.equal(form.fieldset.disabled, false);
    await form.submit();
    assert.equal(sent.url, form.action);
    assert.equal(sent.options.method, kind === "edit" ? "PATCH" : "POST");
    assert.equal(sent.options.credentials, "same-origin");
    assert.equal(sent.options.redirect, "error");
    assert.equal(sent.options.headers["X-CSRFToken"], "seller-csrf");
    if (kind === "publish") {
      assert.equal(sent.options.body, undefined);
      assert.equal(sent.options.headers["Content-Type"], undefined);
    } else {
      assert.equal(sent.options.headers["Content-Type"], "application/json");
      const body = JSON.parse(sent.options.body);
      assert.deepEqual(body, kind === "ship" ? { tracking_number: form.elements.tracking_number.value } : {
        name: form.elements.name.value, description: form.elements.description.value, price_cents: 1205, stock: kind === "edit" ? 4 : 3,
      });
    }
    assert.equal(form.fieldset.disabled, true);
    assert.equal(ui.reloads, 1);
  }
});

test("renaming a product does not overwrite stock or prices changed since page load", async () => {
  let sent;
  const ui = browser(async (_url, options) => {
    sent = JSON.parse(options.body);
    return { ok: true, json: async () => ({ product: { id: "product-id" } }) };
  }, ["edit"]);
  ui.forms[0].elements.name.value = "New name";
  await ui.forms[0].submit();
  assert.deepEqual(sent, { name: "New name" });
});

test("unchanged edits do not dispatch and deliberate stock edits remain absolute", async () => {
  let sent;
  const ui = browser(async (_url, options) => {
    sent = JSON.parse(options.body);
    return { ok: true, json: async () => ({ product: { id: "product-id" } }) };
  }, ["edit"]);
  await ui.forms[0].submit();
  assert.equal(sent, undefined);
  assert.equal(ui.forms[0].fieldset.disabled, false);
  ui.forms[0].elements.stock.value = "7";
  await ui.forms[0].submit();
  assert.deepEqual(sent, { stock: 7 });
});

test("serializes edits, publishing, creation and shipping while any request is in flight", async () => {
  let finish;
  let calls = 0;
  const ui = browser(() => { calls++; return new Promise((resolve) => { finish = resolve; }); });
  const pending = ui.forms[0].submit();
  assert.ok(ui.forms.every((form) => form.fieldset.disabled));
  await Promise.all(ui.forms.map((form) => form.submit()));
  assert.equal(calls, 1);
  finish({ ok: true, json: async () => ({ product: { id: "created", status: "Draft" } }) });
  await pending;
  assert.equal(ui.reloads, 1);
});

test("price conversion preserves exact cents and accepts zero and maximum", async () => {
  for (const [value, expected] of [["0", 0], ["0.01", 1], ["1.1", 110], ["1.15", 115], ["90000000000.00", 9000000000000]]) {
    let sent;
    const ui = browser(async (_url, options) => {
      sent = JSON.parse(options.body);
      return { ok: true, json: async () => ({ product: { id: "id" } }) };
    }, ["create"]);
    ui.forms[0].elements.price_usd.value = value;
    await ui.forms[0].submit();
    assert.equal(sent.price_cents, expected);
  }
});

test("invalid price, stock, name and tracking are rejected before dispatch", async () => {
  const cases = [
    ["price_usd", "1.001"], ["price_usd", "1e2"], ["price_usd", "-1"],
    ["price_usd", "Infinity"], ["price_usd", "90000000000.01"], ["price_usd", ""],
    ["stock", "-1"], ["stock", "1.5"], ["stock", "true"], ["stock", "1000001"], ["stock", "1e2"],
    ["name", " "], ["name", "x".repeat(161)], ["description", "x".repeat(5001)],
    ["tracking_number", " "], ["tracking_number", "x".repeat(121)],
  ];
  for (const [field, value] of cases) {
    const ui = browser(() => { assert.fail("Invalid field reached the API"); }, [field === "tracking_number" ? "ship" : "create"]);
    const [form] = ui.forms;
    form.elements[field].value = value;
    await form.submit();
    assert.ok(form.feedback.textContent.length > 0);
    assert.equal(form.fieldset.disabled, false);
    assert.equal(ui.reloads, 0);
  }
});

test("validation can be corrected and rate limits retried without losing form values", async () => {
  for (const status of [422, 429]) {
    let calls = 0;
    const ui = browser(async () => {
      calls++;
      return calls === 1 ? { ok: false, status } : { ok: true, json: async () => ({ product: { id: "saved" } }) };
    }, ["create"]);
    const [form] = ui.forms;
    await form.submit();
    assert.equal(form.fieldset.disabled, false);
    assert.equal(form.elements.stock.value, "3");
    await form.submit();
    assert.equal(calls, 2);
    assert.equal(ui.reloads, 1);
  }
});

test("expired CSRF/session, forbidden actions, missing resources and conflicts require reload", async () => {
  for (const status of [400, 401, 403, 404, 409]) {
    let calls = 0;
    const ui = browser(async () => {
      calls++;
      return { ok: false, status, json: async () => ({ error: { message: '<script>alert("error")</script>' } }) };
    });
    await ui.forms[0].submit();
    assert.ok(ui.forms.every((form) => form.fieldset.disabled));
    assert.doesNotMatch(ui.forms[0].feedback.textContent, /<script>/);
    assert.match(ui.forms[0].feedback.textContent, /[Rr]eload/);
    await ui.forms[0].submit();
    assert.equal(calls, 1);
    assert.equal(ui.reloads, 0);
  }
});

test("network, server and malformed success never automatically replay an uncertain write", async () => {
  for (const fetch of [
    async () => { throw new Error("Lost response"); },
    async () => ({ ok: false, status: 500 }),
    async () => ({ ok: true, json: async () => { throw new Error("Not JSON"); } }),
    async () => ({ ok: true, json: async () => ({}) }),
  ]) {
    let calls = 0;
    const ui = browser((...args) => { calls++; return fetch(...args); });
    await ui.forms[0].submit();
    assert.match(ui.forms[0].feedback.textContent, /Reload and check your saved products or orders/);
    await ui.forms[0].submit();
    assert.equal(calls, 1);
    assert.equal(ui.reloads, 0);
    assert.ok(ui.forms.every((form) => form.fieldset.disabled));
  }
});

test("image upload sends raw bytes with CSRF and never serializes the filename", async () => {
  let sent;
  const file = { name: '../../private<script>.png', type: 'image/png', size: 123 };
  const ui = browser(async (url, options) => {
    sent = { url, options };
    return { ok: true, json: async () => ({ product: { id: 'product-id', image_url: '/api/products/product-id/image' } }) };
  }, ['image']);
  ui.forms[0].elements.image.files = [file];
  await ui.forms[0].submit();
  assert.equal(sent.options.method, 'PUT');
  assert.equal(sent.options.body, file);
  assert.equal(sent.options.headers['Content-Type'], 'image/png');
  assert.equal(sent.options.headers['X-CSRFToken'], 'seller-csrf');
  assert.equal(sent.options.credentials, 'same-origin');
  assert.equal(sent.options.redirect, 'error');
  assert.ok(!JSON.stringify(sent.options.headers).includes(file.name));
  assert.equal(ui.reloads, 1);
});

test("image removal sends DELETE without a body and confirms the illustration fallback", async () => {
  let sent;
  const ui = browser(async (_, options) => {
    sent = options;
    return { ok: true, json: async () => ({ product: { id: 'product-id', image_url: null } }) };
  }, ['remove-image']);
  await ui.forms[0].submit();
  assert.equal(sent.method, 'DELETE');
  assert.equal(sent.body, undefined);
  assert.equal(sent.headers['Content-Type'], undefined);
  assert.equal(ui.reloads, 1);
});

test("optional creation image uploads only after the draft is confirmed", async () => {
  const calls = [];
  const file = { name: 'photo.png', type: 'image/png', size: 123 };
  const ui = browser(async (url, options) => {
    calls.push({ url, options });
    return { ok: true, json: async () => ({ product: { id: 'new-id', image_url: calls.length === 2 ? '/api/products/new-id/image' : null } }) };
  }, ['create']);
  ui.forms[0].elements.image.files = [file];
  await ui.forms[0].submit();
  assert.equal(calls.length, 2);
  assert.equal(calls[0].options.method, 'POST');
  assert.ok(!JSON.parse(calls[0].options.body).image);
  assert.equal(calls[1].url, '/api/seller/products/new-id/image');
  assert.equal(calls[1].options.method, 'PUT');
  assert.equal(calls[1].options.body, file);
  assert.equal(ui.reloads, 1);
});

test("an uncertain creation image cannot repeat an already-saved draft", async () => {
  for (const failure of ['validation', 'network', 'malformed']) {
    let calls = 0;
    const ui = browser(async () => {
      calls++;
      if (calls === 1) return { ok: true, json: async () => ({ product: { id: 'created' } }) };
      if (failure === 'network') throw new Error('lost response');
      return { ok: failure === 'malformed', status: 422, json: async () => ({ product: { id: 'wrong' } }) };
    }, ['create']);
    ui.forms[0].elements.image.files = [{ type: 'image/jpeg', size: 123 }];
    await ui.forms[0].submit();
    assert.equal(calls, 2);
    assert.match(ui.forms[0].feedback.textContent, /draft was saved/i);
    assert.equal(ui.forms[0].fieldset.disabled, true);
    await ui.forms[0].submit();
    assert.equal(calls, 2);
    assert.equal(ui.reloads, 0);
  }
});

test("empty, oversized, unsupported and multiple files fail before product creation", async () => {
  for (const files of [
    [{ type: 'image/png', size: 0 }],
    [{ type: 'image/png', size: 3 * 1024 * 1024 + 1 }],
    [{ type: 'image/svg+xml', size: 100 }],
    [{ type: 'image/png', size: 100 }, { type: 'image/png', size: 100 }],
  ]) {
    let calls = 0;
    const ui = browser(async () => { calls++; }, ['create']);
    ui.forms[0].elements.image.files = files;
    await ui.forms[0].submit();
    assert.equal(calls, 0);
    assert.equal(ui.forms[0].fieldset.disabled, false);
    assert.ok(ui.forms[0].feedback.textContent);
  }
});

test("image size and media errors allow correction without rendering server text", async () => {
  for (const status of [413, 415]) {
    const ui = browser(async () => ({ ok: false, status, json: async () => ({ error: '<script>bad</script>' }) }), ['image']);
    ui.forms[0].elements.image.files = [{ type: 'image/png', size: 100 }];
    await ui.forms[0].submit();
    assert.equal(ui.forms[0].fieldset.disabled, false);
    assert.equal(ui.reloads, 0);
    assert.ok(!ui.forms[0].feedback.textContent.includes('<script>'));
  }
});
