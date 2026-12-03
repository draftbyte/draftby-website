// DraftByte showcase — progressive enhancement only.
// (1) Category filter on the home grid. (2) Copy-to-clipboard on install commands.
// Without JS, all cards render and links work; with JS, filtering is instant.
(function () {
  "use strict";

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
})();
