
/**
 * Receipt preview + printing — browser only.
 *
 * There is NO QZ-Tray here on purpose: printing goes through the normal browser
 * print dialog (window.print inside a hidden iframe that holds only the
 * receipt), which works on every till without installing anything.
 */
const ReceiptModal = (function () {
  let _receiptData = null;

  // --- Helper Functions ---

  const _findStylesheet = () => {
    const link = Array.from(document.querySelectorAll('link[rel="stylesheet"]')).find((el) =>
      /receipt_modal\.css/i.test(el.getAttribute?.("href") || el.href || "")
    );
    // Absolute URL when the browser gives us one (it resolves the same from
    // inside the print iframe); the raw attribute is a fine fallback.
    return link ? link.href || link.getAttribute("href") || "" : "";
  };

  const _escape = (value) =>
    String(value ?? "").replace(
      /[&<>"']/g,
      (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])
    );

  const _generateReceiptHTML = (data) => {
      const itemsList = data.items
        .map(
          (item) => `
              <tr class="item-row">
                  
                  <td>${item.description}</td>
                  <td>${item.qty} </td>
                  <td class="text-right">${item.price.toFixed(2)}</td>
                  <td class="text-right">${item.amount.toFixed(2)}</td>
              </tr>
          `
        )
        .join("");

      const subtotal = data.total ;
      const change = data.received_amount - (data.net_total || data.total)
      return `
              <div class="receipt-header">
                  <div class="logo">
                      ${
                        data.logo
                          ? `<img src="${data.logo?data.logo:''}" alt="Logo" style="max-width:80px; max-height:80px;"  />`
                          : ''
                      }
                  </div>
                  <h2>${data.shop?data.shop:''}</h2>
                  <h3>${data.header_text?data.header_text:''}</h3>
                  <p>Date: ${data.date}</p>
                  <p>Bill No: <strong>${data.voucher_no}</strong></p>
                  <hr>
              </div>
              
              <div class="receipt-body">
                  <table class="items-table">
                      <thead>
                          <tr class="item-header">
                              <th>Item</th>
                              <th>Qty</th>
                              <th class="text-right">Rate</th>
                              <th class="text-right">Amount</th>
                          </tr>
                      </thead>
                      <tbody>
                          ${itemsList}
                      </tbody>
                  </table>
              </div>

              <div class="receipt-summary">
                  <hr>
                  <div class="summary-line">
                      <span>Subtotal:</span>
                      <span class="text-right">${subtotal.toFixed(2)}</span>
                  </div>
                  ${
                    data.discount
                      ? `
                      <div class="summary-line discount">
                          <span>Discount (${data.discountPercent}%):</span>
                          <span class="text-right">-${data.discount.toFixed(
                            2
                          )}</span>
                      </div>
                  `
                      : ""
                  }
                  ${
                    data.delivery_charges > 0
                      ? `
                      <div class="summary-line delivery">
                          <span>Delivery Charges:</span>
                          <span class="text-right">${data.delivery_charges.toFixed(
                            2
                          )}</span>
                      </div>
                  `
                      : ""
                  }
                  <hr>
                  <div class="summary-line total">
                      <strong>Net Total:</strong>
                      <strong class="text-right">${
                        data.net_total
                          ? data.net_total.toFixed(2)
                          : data.total.toFixed(2)
                      }</strong>
                  </div>
                  <div class="summary-line received">
                      <span>Received Amount:</span>
                      <span class="text-right">${data.received_amount.toFixed(
                        2
                      )}</span>
                  </div>
                  ${
                    change >= 1
                      ? `
                          <div class="summary-line change">
                            <strong>Change/Balance:</strong>
                            <strong class="text-right">${change.toFixed(
                              2
                            )}</strong>
                          </div>`
                      : ""
                  }
                  <hr>
                  <p> <strong>${
                    data.payment_mode == "card" ? "Payment: Card" : ""
                  }</strong></p>
                  ${
                    data.remarks
                      ? `<p class="remarks">Remarks: ${data.remarks}</p>`
                      : ""
                  }
              </div>

              <div class="receipt-footer">
                  <p>${data.footer_text?data.footer_text:''}</p>
              </div>
          `;
    };

  /**
   * Prints the receipt with the browser's own print dialog.
   *
   * A hidden iframe holds ONLY the receipt, so whatever is open on the till
   * (cart, modal, sidebar) can never end up on the paper.
   */
  const _printWithBrowser = (data) => {
    const html = _generateReceiptHTML(data);
    const cssHref = _findStylesheet();

    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.setAttribute("title", "Receipt print");
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;";
    document.body.appendChild(frame);

    const doc = frame.contentWindow.document;
    doc.open();
    doc.write(
      `<!doctype html><html><head><meta charset="utf-8" />` +
        `<title>Receipt ${_escape(data.voucher_no || "")}</title>` +
        (cssHref ? `<link rel="stylesheet" href="${cssHref}" />` : "") +
        `<style>
           @page { size: 80mm auto; margin: 3mm; }
           html, body { margin: 0; padding: 0; background: #fff; color: #000; }
           #receipt-modal, .close, .modal-actions { display: none !important; }
           .print-sheet { width: 74mm; margin: 0 auto; font-family: ui-monospace, "Courier New", monospace; font-size: 11px; }
           .receipt-container { padding: 0 !important; }
           .receipt-header h2 { font-size: 14px; margin: 2px 0; }
           .receipt-header h3, .receipt-header p { font-size: 10.5px; margin: 1px 0; }
           .items-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
           .items-table th, .items-table td { font-size: 10.5px; padding: 1px 2px; text-align: left; }
           .items-table .text-right { text-align: right; }
           .items-table th:nth-child(1), .items-table td:nth-child(1) { width: 46%; }
           .summary-line { display: flex; justify-content: space-between; gap: 6px; font-size: 11px; }
           .summary-line .text-right { text-align: right; }
           .summary-line.total { font-size: 12.5px; }
           .receipt-footer { text-align: center; font-size: 10px; margin-top: 6px; }
           hr { border: 0; border-top: 1px dashed #000; margin: 4px 0; }
         </style></head>` +
        `<body><div class="print-sheet"><div class="receipt-container">${html}</div></div></body></html>`
    );
    doc.close();

    // Give the browser a moment to lay out the iframe, then print.
    setTimeout(() => {
      try {
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (err) {
        console.error("Receipt print failed, falling back to page print:", err);
        window.print();
      }
      setTimeout(() => frame.remove(), 2000);
    }, 260);
  };

  // --- Public Interface ---

  return {
    /**
     * Shows the on-screen receipt preview.
     */
    open: function (data) {
      _receiptData = data;
      const modal = document.getElementById("receipt-modal");
      const content = document.getElementById("receipt-modal-content");

      if (!modal || !content) {
        console.error("Receipt modal DOM elements not found.");
        return;
      }

      content.innerHTML = _generateReceiptHTML(data);
      modal.style.display = "flex";
    },

    /**
     * Hides the preview.
     */
    close: function () {
      const modal = document.getElementById("receipt-modal");
      if (modal) {
        modal.style.display = "none";
      }
    },

    /**
     * Prints the receipt through the browser (no QZ-Tray, no plugins).
     * Kept async so existing `await ReceiptModal.print(...)` callers still work.
     */
    print: async function (data) {
      _receiptData = data || _receiptData;
      if (!_receiptData) {
        console.error("ReceiptModal.print called without receipt data.");
        return;
      }
      _printWithBrowser(_receiptData);
    },
  };
})();

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" || e.key === "Enter") {
    const modal = document.getElementById("receipt-modal");
    if (!modal || modal.style.display !== "flex") return;
    e.preventDefault();
    ReceiptModal.close();
  }
});

document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("receipt-modal");
  const closeBtn = document.getElementById("receipt-close-btn");

  if (closeBtn) {
    closeBtn.onclick = ReceiptModal.close;
  }

  // Close modal if the user clicks outside the receipt
  if (modal) {
    modal.onclick = (event) => {
      if (event.target === modal) {
        ReceiptModal.close();
      }
    };
  }
});

export { ReceiptModal };
