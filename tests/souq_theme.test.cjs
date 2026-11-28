const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");
const source = readFileSync("marketplace/assets/accounts.js", "utf8");

function browser({ saved = null, dark = false, blocked = false } = {}) {
  const storage = new Map(saved === null ? [] : [["souq-theme", saved]]);
  const root = { dataset: {} };
  const listeners = {};
  const system = { matches: dark, addEventListener(type, handler) { this.change = handler; } };
  let buttons = [];
  const document = {
    documentElement: root,
    getElementById() { return null; },
    querySelectorAll(selector) { assert.equal(selector, "[data-theme-toggle]"); return buttons; },
    addEventListener(type, handler) { (listeners[type] ||= []).push(handler); },
  };
  const context = {
    document, window: { matchMedia(query) { assert.equal(query, "(prefers-color-scheme: dark)"); return system; } },
    fetch() { assert.fail("Theme bootstrap must not make API requests"); },
    localStorage: {
      getItem(key) { if (blocked) throw new Error("Blocked"); return storage.get(key) ?? null; },
      setItem(key, value) { if (blocked) throw new Error("Blocked"); storage.set(key, value); },
    },
  };
  const run = () => runInNewContext(source, context);
  run();
  const ready = () => {
    buttons = [{ hidden: true, attributes: {}, setAttribute(k, v) { this.attributes[k] = v; } }];
    for (const handler of listeners.DOMContentLoaded || []) handler();
    return buttons[0];
  };
  const click = (toggle = true) => {
    for (const handler of listeners.click || []) handler({ target: { closest() { return toggle ? buttons[0] : null; } } });
  };
  return { root, storage, system, ready, click, run, listeners };
}

test("system preference applies before DOM readiness and the toggle is accessible after parsing", () => {
  for (const dark of [true, false]) {
    const ui = browser({ dark });
    assert.equal(ui.root.dataset.theme, dark ? "dark" : "light");
    const button = ui.ready();
    assert.equal(button.hidden, false);
    assert.equal(button.attributes["aria-pressed"], String(dark));
    assert.equal(button.attributes["aria-label"], dark ? "Switch to light mode" : "Switch to dark mode");
    assert.equal(ui.storage.size, 0);
  }
});

test("saved themes override the system and persist after toggling and navigating", () => {
  const ui = browser({ saved: "light", dark: true });
  const button = ui.ready();
  assert.equal(ui.root.dataset.theme, "light");
  ui.click();
  assert.equal(ui.root.dataset.theme, "dark");
  assert.equal(ui.storage.get("souq-theme"), "dark");
  assert.equal(button.attributes["aria-label"], "Switch to light mode");
  const reloaded = browser({ saved: ui.storage.get("souq-theme"), dark: false });
  assert.equal(reloaded.root.dataset.theme, "dark");
  assert.deepEqual([...ui.storage.keys()], ["souq-theme"]);
});

test("system changes follow the OS until the user explicitly selects a theme", () => {
  const ui = browser();
  ui.ready();
  ui.system.matches = true;
  ui.system.change();
  assert.equal(ui.root.dataset.theme, "dark");
  ui.click();
  assert.equal(ui.root.dataset.theme, "light");
  ui.system.change();
  assert.equal(ui.root.dataset.theme, "light");
});

test("blocked storage and invalid saved values cannot break the page", () => {
  const blocked = browser({ blocked: true });
  blocked.ready(); blocked.click();
  assert.equal(blocked.root.dataset.theme, "dark");
  const invalid = browser({ saved: '<script>alert(1)</script>', dark: true });
  invalid.ready();
  assert.equal(invalid.root.dataset.theme, "dark");
});

test("loading the functional controller later does not register duplicate theme handlers", () => {
  const ui = browser();
  ui.ready(); ui.run();
  assert.equal(ui.listeners.click.length, 1);
  ui.click(false);
  assert.equal(ui.root.dataset.theme, "light");
  ui.click();
  assert.equal(ui.root.dataset.theme, "dark");
});
