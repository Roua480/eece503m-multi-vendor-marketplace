"use strict";
(() => {
  const result = document.getElementById("result");
  async function api(path, method, payload) {
    const tokenResponse = await fetch("/api/auth/csrf", {credentials: "same-origin"});
    const token = await tokenResponse.json();
    if (!tokenResponse.ok) throw new Error("Unable to refresh the session. Sign in again.");
    const response = await fetch(path, {
      method, credentials: "same-origin",
      headers: {"Content-Type": "application/json", "X-CSRFToken": token.csrf_token},
      body: JSON.stringify(payload),
    });
    const data = response.status === 204 ? {} : await response.json();
    if (!response.ok) {
      const message = response.status === 501 ? "This service is currently unavailable. Please try again later." : data.error?.message;
      const error = new Error(message || "Request failed. Please try again.");
      error.status = response.status;
      error.checkoutRetired = [403, 409, 422].includes(response.status)
        && (data.error?.details?.checkout_retired === true
          || (response.status === 409 && data.error?.code === "checkout_retired"));
      throw error;
    }
    return data;
  }
  function attach(id, path, method, success) {
    const form = document.getElementById(id);
    if (!form) return;
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        await api(path, method, Object.fromEntries(new FormData(form)));
        form.reset();
        result.textContent = success;
      } catch (error) { result.textContent = error.message; }
      finally { button.disabled = false; }
    });
  }
  attach("phone-start", "/api/auth/phone/verification", "POST", "Code sent. Enter the six-digit code within 10 minutes.");
  attach("phone-check", "/api/auth/phone/verification/check", "POST", "Phone verified. Coupon eligibility will be checked again at checkout.");
  const registration = document.getElementById("registration");
  if (registration?.hasAttribute("data-verify-email")) {
    const email = registration.elements.email;
    const code = registration.elements.code;
    const fields = document.getElementById("signup-code-fields");
    const resend = document.getElementById("signup-resend");
    const submit = registration.querySelector('button[type="submit"]');
    let sentTo = "";
    let busy = false;

    async function run(action) {
      if (busy) return;
      busy = submit.disabled = resend.disabled = email.readOnly = true;
      try { await action(); }
      catch (error) { result.textContent = error.message; }
      finally { busy = submit.disabled = resend.disabled = email.readOnly = false; }
    }

    async function sendCode() {
      const address = email.value.trim();
      await api("/api/auth/register/code", "POST", {email: address});
      sentTo = address;
      fields.hidden = false;
      code.disabled = false;
      code.required = true;
      code.value = "";
      code.focus();
      submit.textContent = "Verify and sign in";
      result.textContent = "Check your inbox for a code from login@souq.business. If you don’t see it, check Spam or Junk Email.";
    }

    registration.addEventListener("submit", event => {
      event.preventDefault();
      return run(async () => {
        if (!sentTo || email.value.trim() !== sentTo) {
          await sendCode();
          return;
        }
        await api("/api/auth/register", "POST", Object.fromEntries(new FormData(registration)));
        location.assign("/");
      });
    });
    email.addEventListener("input", () => {
      if (!sentTo || email.value.trim() === sentTo) return;
      sentTo = "";
      fields.hidden = code.disabled = true;
      code.required = false;
      submit.textContent = "Send verification code";
    });
    resend.addEventListener("click", () => run(sendCode));
  } else {
    attach("registration", "/api/auth/register", "POST", "Account created. You can now sign in.");
  }
  attach("password-change", "/api/auth/password", "PATCH", "Password updated. Other sessions have been signed out.");
  attach("seller-application", "/api/seller/application", "POST", "Application received. Your store must be verified before you can publish products.");
  document.getElementById("logout")?.addEventListener("click", async () => {
    try { await api("/api/auth/logout", "POST", {}); location.assign("/"); }
    catch (error) { result.textContent = error.message; }
  });
  const checkout = document.getElementById("checkout");
  if (!checkout) return;
  const storageKey = "checkout-attempt-" + checkout.dataset.buyer;
  let attempt = null;
  let busy = false;
  let storageBlocked = false;
  let quoteRevision = 0;
  const retryButton = document.getElementById("retry-payment");
  const newOrderButton = document.getElementById("new-order");
  const changeButton = document.getElementById("change-checkout");
  function saveAttempt(next) {
    try {
      if (next) sessionStorage.setItem(storageKey, JSON.stringify(next));
      else sessionStorage.removeItem(storageKey);
    } catch {
      throw new Error("Unable to save payment recovery information. No new payment can be started. Check My orders before retrying.");
    }
    attempt = next;
  }
  function syncControls() {
    document.getElementById("pay").disabled = busy || storageBlocked;
    retryButton.hidden = !attempt;
    retryButton.disabled = busy || storageBlocked;
    changeButton.hidden = !attempt || Boolean(attempt.order);
    changeButton.disabled = busy || storageBlocked;
    newOrderButton.hidden = !attempt?.order;
    newOrderButton.disabled = busy || storageBlocked;
    document.getElementById("payment-recovery").hidden = !attempt || Boolean(attempt.order);
  }
  const money = cents => "$" + Math.floor(cents / 100) + "." + String(cents % 100).padStart(2, "0");
  function validOrder(order) {
    return order !== null && typeof order === "object" && !Array.isArray(order)
      && typeof order.id === "string"
      && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(order.id)
      && ["Paid", "Failed", "Shipped", "Delivered"].includes(order.status)
      && Number.isSafeInteger(order.total_cents)
      && order.total_cents >= 0 && order.total_cents <= 9000000000000;
  }
  function showOrder(order, replayed) {
    result.textContent = `Order ${order.id}: ${order.status}. Total ${money(order.total_cents)} USD${replayed ? " (existing order)" : ""}.`;
  }
  try {
    const saved = sessionStorage.getItem(storageKey);
    if (saved != null) {
      attempt = JSON.parse(saved);
      if (!attempt || typeof attempt !== "object" || Array.isArray(attempt)
        || typeof attempt.key !== "string" || !/^[A-Za-z0-9_-]{16,128}$/.test(attempt.key)
        || typeof attempt.fingerprint !== "string" || !/^[a-f0-9]{64}$/.test(attempt.fingerprint)) {
        throw new Error("Invalid saved attempt");
      }
    }
    if (attempt && Object.hasOwn(attempt, "order")) {
      if (!validOrder(attempt.order)) throw new Error("Invalid saved order");
      showOrder(attempt.order, true);
    }
  } catch {
    storageBlocked = true;
    result.textContent = "Payment recovery information is unavailable. Check My orders before starting another payment.";
  }
  syncControls();
  document.getElementById("new-order").addEventListener("click", () => {
    if (busy || storageBlocked || !attempt?.order) return;
    try { saveAttempt(null); location.reload(); }
    catch (error) { result.textContent = error.message; }
  });
  changeButton.addEventListener("click", async () => {
    if (busy || storageBlocked || !attempt || attempt.order) return;
    busy = true;
    syncControls();
    try {
      const data = await api("/api/checkout/retire", "POST", {idempotency_key: attempt.key});
      if (data.checkout_retired !== true) throw new Error("Unable to confirm that checkout can be changed. Keep the original payment for recovery.");
      saveAttempt(null);
      result.textContent = "This checkout was closed without payment. Correct your selection or coupon, then pay again.";
    } catch (error) { result.textContent = error.message; }
    finally { busy = false; syncControls(); }
  });
  function items() {
    const selected = [...checkout.querySelectorAll("[data-product]")].filter(input => Number(input.value) !== 0);
    if (!selected.length) throw new Error("Select at least one product.");
    if (new Set(selected.map(input => input.dataset.seller)).size !== 1) throw new Error("Choose products from one seller per order.");
    return selected.map(input => {
      const quantity = Number(input.value);
      if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > Number(input.max)) throw new Error("Check the selected quantities.");
      return {product_id: input.dataset.product, quantity};
    });
  }
  function invalidateQuote() {
    quoteRevision += 1;
    document.getElementById("quote").textContent = "";
  }
  checkout.addEventListener("input", invalidateQuote);
  checkout.addEventListener("change", invalidateQuote);
  document.getElementById("preview").addEventListener("click", async () => {
    if (busy) return;
    invalidateQuote();
    const revision = quoteRevision;
    try {
      const code = checkout.elements.coupon_code.value.trim();
      if (!code) throw new Error("Enter a coupon code to preview.");
      const quote = await api("/api/coupons/preview", "POST", {items: items(), coupon_code: code});
      if (revision !== quoteRevision) return;
      document.getElementById("quote").textContent = `Subtotal ${money(quote.subtotal_cents)}; discount ${money(quote.discount_cents)}; total ${money(quote.total_cents)} USD. Final total is checked at payment.`;
    } catch (error) { if (revision === quoteRevision) result.textContent = error.message; }
  });
  async function pay(recoverPrevious) {
    if (busy || storageBlocked) return;
    busy = true;
    invalidateQuote();
    syncControls();
    try {
      let payload;
      const address = checkout.elements.shipping_address.value.trim();
      if (!address || address.length > 1000 || /[\x00-\x09\x0b-\x1f\x7f]/.test(address)) throw new Error("Enter a valid shipping address, using the original address when retrying.");
      if (recoverPrevious) {
        if (!attempt?.request) throw new Error("Re-enter the original cart and shipping address, then use Pay to recover this older checkout.");
        // Retry the saved request even if the current catalog no longer lists an item.
        // The server alone checks authorization, stock and any existing order.
        payload = {...attempt.request, shipping_address: address};
      } else {
        payload = {items: items(), test_card_label: checkout.elements.test_card_label.value, shipping_address: address};
        const coupon = checkout.elements.coupon_code.value.trim();
        if (coupon && !/^[A-Z0-9_-]{1,40}$/.test(coupon.toUpperCase())) throw new Error("Use letters, numbers, underscores or hyphens for the coupon code (up to 40 characters).");
        if (coupon) payload.coupon_code = coupon;
      }
      // Fixed field order also preserves fingerprints from the earlier controller.
      payload = {items: payload.items, shipping_address: payload.shipping_address, test_card_label: payload.test_card_label, ...(payload.coupon_code ? {coupon_code: payload.coupon_code} : {})};
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(payload)));
      const fingerprint = [...new Uint8Array(digest)].map(byte => byte.toString(16).padStart(2, "0")).join("");
      if (attempt && attempt.fingerprint !== fingerprint) throw new Error("The previous payment attempt must be resolved before changing this checkout. Retry the original selection or check My orders.");
      const recoverableRequest = {items: payload.items, test_card_label: payload.test_card_label, ...(payload.coupon_code ? {coupon_code: payload.coupon_code} : {})};
      saveAttempt({...attempt, fingerprint, key: attempt?.key || crypto.randomUUID(), request: recoverableRequest});
      result.textContent = "Processing payment…";
      const data = await api("/api/checkout", "POST", {...payload, idempotency_key: attempt.key});
      if (!validOrder(data?.order)) throw new Error("Unable to confirm the order response. Retry the original payment or check My orders before starting another payment.");
      const order = {id: data.order.id, status: data.order.status, total_cents: data.order.total_cents};
      saveAttempt({...attempt, order});
      showOrder(order, data.replayed);
    } catch (error) {
      result.textContent = error.message;
      // A request-local payment_attempted=false cannot release a key. Only the
      // server's committed retirement tombstone guarantees no peer can charge it.
      if (error.checkoutRetired) {
        try {
          saveAttempt(null);
          result.textContent = error.message + " No payment was made for this checkout. Correct your selection or coupon and pay again.";
        } catch (storageError) { result.textContent = storageError.message; }
      }
    }
    finally { busy = false; syncControls(); }
  }
  checkout.addEventListener("submit", event => {
    event.preventDefault();
    return pay(false);
  });
  retryButton.addEventListener("click", () => pay(true));
})();

// Souq presentation-only theme. No auth, payment, API, cookie or form changes.
(() => {
  const root = document.documentElement;
  if (!root || root.dataset.souqThemeReady) return;
  root.dataset.souqThemeReady = "true";
  const preferenceKey = "souq-theme";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  let preference = null;
  try {
    const saved = localStorage.getItem(preferenceKey);
    if (saved === "light" || saved === "dark") preference = saved;
  } catch { /* Visual preferences may be unavailable without affecting the app. */ }
  function apply(theme) {
    root.dataset.theme = theme;
    for (const button of document.querySelectorAll("[data-theme-toggle]")) {
      button.hidden = false;
      button.setAttribute("aria-label", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
      button.setAttribute("aria-pressed", String(theme === "dark"));
    }
  }
  apply(preference || (system.matches ? "dark" : "light"));
  document.addEventListener("DOMContentLoaded", () => apply(root.dataset.theme), { once: true });
  document.addEventListener("click", (event) => {
    if (!event.target.closest("[data-theme-toggle]")) return;
    preference = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem(preferenceKey, preference); } catch { /* Keep this page usable. */ }
    apply(preference);
  });
  system.addEventListener?.("change", () => {
    if (!preference) apply(system.matches ? "dark" : "light");
  });
})();
