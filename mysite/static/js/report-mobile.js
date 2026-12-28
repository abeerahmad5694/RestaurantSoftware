// static/js/report-mobile.js
// Phone / tablet help for the report pages (comprehensive sale, receivables,
// payables …). Any element marked with
//
//     data-rm-collapse="Filters"
//
// folds behind a single "Filters" bar on screens up to 1024px, so the records
// are on screen straight away instead of half a page of inputs. The bar shows
// the dates currently in use, the choice is remembered per page for the
// session, and above 1024px nothing is hidden at all.
//
// Progressive enhancement: without JS (or if anything throws) every filter
// stays visible — no form is ever disabled or moved, the element is only
// hidden with CSS while the bar says it is closed.
(function () {
  "use strict";

  var NARROW = "(max-width: 1024px)";
  var PHONE = "(max-width: 768px)";
  var KEY = "rm-filters:";

  function isNarrow() {
    return window.matchMedia(NARROW).matches;
  }

  function readStore() {
    try {
      return sessionStorage.getItem(KEY + location.pathname);
    } catch (err) {
      return null;
    }
  }

  function writeStore(value) {
    try {
      sessionStorage.setItem(KEY + location.pathname, value ? "1" : "0");
    } catch (err) {
      /* private mode – just do not remember */
    }
  }

  function pretty(value) {
    var parts = String(value || "").split("-");
    return parts.length === 3 ? parts[2] + "/" + parts[1] + "/" + parts[0] : String(value || "");
  }

  function dateSummary(box) {
    var from = box.querySelector('input[name="date_from"], #date_from, input[name="till_date"]');
    var to = box.querySelector('input[name="date_to"], #date_to');
    var a = from && from.value ? pretty(from.value) : "";
    var b = to && to.value ? pretty(to.value) : "";
    if (a && b) return a + " → " + b;
    return a || b || "";
  }

  function build(section) {
    if (!section || section.dataset.rmReady === "1") return;
    section.dataset.rmReady = "1";

    var label = section.getAttribute("data-rm-collapse") || "Filters";

    var bar = document.createElement("button");
    bar.type = "button";
    bar.className = "rm-bar";
    bar.setAttribute("aria-expanded", "true");
    bar.innerHTML =
      '<i class="fas fa-filter"></i>' +
      '<span class="rm-label"></span>' +
      '<span class="rm-sub"></span>' +
      '<i class="fas fa-chevron-down rm-chev"></i>';
    bar.querySelector(".rm-label").textContent = label;

    var stored = readStore();
    var open = stored === "1" ? true : stored === "0" ? false : !window.matchMedia(PHONE).matches;
    var sub = bar.querySelector(".rm-sub");

    function render() {
      var narrow = isNarrow();
      section.classList.toggle("rm-closed", narrow && !open);
      bar.classList.toggle("is-open", open);
      bar.setAttribute("aria-expanded", open ? "true" : "false");
      // while folded, the bar carries the period the report was generated for
      sub.textContent = narrow && !open ? dateSummary(section) : "";
    }

    bar.addEventListener("click", function () {
      open = !open;
      writeStore(open);
      render();
    });

    // keep the folded bar's date hint in step with the inputs
    section.addEventListener("change", render);
    section.addEventListener("input", render);

    if (section.parentNode) {
      section.parentNode.insertBefore(bar, section);
    } else {
      return;
    }

    render();

    window.addEventListener("resize", render);
    window.addEventListener("orientationchange", function () {
      setTimeout(render, 250);
    });
  }

  function start() {
    var nodes = document.querySelectorAll("[data-rm-collapse]");
    for (var i = 0; i < nodes.length; i++) {
      try {
        build(nodes[i]);
      } catch (err) {
        // a broken report must still work: leave the filters open
        if (window.console) console.warn("[report-mobile]", err);
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
