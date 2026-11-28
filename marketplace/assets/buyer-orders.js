"use strict";

const deliveryToken = document.querySelector('meta[name="csrf-token"]').content;

for (const button of document.querySelectorAll("[data-delivery-url]")) {
  const order = button.closest("article");
  const orderStatus = order.querySelector("[data-order-status]");
  const feedback = order.querySelector("[data-delivery-status]");

  button.addEventListener("click", async () => {
    if (button.disabled) return;
    button.disabled = true;
    feedback.textContent = "Confirming delivery…";
    try {
      const response = await fetch(button.dataset.deliveryUrl, {
        method: "POST",
        headers: { "X-CSRFToken": deliveryToken },
        credentials: "same-origin",
        redirect: "error",
      });
      if (response.ok && (await response.json()).order?.status === "Delivered") {
        orderStatus.textContent = "Delivered";
        orderStatus.dataset.status = "Delivered";
        feedback.textContent = "Delivery confirmed.";
        button.hidden = true;
        return;
      }
    } catch {
      // A refresh lets the buyer check the saved state after an interrupted response.
    }
    feedback.textContent = "Delivery could not be confirmed. Refresh your orders and try again.";
    button.disabled = false;
  });

  button.hidden = false;
}
