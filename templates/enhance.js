// DraftByte showcase — progressive enhancement only.
// (1) Category filter on the home grid. (2) Copy-to-clipboard on install commands.
// (3) Mobile nav: full-screen overlay menu (staggered slide-in, focus trap,
//     ESC/backdrop close). Without JS the inline nav stays visible.
// (4) Scroll reveal via IntersectionObserver; disabled under prefers-reduced-motion.
// (5) Live command-center widget: fetches state.json, upgrades the static
//     build-time fallback values; on any failure the static values remain.
(function () {
  "use strict";
  // mark JS availability for CSS (overlay nav hides the inline nav only when JS works)
  document.documentElement.classList.add("js");

  var reduceMotion = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- (1) category filter -------------------------------------------------
  var btns = document.querySelectorAll(".filter-btn");
  var cards = document.querySelectorAll(".card, .index-row");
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

  // ---- (3) mobile nav: full-screen ledger overlay ---------------------------
  // Without JS the nav stays visible in the header (progressive enhancement:
  // the toggle only *adds* the overlay behavior on small screens).
  var header = document.querySelector(".site-header");
  var toggle = document.querySelector(".nav-toggle");
  if (header && toggle) {
    var nav = header.querySelector("#site-nav");
    var closeBtn = nav ? nav.querySelector(".nav-close") : null;
    var focusablesIn = function () {
      return nav ? Array.prototype.filter.call(
        nav.querySelectorAll("a[href], button"),
        function (el) { return el.offsetParent !== null; }) : [];
    };
    var openNav = function () {
      header.classList.add("nav-open");
      toggle.setAttribute("aria-expanded", "true");
      document.body.classList.add("nav-locked");
      // keep background content out of tab order while the overlay is open
      document.querySelectorAll("main, .site-footer").forEach(function (el) { el.inert = true; });
      // focus after the visibility transition has begun (2 frames)
      if (closeBtn) requestAnimationFrame(function () {
        requestAnimationFrame(function () { closeBtn.focus(); });
      });
    };
    var closeNav = function (refocus) {
      header.classList.remove("nav-open");
      toggle.setAttribute("aria-expanded", "false");
      document.body.classList.remove("nav-locked");
      document.querySelectorAll("main, .site-footer").forEach(function (el) { el.inert = false; });
      if (refocus !== false) toggle.focus();
    };
    toggle.addEventListener("click", function () {
      if (header.classList.contains("nav-open")) closeNav(); else openNav();
    });
    if (closeBtn) closeBtn.addEventListener("click", function () { closeNav(); });
    // backdrop close: the overlay itself fills the screen, so a click that
    // lands on the nav element (not one of its controls) counts as a backdrop
    if (nav) nav.addEventListener("click", function (e) {
      if (e.target === nav) closeNav();
    });
    header.querySelectorAll("nav a").forEach(function (a) {
      a.addEventListener("click", function () { closeNav(false); });
    });
    document.addEventListener("keydown", function (e) {
      if (!header.classList.contains("nav-open")) return;
      if (e.key === "Escape") { closeNav(); return; }
      if (e.key === "Tab" && nav) {
        // focus trap inside the overlay
        var items = focusablesIn();
        if (!items.length) return;
        var first = items[0], last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    });
  }

  // ---- (3b) section-index scroll spy (home page, desktop rail) ---------------
  var siLinks = document.querySelectorAll(".section-index a[data-si]");
  var siTargets = [];
  siLinks.forEach(function (a) {
    var t = document.getElementById(a.getAttribute("data-si"));
    if (t) siTargets.push([t, a]);
  });
  if (siTargets.length && "IntersectionObserver" in window && !reduceMotion) {
    var spy = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        siLinks.forEach(function (a) { a.classList.remove("is-current"); });
        var hit = siTargets.filter(function (p) { return p[0] === en.target; })[0];
        if (hit) hit[1].classList.add("is-current");
      });
    }, { rootMargin: "-30% 0px -60% 0px" });
    siTargets.forEach(function (p) { spy.observe(p[0]); });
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

  // ---- (3b) recorded-session terminal replay --------------------------------
  // Each .term ships with the full static transcript inside <pre class="term-out">
  // (the no-JS / reduced-motion state). When allowed, we type the transcript out
  // from data/demos.json — a replay of a genuinely recorded session. Nothing is
  // executed here: it is text scheduling, one span per line.
  var terms = document.querySelectorAll(".term[data-demo]");
  if (terms.length) {
    var demos = {};
    var dataEl = document.getElementById("demos-data");
    if (dataEl) {
      try { demos = JSON.parse(dataEl.textContent).sessions || {}; }
      catch (e) { demos = {}; }
    }
    var typeSession = function (term, script, done) {
      var pre = term.querySelector(".term-out code");
      if (!pre) return;
      pre.textContent = "";
      var i = 0;
      var nextLine = function () {
        if (i >= script.length) { if (done) done(); return; }
        var step = script[i++];
        var span = document.createElement("span");
        if (step.cls) span.className = "t-" + step.cls;
        pre.appendChild(span);
        pre.appendChild(document.createTextNode("\n"));
        var chars = step.text || "";
        var c = 0;
        var perChar = chars.length ? Math.max(4, Math.min(28, Math.round((step.delay_ms || 30) / chars.length))) : 0;
        var tick = function () {
          if (c < chars.length) {
            span.textContent += chars.charAt(c++);
            setTimeout(tick, perChar);
          } else {
            setTimeout(nextLine, 60);
          }
        };
        tick();
      };
      nextLine();
    };
    terms.forEach(function (term) {
      var demo = demos[term.getAttribute("data-demo")];
      var replay = term.querySelector(".term-replay");
      var cursor = term.querySelector(".term-cursor");
      var started = false;
      var finish = function () {
        if (cursor) cursor.classList.remove("typing");
        if (replay) replay.hidden = false;
      };
      var start = function () {
        if (!demo || !Array.isArray(demo.script) || started) return;
        started = true;
        if (cursor) cursor.classList.add("typing");
        typeSession(term, demo.script, finish);
      };
      if (demo && !reduceMotion && "IntersectionObserver" in window) {
        var io = new IntersectionObserver(function (entries) {
          entries.forEach(function (en) {
            if (en.isIntersecting) { io.disconnect(); start(); }
          });
        }, { threshold: 0.3 });
        io.observe(term);
      }
      // reduced-motion / no-IO / no data: static transcript stays as-is
      if (replay) replay.addEventListener("click", function () {
        started = false;
        replay.hidden = true;
        start();
      });
    });
  }

  // ---- (6) theme toggle: manual light/dark, persisted to localStorage ------
  // The head script resolves the initial theme (stored override, else system
  // preference) and sets data-theme before first paint — no flash.
  var themeBtn = document.querySelector("[data-theme-toggle]");
  if (themeBtn) {
    var syncThemeBtn = function () {
      var dark = document.documentElement.getAttribute("data-theme") === "dark";
      themeBtn.setAttribute("aria-pressed", String(dark));
      themeBtn.textContent = dark ? "LIGHT MODE" : "DARK MODE";
    };
    syncThemeBtn();
    themeBtn.addEventListener("click", function () {
      var dark = document.documentElement.getAttribute("data-theme") === "dark";
      var next = dark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("db-theme", next); } catch (e) {}
      syncThemeBtn();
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
