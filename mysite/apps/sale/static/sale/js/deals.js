// sale/static/sale/js/deals.js
// Deals list screen: search, activate/deactivate, remove.
// Plain JS module, no libraries.

const URLS = window.DEALS_URLS || {};

function getCookie(name) {
  const hit = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(name + "="));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : "";
}

let toastEl = null;
function toast(message, isError = false) {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.className = "deal-toast";
    document.body.appendChild(toastEl);
  }
  toastEl.textContent = message;
  toastEl.classList.toggle("is-error", !!isError);
  toastEl.classList.add("is-on");
  clearTimeout(toastEl._timer);
  toastEl._timer = setTimeout(() => toastEl.classList.remove("is-on"), 2200);
}

async function postJSON(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken"),
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify(payload),
  });
  let data = {};
  try {
    data = await res.json();
  } catch (err) {
    data = { success: false, message: "Server error" };
  }
  if (!res.ok && data.success !== true) data.success = false;
  return data;
}

/* ── search (client side, list is small) ─────────────────────────────────── */
const searchInput = document.getElementById("dealSearch");
if (searchInput) {
  searchInput.addEventListener("input", () => {
    const term = searchInput.value.trim().toLowerCase();
    document.querySelectorAll("[data-deal-row]").forEach((row) => {
      const name = row.dataset.name || "";
      row.style.display = !term || name.includes(term) ? "" : "none";
    });
  });
}

/* ── toggle active / inactive ────────────────────────────────────────────── */
document.addEventListener("click", async (event) => {
  const toggleBtn = event.target.closest("[data-deal-toggle]");
  if (toggleBtn) {
    const invId = toggleBtn.dataset.dealToggle;
    toggleBtn.disabled = true;
    const data = await postJSON(URLS.toggle, { inv_id: invId });
    toggleBtn.disabled = false;
    if (!data.success) {
      toast(data.message || "Could not update the deal", true);
      return;
    }
    toggleBtn.textContent = data.active ? "Active" : "Inactive";
    toggleBtn.classList.toggle("pill-on", !!data.active);
    toggleBtn.classList.toggle("pill-off", !data.active);
    toast(data.active ? "Deal is now active" : "Deal is now inactive");
    return;
  }

  const delBtn = event.target.closest("[data-deal-delete]");
  if (delBtn) {
    if (!confirm("Remove this deal? Old bills keep their own saved copy.")) return;
    const invId = delBtn.dataset.dealDelete;
    delBtn.disabled = true;
    const data = await postJSON(URLS.remove, { inv_id: invId });
    delBtn.disabled = false;
    if (!data.success) {
      toast(data.message || "Could not remove the deal", true);
      return;
    }
    const row = delBtn.closest("[data-deal-row]");
    if (row) row.remove();
    toast("Deal removed");
  }
});
