// DraftByte showcase — progressive enhancement only.
// (1) Category filter on the home grid. (2) Copy-to-clipboard on install commands.
// (3) Mobile nav toggle (nav is fully usable without JS via CSS fallback? No:
//     without JS the nav stays visible at all widths — the toggle only *adds*
//     collapse behavior on small screens).
// (4) Scroll reveal via IntersectionObserver; disabled under prefers-reduced-motion.
// (5) Live command-center widget: fetches state.json, upgrades the static
//     build-time fallback values; on any failure the static values remain.
(function () {
  "use strict";

  var reduceMotion = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- (1) category filter -------------------------------------------------
  var btns = document.querySelectorAll(".filter-btn");
  var cards = document.querySelectorAll(".card");
  if (btns.length && cards.length) {
    var apply = function (cat) {
      cards.forEach(function (c) {
        var show = cat === "all" || c.getAttribute("data-category") === cat;
        c.classList.toggle("is-hidden", !show);
      });
      btns.forEach(function (b) {
        b.setAttribute("aria-pressed", b.getAttribute("data-cat") === cat ? "true" : "false");
      });
    };
    btns.forEach(function (b) {
      b.addEventListener("click", function () { apply(b.getAttribute("data-cat")); });
    });
  }

  // ---- (2) copy-to-clipboard ------------------------------------------------
  document.querySelectorAll(".cmd[data-copy]").forEach(function (pre) {
    var btn = pre.querySelector(".copy-btn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var text = pre.getAttribute("data-copy");
      var done = function () {
        btn.textContent = "Copied";
        btn.classList.add("copied");
        setTimeout(function () {
          btn.textContent = "Copy";
          btn.classList.remove("copied");
        }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand("copy"); done(); } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  });

  // ---- (3) mobile nav toggle -------------------------------------------------
  var header = document.querySelector(".site-header");
  var toggle = document.querySelector(".nav-toggle");
  if (header && toggle) {
    toggle.addEventListener("click", function () {
      var open = header.classList.toggle("nav-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    header.querySelectorAll("nav a").forEach(function (a) {
      a.addEventListener("click", function () {
        header.classList.remove("nav-open");
        toggle.setAttribute("aria-expanded", "false");
      });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && header.classList.contains("nav-open")) {
        header.classList.remove("nav-open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.focus();
      }
    });
  }

  // ---- (4) scroll reveal ------------------------------------------------------
  // Content is visible by default; hidden state only applies once JS marks the
  // document (reveal-ready), so no-JS and reduced-motion users lose nothing.
  var revealables = document.querySelectorAll(".reveal");
  if (revealables.length && !reduceMotion && "IntersectionObserver" in window) {
    document.documentElement.classList.add("reveal-ready");
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) {
          en.target.classList.add("in");
          io.unobserve(en.target);
        }
      });
    }, { rootMargin: "0px 0px -10% 0px", threshold: 0.08 });
    revealables.forEach(function (el) { io.observe(el); });
    // safety sweep: anything already above/inside the viewport at init
    // (anchor jumps, short pages) must never stay hidden
    requestAnimationFrame(function () {
      revealables.forEach(function (el) {
        if (el.classList.contains("in")) return;
        var rect = el.getBoundingClientRect();
        if (rect.top < 0 || rect.top < window.innerHeight * 0.92) el.classList.add("in");
      });
    });
  }

  // ---- (5) live command-center widget ----------------------------------------
  var widget = document.querySelector(".live-widget");
  if (!widget) return;
  var set = function (key, value) {
    var el = widget.querySelector('[data-lw="' + key + '"]');
    if (el) el.textContent = value;
  };
  var ageText = function (iso) {
    var t = Date.parse(iso);
    if (isNaN(t)) return "";
    var mins = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (mins < 1) return "JUST NOW";
    if (mins < 60) return mins + " MIN AGO";
    if (mins < 1440) return Math.floor(mins / 60) + "H AGO";
    return Math.floor(mins / 1440) + "D AGO";
  };
  var src = widget.getAttribute("data-src");
  if (!src || !window.fetch) return;
  var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  var timer = controller ? setTimeout(function () { controller.abort(); }, 6000) : null;
  fetch(src, controller ? { signal: controller.signal } : {})
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(function (state) {
      if (timer) clearTimeout(timer);
      if (!state || !Array.isArray(state.repos)) return;
      set("repos", String(state.repos.length));
      var latest = null;
      state.repos.forEach(function (r) {
        var rel = r && r.releases && r.releases.latest;
        if (rel && (!latest || (rel.published_at || "") > (latest.published_at || ""))) latest = rel;
      });
      if (latest && latest.tag_name) set("release", latest.tag_name);
      if (state.generated_at) set("age", ageText(state.generated_at) || "SYNCED");
      set("note", "Live from draftbyte command center state.json.");
      widget.classList.add("is-live");
    })
    .catch(function () {
      // graceful degradation: static build-time values stay on screen
      set("note", "Live fetch unavailable — showing the build-time snapshot.");
    });
})();
