const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync("marketplace/assets/buyer-orders.js", "utf8");
const targets = ["/api/buyer/orders/first/deliver", "/api/buyer/orders/second/deliver"];

function browser(fetch) {
  const cards = targets.map((deliveryUrl) => {
    const status = { textContent: "Shipped", dataset: { status: "Shipped" } };
    const feedback = { textContent: "" };
    const article = {
      querySelector(selector) {
        return {
          "[data-order-status]": status,
          "[data-delivery-status]": feedback,
        }[selector];
      },
    };
    const button = {
      disabled: false,
      hidden: true,
      dataset: { deliveryUrl },
      closest(selector) {
        assert.equal(selector, "article");
        return article;
      },
      addEventListener(type, handler) {
        assert.equal(type, "click");
        this.click = handler;
      },
    };
    return { status, feedback, button };
  });
  runInNewContext(source, {
    fetch,
    document: {
      querySelector(selector) {
        assert.equal(selector, 'meta[name="csrf-token"]');
        return { content: "page-token" };
      },
      querySelectorAll(selector) {
        assert.equal(selector, "[data-delivery-url]");
        return cards.map(({ button }) => button);
      },
    },
  });
  return cards;
}

test("confirmation posts with CSRF, prevents duplicate submissions and updates only its order", async () => {
  const requests = [];
  let resolve;
  const pending = new Promise((done) => { resolve = done; });
  const [card, other] = browser((url, options) => {
    requests.push({ url, options });
    return pending;
  });
  assert.equal(card.button.hidden, false);
  const submitted = card.button.click();
  assert.equal(card.button.disabled, true);
  assert.match(card.feedback.textContent, /Confirming delivery/);
  await card.button.click();
  assert.equal(requests.length, 1);
  const [request] = requests;
  assert.equal(request.url, targets[0]);
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.headers["X-CSRFToken"], "page-token");
  assert.equal(request.options.credentials, "same-origin");
  assert.equal(request.options.body, undefined);

  resolve({ ok: true, json: async () => ({ order: { status: "Delivered" } }) });
  await submitted;
  assert.equal(card.button.hidden, true);
  assert.equal(card.status.textContent, "Delivered");
  assert.equal(card.status.dataset.status, "Delivered");
  assert.equal(card.feedback.textContent, "Delivery confirmed.");
  assert.equal(other.button.hidden, false);
  assert.equal(other.status.textContent, "Shipped");
  assert.equal(other.status.dataset.status, "Shipped");
});

test("HTTP, unexpected response and network failures leave the order unchanged and allow retry", async () => {
  const failures = [
    async () => ({ ok: false }),
    async () => ({ ok: true, json: async () => ({ order: { status: "Shipped" } }) }),
    async () => { throw new Error("Connection lost"); },
  ];
  for (const fetch of failures) {
    const [card] = browser(fetch);
    await card.button.click();
    assert.equal(card.button.hidden, false);
    assert.equal(card.button.disabled, false);
    assert.equal(card.status.textContent, "Shipped");
    assert.equal(card.status.dataset.status, "Shipped");
    assert.match(card.feedback.textContent, /Refresh your orders and try again/);
  }
});
