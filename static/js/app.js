// Small progressive enhancements. The site works fully without JavaScript.
(function () {
  "use strict";

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Stagger entrance animations in document order.
  document.querySelectorAll(".reveal").forEach(function (el, i) {
    el.style.setProperty("--i", Math.min(i, 14));
  });

  // Split headlines marked .word-reveal into words that rise one after another.
  document.querySelectorAll(".word-reveal").forEach(function (el) {
    var html = el.innerHTML.split(/(<br\s*\/?>)/i);
    var w = 0;
    el.innerHTML = html
      .map(function (part) {
        if (/^<br/i.test(part)) return " " + part; // keep a space so screen readers don't join the words
        return part
          .split(/(\s+|<[^>]+>[^<]*<\/[^>]+>)/)
          .filter(function (t) { return t.trim() !== ""; })
          .map(function (t) { return '<span style="--w:' + w++ + '">' + t + "</span>"; })
          .join(" ");
      })
      .join("");
  });

  // Cursor-following light on .spotlight surfaces.
  if (!reduceMotion) {
    document.addEventListener("pointermove", function (e) {
      var el = e.target.closest && e.target.closest(".spotlight");
      if (!el) return;
      var r = el.getBoundingClientRect();
      el.style.setProperty("--mx", e.clientX - r.left + "px");
      el.style.setProperty("--my", e.clientY - r.top + "px");
    });
  }

  // Count numbers up from zero: <span data-count="1234.5" data-decimals="2">.
  var counters = document.querySelectorAll("[data-count]");
  if (counters.length && !reduceMotion && "IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        io.unobserve(entry.target);
        var el = entry.target;
        var target = parseFloat(el.getAttribute("data-count")) || 0;
        var decimals = parseInt(el.getAttribute("data-decimals") || "0", 10);
        var start = null;
        var duration = 1100;
        function step(ts) {
          if (start === null) start = ts;
          var p = Math.min((ts - start) / duration, 1);
          var eased = 1 - Math.pow(1 - p, 4);
          el.textContent = (target * eased).toLocaleString("en-IN", {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
          });
          if (p < 1) requestAnimationFrame(step);
        }
        requestAnimationFrame(step);
      });
    }, { threshold: 0.4 });
    counters.forEach(function (el) { io.observe(el); });
  }

  // Toasts: close button and auto-dismiss.
  function dismiss(toast) {
    if (!toast || toast.classList.contains("leaving")) return;
    toast.classList.add("leaving");
    setTimeout(function () { toast.remove(); }, 420);
  }
  document.querySelectorAll(".toast-glass").forEach(function (toast, i) {
    var btn = toast.querySelector(".toast-close");
    if (btn) btn.addEventListener("click", function () { dismiss(toast); });
    if (!toast.classList.contains("error")) {
      setTimeout(function () { dismiss(toast); }, 5000 + i * 600);
    }
  });

  // Tighter, darker top bar once the page scrolls.
  var topbar = document.querySelector(".topbar");
  if (topbar) {
    var onScroll = function () { topbar.classList.toggle("scrolled", window.scrollY > 12); };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  // Live clock on the attendance card.
  var clock = document.querySelector("[data-clock]");
  if (clock) {
    var tick = function () {
      clock.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
    };
    tick();
    setInterval(tick, 15000);
  }
})();
