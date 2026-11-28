"use strict";

(() => {
  const token = document.querySelector('meta[name="csrf-token"]').content;
  let busy = false;
  const forms = Array.from(document.querySelectorAll("[data-seller-form]"));
  const fields = { name: "name", description: "description", price_cents: "price_usd", stock: "stock" };
  const initial = new Map(forms.filter((form) => form.dataset.sellerForm === "edit")
    .map((form) => [form, Object.fromEntries(Object.entries(fields)
      .map(([key, input]) => [key, form.elements[input].value]))]));
  const enable = (enabled) => {
    for (const form of forms) form.querySelector("fieldset").disabled = !enabled;
  };

  function payload(form) {
    const kind = form.dataset.sellerForm;
    if (kind === "publish") return undefined;
    if (kind === "ship") {
      const tracking = form.elements.tracking_number.value.trim();
      if (!tracking || tracking.length > 120) throw new Error("Enter a tracking number of 1 to 120 characters.");
      return { tracking_number: tracking };
    }
    const price = form.elements.price_usd.value;
    const stock = form.elements.stock.value;
    if (!/^[0-9]+(?:\.[0-9]{1,2})?$/.test(price)) throw new Error("Enter a USD price with at most two decimal places.");
    const [dollars, fraction = ""] = price.split(".");
    const cents = Number(dollars + fraction.padEnd(2, "0"));
    if (!Number.isSafeInteger(cents) || cents > 9000000000000) throw new Error("Price exceeds the allowed limit.");
    if (!/^[0-9]+$/.test(stock) || Number(stock) > 1000000) throw new Error("Stock must be a whole number from 0 to 1000000.");
    const name = form.elements.name.value.trim();
    const description = form.elements.description.value;
    if (!name || name.length > 160 || description.length > 5000) throw new Error("Check the product name and description lengths.");
    return { name, description, price_cents: cents, stock: Number(stock) };
  }

  for (const form of forms) {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy) return;
      const feedback = form.querySelector("[data-feedback]");
      let data;
      try {
        data = payload(form);
        if (initial.has(form)) {
          // PATCH only deliberate edits; an unrelated edit must not restore stale stock.
          data = Object.fromEntries(Object.entries(data).filter(([key]) =>
            form.elements[fields[key]].value !== initial.get(form)[key]));
          if (!Object.keys(data).length) {
            feedback.textContent = "No changes to save.";
            return;
          }
        }
      }
      catch (error) { feedback.textContent = error.message; return; }
      busy = true;
      enable(false);
      feedback.textContent = "Saving...";
      try {
        const headers = { "X-CSRFToken": token };
        if (data !== undefined) headers["Content-Type"] = "application/json";
        const response = await fetch(form.action, {
          method: form.dataset.method || "POST",
          credentials: "same-origin",
          redirect: "error",
          headers,
          body: data === undefined ? undefined : JSON.stringify(data),
        });
        if (response.ok) {
          const result = await response.json();
          const kind = form.dataset.sellerForm;
          const saved = kind === "ship" ? result.order?.status === "Shipped" :
            typeof result.product?.id === "string" && (kind !== "publish" || result.product.status === "Published");
          if (!saved) throw new Error("Unexpected response");
          feedback.textContent = "Saved. Reloading...";
          window.location.reload();
          return;
        }
        // Use fixed text, never render a server error as HTML or expose raw details.
        const messages = {
          400: "Your security token may have expired. Reload this page before trying again.",
          401: "Your session has expired. Sign in again and reload this page.",
          403: "This action is no longer permitted. Reload to check verification, permissions and order state.",
          404: "This product or order is unavailable. Reload this page.",
          409: "The saved state changed. Reload this page before trying again.",
          422: "Check the fields and their limits before trying again.",
          429: "Too many requests. Wait before trying again.",
        };
        if (!messages[response.status]) throw new Error("Uncertain result");
        feedback.textContent = messages[response.status];
        // Only validation/rate-limit failures can be corrected without a fresh page.
        if (response.status === 422 || response.status === 429) {
          busy = false;
          enable(true);
        }
      } catch {
        feedback.textContent = "The result could not be confirmed. Reload and check your saved products or orders before submitting again.";
        // In particular, never automatically repeat a product creation after a lost response.
      }
    });
  }
  enable(true);
})();
