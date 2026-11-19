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
      const message = response.status === 501 ? "This feature is awaiting service integration. Please try again later." : data.error?.message;
      const error = new Error(message || "Request failed. Please try again.");
      error.status = response.status;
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
  attach("registration", "/api/auth/register", "POST", "Account created. You can now sign in.");
  attach("password-change", "/api/auth/password", "PATCH", "Password updated. Other sessions have been signed out.");
  attach("seller-application", "/api/seller/application", "POST", "Application received. An Admin must verify your store before you publish.");
  document.getElementById("logout")?.addEventListener("click", async () => {
    try { await api("/api/auth/logout", "POST", {}); location.assign("/"); }
    catch (error) { result.textContent = error.message; }
  });
  const checkout = document.getElementById("checkout");
  if (!checkout) return;
  const storageKey = "checkout-attempt-" + checkout.dataset.buyer;
  let attempt = JSON.parse(sessionStorage.getItem(storageKey) || "null");
  let busy = false;
  document.getElementById("new-order").addEventListener("click", () => {
    sessionStorage.removeItem(storageKey);
    location.reload();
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
  const money = cents => "$" + Math.floor(cents / 100) + "." + String(cents % 100).padStart(2, "0");
  checkout.addEventListener("input", () => { document.getElementById("quote").textContent = ""; });
  document.getElementById("preview").addEventListener("click", async () => {
    if (busy) return;
    try {
      const code = checkout.elements.coupon_code.value.trim();
      if (!code) throw new Error("Enter a coupon code to preview.");
      const quote = await api("/api/coupons/preview", "POST", {items: items(), coupon_code: code});
      document.getElementById("quote").textContent = `Subtotal ${money(quote.subtotal_cents)}; discount ${money(quote.discount_cents)}; total ${money(quote.total_cents)} USD. Final total is checked at payment.`;
    } catch (error) { result.textContent = error.message; }
  });
  checkout.addEventListener("submit", async event => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    document.getElementById("pay").disabled = true;
    try {
      const payload = {items: items(), shipping_address: checkout.elements.shipping_address.value.trim(), test_card_label: checkout.elements.test_card_label.value};
      const coupon = checkout.elements.coupon_code.value.trim();
      if (coupon) payload.coupon_code = coupon;
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(payload)));
      const fingerprint = [...new Uint8Array(digest)].map(byte => byte.toString(16).padStart(2, "0")).join("");
      if (attempt && attempt.fingerprint !== fingerprint) throw new Error("The previous payment attempt must be resolved before changing this checkout. Retry the original selection or check My orders.");
      if (!attempt) attempt = {fingerprint, key: crypto.randomUUID()};
      sessionStorage.setItem(storageKey, JSON.stringify(attempt));
      result.textContent = "Processing payment…";
      const data = await api("/api/checkout", "POST", {...payload, idempotency_key: attempt.key});
      result.textContent = `Order ${data.order.id}: ${data.order.status}. Total ${money(data.order.total_cents)} USD${data.replayed ? " (existing order)" : ""}.`;
      document.getElementById("new-order").hidden = false;
    } catch (error) {
      result.textContent = error.message;
      if ([400, 401, 403, 422, 429, 501].includes(error.status)) {
        attempt = null;
        sessionStorage.removeItem(storageKey);
      }
    }
    finally { busy = false; document.getElementById("pay").disabled = false; }
  });
})();
