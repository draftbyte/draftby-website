#!/usr/bin/env python3
"""Unit tests for generate.py (stdlib unittest, offline — no network)."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SITE_DIR))

import generate  # noqa: E402

SNAPSHOT = json.loads((SITE_DIR / "data" / "snapshot.json").read_text(encoding="utf-8"))
SNAPSHOT = {k: v for k, v in SNAPSHOT.items() if not k.startswith("_")}


def make_site(extra_projects=()):
    text = (SITE_DIR / "site.yml").read_text(encoding="utf-8")
    site = generate.parse_site_yaml(text)
    for p in extra_projects:
        site.setdefault("projects", []).append(dict(p))
    return site


def build_to_tmp(site, snapshot=SNAPSHOT, readmes=None):
    tmp = tempfile.mkdtemp()
    files = generate.build(site, snapshot, tmp, readmes)
    out = Path(tmp)
    return out, files


def read(out, name):
    return (out / name).read_text(encoding="utf-8")


class TestYamlParser(unittest.TestCase):
    def test_parse_real_site_yml(self):
        site = generate.parse_site_yaml((SITE_DIR / "site.yml").read_text(encoding="utf-8"))
        self.assertEqual(site["site"]["title"], "DraftByte")
        self.assertEqual(site["site"]["github"], "draftbyte")
        self.assertEqual(site["categories"], ["CLI Tools", "Web Templates", "Utilities"])
        self.assertGreaterEqual(len(site["projects"]), 1)
        p = site["projects"][0]
        self.assertEqual(p["repo"], "draftbyte/draftbyte")
        self.assertEqual(p["name"], "dbcheck")
        self.assertEqual(p["category"], "CLI Tools")
        self.assertIn("provenance.json", p["install"])
        self.assertIn("git clone", p["install"])
        self.assertNotIn("\n", p["install"])
        self.assertTrue(p["demo"].startswith("$ python3"))

    def test_block_scalar_folding(self):
        site = generate.parse_site_yaml((SITE_DIR / "site.yml").read_text(encoding="utf-8"))
        desc = site["projects"][0]["description"]
        self.assertNotIn("\n", desc)

    def test_ignores_example_snapshot_keys(self):
        raw = json.loads((SITE_DIR / "data" / "snapshot.json").read_text(encoding="utf-8"))
        self.assertTrue(any(k.startswith("_EXAMPLE_") for k in raw))


class TestBuildPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, cls.files = build_to_tmp(cls.site)

    def test_expected_files(self):
        for name in ("index.html", "about.html", "contact.html", "style.css",
                     "projects/dbcheck.html"):
            self.assertIn(name, self.files, name)
            self.assertTrue((self.out / name).exists(), name)

    def test_index_has_cards_and_filter(self):
        html = read(self.out, "index.html")
        n = len(self.site["projects"])
        self.assertEqual(html.count('<article class="card reveal ledger-row"'), n)
        self.assertIn('data-category="CLI Tools"', html)
        cats = {}
        for p in self.site["projects"]:
            cats[p["category"]] = cats.get(p["category"], 0) + 1
        for cat, count in cats.items():
            self.assertIn('data-cat="%s"' % cat, html)
            self.assertRegex(html, r'data-cat="%s"[^>]*>\s*%s\s*<span class="filter-count">%d</span>'
                             % (re.escape(cat), re.escape(cat), count))
        self.assertIn('data-cat="all"', html)

    def test_index_hero_and_meta(self):
        html = read(self.out, "index.html")
        self.assertIn("honestly", html)
        self.assertIn('class="hl"', html)   # neo-brutalist hero highlight block
        self.assertIn("hero-stats", html)   # honest stat strip
        self.assertIn('rel="canonical"', html)
        self.assertIn("og:title", html)
        self.assertIn("og:description", html)
        self.assertIn('name="description"', html)
        self.assertIn("rel=\"icon\" href=\"data:image/svg+xml", html)
        self.assertIn("prefers-color-scheme", read(self.out, "tokens.css"))
        self.assertIn("[data-theme=\"dark\"]", read(self.out, "tokens.css"))

    def test_project_page_content(self):
        html = read(self.out, "projects/dbcheck.html")
        self.assertIn("dbcheck", html)
        self.assertIn("Install", html)
        self.assertIn("Example output", html)
        self.assertIn("Changelog", html)
        self.assertIn("v1.0.0", html)
        self.assertIn("OK: record valid (D1-D4 pass)", html)
        self.assertIn("git clone https://github.com/draftbyte/draftbyte", html)
        # copyable install command
        self.assertIn("data-copy=", html)
        self.assertIn("copy-btn", html)
        self.assertIn("canonical", html)
        # nested page must point at ../style.css and ../index.html
        self.assertIn('href="../style.css"', html)
        self.assertIn('href="../index.html"', html)

    def test_about_and_contact(self):
        about = read(self.out, "about.html")
        contact = read(self.out, "contact.html")
        self.assertIn("About DraftByte", about)
        self.assertIn('aria-current="page"', about)
        self.assertIn("Contact", contact)
        self.assertIn("SECURITY.md", contact)

    def test_nav_links_resolve(self):
        html = read(self.out, "index.html")
        self.assertIn('href="about.html"', html)
        self.assertIn('href="contact.html"', html)
        self.assertIn('href="projects/dbcheck.html"', html)


class TestLabSection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, cls.files = build_to_tmp(cls.site)

    def test_lab_rendered_from_site_yml(self):
        html = read(self.out, "index.html")
        lab = self.site.get("lab") or []
        self.assertTrue(lab)
        self.assertIn("The Lab", html)
        for item in lab:
            self.assertIn(generate.esc(item["name"]), html)
            self.assertIn(generate.esc(item["blurb"]).split()[0], html)
        # WIP statuses must be visibly distinct from shipped badges
        self.assertIn(">exploring</span>", html)
        self.assertIn(">planned</span>", html)
        self.assertIn("NOT shipped", html)

    def test_no_lab_items_means_no_lab_section(self):
        site = make_site()
        site["lab"] = []
        out, _ = build_to_tmp(site)
        self.assertNotIn('id="lab"', read(out, "index.html"))


class TestReadmeQuickstart(unittest.TestCase):
    README = (
        "# dbcheck\n"
        "\n"
        "A provenance validator with `inline code` and **bold** claims.\n"
        "\n"
        "```sh\n"
        "python3 dbcheck.py validate\n"
        "```\n"
        "\n"
        "## Install\n"
        "\n"
        "Later section, excluded.\n"
    )

    def test_extract_readme_intro(self):
        intro = generate.extract_readme_intro(self.README)
        self.assertNotIn("Later section", intro)
        self.assertIn("provenance validator", intro)
        self.assertEqual(generate.extract_readme_intro("# only title\n"), "")

    def test_readme_intro_html_escapes_hostile_input(self):
        hostile = "<script>alert(1)</script> `x` **b**\n\n```sh\nrm -rf / <>&\n```"
        out = generate.readme_intro_html(hostile)
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn("<code>x</code>", out)
        self.assertIn("<b>b</b>", out)
        self.assertIn("<pre", out)

    def test_project_page_includes_quickstart_from_cache(self):
        site = make_site()
        out, _ = build_to_tmp(site, readmes={"draftbyte/draftbyte": self.README})
        html = read(out, "projects/dbcheck.html")
        self.assertIn("Quickstart", html)
        self.assertIn("From the repository README", html)
        self.assertIn("provenance validator", html)
        self.assertIn("python3 dbcheck.py validate", html)
        # other projects without cached README keep the fallback (no Quickstart)
        self.assertNotIn("Quickstart", read(out, "projects/pocketbox.html"))

    def test_readme_cache_written_and_reused_offline(self):
        site = make_site()
        out, files = build_to_tmp(site, readmes={"draftbyte/draftbyte": self.README})
        self.assertIn("cache/readmes.json", files)
        cached = json.loads((out / "cache" / "readmes.json").read_text(encoding="utf-8"))
        self.assertEqual(cached["draftbyte/draftbyte"], self.README)

    def test_truncated_readme_ends_cleanly(self):
        site = make_site()
        long_readme = "para\n\n" + ("word " * 3000)
        out, _ = build_to_tmp(site, readmes={"draftbyte/draftbyte": long_readme})
        html = read(out, "projects/dbcheck.html")
        self.assertIn("Quickstart", html)
        self.assertIn("&hellip;", html)


class TestHeroWidget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, _ = build_to_tmp(cls.site)

    def test_widget_present_with_static_fallback(self):
        html = read(self.out, "index.html")
        self.assertIn("live-widget", html)
        self.assertIn("command-center/data/state.json", html)
        # static values are inline (the no-JS / fetch-failure state)
        expected_repos = len(SNAPSHOT) or len(self.site["projects"])
        self.assertIn('data-lw="repos">%d</dd>' % expected_repos, html)
        self.assertIn('data-lw="release">', html)
        self.assertIn("Static snapshot", html)

    def test_widget_fallback_reflects_snapshot_release(self):
        # Generator picks the newest release BY DATE (not lexicographic tag),
        # matching enhance.js's live-feed selection logic.
        latest, latest_date = "", ""
        for data in SNAPSHOT.values():
            rel = (data.get("latest_release") or {})
            if rel.get("tag") and rel.get("date", "") > latest_date:
                latest, latest_date = rel["tag"], rel["date"]
        html = read(self.out, "index.html")
        self.assertIn('data-lw="release">%s</dd>' % latest, html)


class TestMobileNav(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, _ = build_to_tmp(cls.site)

    def test_nav_toggle_in_base_pages(self):
        for name in ("index.html", "about.html", "projects/dbcheck.html"):
            html = read(self.out, name)
            self.assertIn("nav-toggle", html)
            self.assertIn('aria-expanded="false"', html)
            self.assertIn('aria-controls="site-nav"', html)
            self.assertIn('id="site-nav"', html)

    def test_mobile_nav_css_exists_and_targets_640(self):
        css = read(self.out, "style.css")
        self.assertIn(".nav-toggle", css)
        self.assertIn(".site-header.nav-open nav", css)
        self.assertRegex(css, r"@media \(max-width: 640px\)[\s\S]*\.site-header\.nav-open nav")


class TestLedgerConcept(unittest.TestCase):
    """v3 concept: numbered ledger rows with rubber-stamp statuses, stats
    ticker, sticky section index, and the full-screen overlay nav markup."""
    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, _ = build_to_tmp(cls.site)

    def test_ledger_row_per_project_with_stamp(self):
        html = read(self.out, "index.html")
        for i, p in enumerate(self.site["projects"], 1):
            self.assertIn('<article class="card reveal ledger-row" data-category="%s">'
                          % p.get("category", "Utilities"), html)
            self.assertIn('<span class="row-no" aria-hidden="true">%02d</span>' % i, html)
            stamp = "SHIPPED" if (p.get("status") or "draft").lower() == "released" else "WIP"
            self.assertIn('">%s</span>' % stamp, html)
        self.assertIn("ledger-list", html)

    def test_ticker_strip_uses_real_build_stats(self):
        html = read(self.out, "index.html")
        n = len(self.site["projects"])
        self.assertIn("%d ENTRIES SHIPPED" % n, html)
        self.assertIn("ticker-band", html)
        self.assertNotIn("SHIP IT", html)  # decorative v2 marquee is gone

    def test_section_index_present_with_anchors(self):
        html = read(self.out, "index.html")
        self.assertIn('class="section-index"', html)
        self.assertIn('id="toolbox"', html)
        self.assertIn('id="lab"', html)
        self.assertIn('href="#toolbox"', html)

    def test_terminal_widget_markup(self):
        html = read(self.out, "index.html")
        self.assertIn("LEDGER://LIVE-FEED", html)
        self.assertIn("lw-cursor", html)
        self.assertIn("$ repos --count", html)

    def test_overlay_nav_markup(self):
        for name in ("index.html", "about.html", "projects/dbcheck.html"):
            html = read(self.out, name)
            self.assertIn("nav-close", html)
            self.assertIn('aria-label="Close menu"', html)

    def test_overlay_css_and_reduced_motion(self):
        css = read(self.out, "style.css")
        self.assertIn(".js .site-header.nav-open nav", css)
        self.assertIn(".nav-close", css)
        self.assertIn("nav-locked", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("prefers-color-scheme", read(self.out, "tokens.css"))


class TestDesignSystemV2(unittest.TestCase):
    """Design System v2 compliance (DESIGN_SYSTEM.md §10): tokens-first
    stylesheets, fluid type, Ink Night dark theme, polish layer. Data-driven:
    every check derives from the built docs/ output, not hand-copied values."""

    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, _ = build_to_tmp(cls.site)
        cls.tokens = read(cls.out, "tokens.css")
        cls.css = read(cls.out, "style.css")
        cls.base = (SITE_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        cls.index = read(cls.out, "index.html")

    def test_no_raw_hex_outside_tokens_css(self):
        """Acceptance §10.1: zero raw hex in components/styles except tokens.css."""
        for name, text in (("style.css", self.css), ("index.html", self.index),
                           ("projects.html", read(self.out, "projects.html")),
                           ("about.html", read(self.out, "about.html")),
                           ("projects/dbcheck.html", read(self.out, "projects/dbcheck.html"))):
            hexes = re.findall(r"#[0-9a-fA-F]{3,8}\b", text)
            self.assertEqual(hexes, [], "%s has raw hexes: %s" % (name, hexes))
        # tokens.css must actually define the palette (the only legal hex home)
        self.assertIn("#faf6ed", self.tokens)
        self.assertIn("#141310", self.tokens)

    def test_no_px_font_sizes(self):
        """Acceptance §10.2: all font-size declarations use --text-* tokens."""
        offenders = re.findall(r"font-size\s*:\s*[^;]*\d+(?:\.\d+)?px[^;]*;", self.css)
        self.assertEqual(offenders, [], offenders)
        for name, text in (("style.css", self.css), ("tokens.css", self.tokens)):
            for decl in re.findall(r"font-size\s*:\s*([^;]+);", text):
                d = decl.strip()
                self.assertTrue(
                    d.startswith("var(--text-") or d == "100%",  # 100% = user-zoom-safe root
                    "%s font-size not tokenized: %s" % (name, decl))
        # fluid clamp() scale with rem min/max
        for tok in ("--text-xs", "--text-sm", "--text-base", "--text-lg",
                    "--text-xl", "--text-2xl", "--text-display", "--text-hero"):
            m = re.search(re.escape(tok) + r"\s*:\s*clamp\(([^)]+)\)", self.tokens)
            self.assertIsNotNone(m, tok)
            self.assertIn("rem", m.group(1), tok)
            self.assertIn("vw", m.group(1), tok)

    def test_dark_theme_mechanism(self):
        """§10.3: attribute override + system default + FOUC-safe + toggle."""
        tokens = self.tokens
        self.assertIn('[data-theme="dark"]', tokens)
        self.assertIn("@media (prefers-color-scheme: dark)", tokens)
        self.assertIn(':root:not([data-theme="light"])', tokens)
        # Ink Night palette values
        for hex_ in ("#141310", "#1d1b16", "#26231d", "#efe9dd", "#b3ac9e",
                     "#a08bff", "#ff7a5c"):
            self.assertIn(hex_, tokens)
        # FOUC: inline head script sets data-theme before paint; visibility guard
        self.assertIn("data-theme", self.base)
        self.assertIn("localStorage.getItem", self.base)
        self.assertIn("prefers-color-scheme", self.base)
        self.assertLess(self.base.index("<script>"), self.base.index("tokens.css"))
        self.assertIn("html { visibility: hidden; }", self.css)
        self.assertIn("noscript", self.base)
        # toggle button + persistence logic
        self.assertIn("data-theme-toggle", self.base)
        self.assertIn("db-theme",
                      (SITE_DIR / "templates" / "enhance.js").read_text(encoding="utf-8"))
        self.assertIn("theme-toggle", self.css)

    def test_role_tokens_and_error_grades(self):
        """Role-based color; error TEXT grade #c43617; #e8452c demoted to fill only."""
        for tok in ("--bg", "--surface", "--surface-2", "--ink", "--ink-muted",
                    "--accent", "--accent-ink", "--border", "--focus",
                    "--selection-bg", "--error", "--warn", "--ok", "--shadow-color"):
            self.assertRegex(self.tokens, r"%s\s*:" % re.escape(tok))
        self.assertIn("#c43617", self.tokens)  # error text grade
        fill_lines = [ln for ln in self.tokens.splitlines() if "#e8452c" in ln]
        self.assertTrue(fill_lines and all("fill" in ln for ln in fill_lines))
        # components never reference primitives directly
        for prim in ("var(--paper)", "var(--white)", "var(--violet-text)"):
            self.assertNotIn(prim, self.css)

    def test_polish_layer(self):
        """§10.5–6: focus ring, selection, scrollbar, caps tracking, balance, tabular-nums."""
        self.assertRegex(self.css, r":focus-visible[^}]*outline:\s*3px solid var\(--focus\)")
        self.assertRegex(self.css, r":focus-visible[^}]*outline-offset:\s*3px")
        self.assertIn("::selection", self.css)
        self.assertIn("::-webkit-scrollbar", self.css)
        self.assertIn("scrollbar-color", self.css)
        self.assertIn("text-wrap: balance", self.css)
        self.assertIn("font-variant-numeric: tabular-nums", self.css)
        # letter-spacing: only the 4 tracking tokens (plus explicit 0 resets)
        allowed = {"var(--track-caps)", "var(--track-caps-wide)",
                   "var(--track-heading)", "var(--track-display)"}
        for decl in re.findall(r"letter-spacing\s*:\s*([^;]+);", self.css):
            d = decl.strip()
            self.assertTrue(d in allowed or float(d) == 0.0,
                            "non-token letter-spacing: " + d)
        # 12 hand-tuned trackings collapsed into 4 tokens
        self.assertEqual(len(set(re.findall(r"--track-[a-z-]+\s*:", self.tokens))), 4)
        # no Space Grotesk 500 in the font request (audit gap #10)
        self.assertNotIn("Space+Grotesk:wght@400;500", self.base)
        self.assertIn("Space+Grotesk:wght@400;700", self.base)

    def test_spacing_shadow_motion_scales(self):
        for i in range(1, 10):
            self.assertRegex(self.tokens, r"--space-%d\s*:" % i)
        for tok in ("--shadow-sm", "--shadow-md", "--shadow-lg", "--dur-fast",
                    "--dur", "--ease", "--radius", "--radius-sm", "--radius-pill"):
            self.assertRegex(self.tokens, r"%s\s*:" % re.escape(tok))
        self.assertRegex(self.tokens, r"--shadow-sm\s*:\s*3px 3px 0 var\(--shadow-color\)")
        # prefers-reduced-motion still honored
        self.assertIn("prefers-reduced-motion", self.css)

    def test_pages_link_tokens_before_style(self):
        for name in ("index.html", "about.html", "contact.html", "projects.html",
                     "projects/dbcheck.html"):
            html = read(self.out, name)
            self.assertLess(html.index("tokens.css"), html.index("style.css"), name)

    def test_hero_uses_text_hero_token(self):
        self.assertIn("font-size: var(--text-hero)", self.css)


if __name__ == "__main__":
    unittest.main()


class TestAllProjectsPage(unittest.TestCase):
    """..."""
    @classmethod
    def setUpClass(cls):
        cls.site = make_site()
        cls.out, cls.files = build_to_tmp(cls.site)

    def test_page_written_and_nav_linked(self):
        self.assertIn("projects.html", self.files)
        html = read(self.out, "projects.html")
        self.assertIn('aria-current="page"', html)
        # nav links to it from every page, desktop + (same) mobile overlay nav
        for name in ("index.html", "about.html", "contact.html"):
            self.assertIn('href="projects.html"', read(self.out, name), name)
        nested = read(self.out, "projects/dbcheck.html")
        self.assertIn('href="../projects.html"', nested)

    def test_one_row_per_project_with_stamp_and_links(self):
        html = read(self.out, "projects.html")
        for p in self.site["projects"]:
            slug = p.get("slug") or generate.slugify(p.get("name") or p["repo"].split("/")[-1])
            self.assertIn('<div class="index-row" data-category="%s">'
                          % p.get("category", "Utilities"), html)
            self.assertIn('href="projects/%s.html"' % slug, html)
            self.assertIn('href="https://github.com/%s"' % p["repo"], html)
            stamp = "SHIPPED" if (p.get("status") or "").lower() == "released" else "WIP"
            self.assertIn(">%s</span>" % stamp, html)
        self.assertEqual(html.count('<div class="index-row"'),
                         len(self.site["projects"]))

    def test_filter_bar_data_driven(self):
        html = read(self.out, "projects.html")
        self.assertIn('data-cat="all"', html)
        for c in self.site["categories"]:
            n = sum(1 for p in self.site["projects"]
                    if p.get("category", "Utilities") == c)
            self.assertRegex(html, r'data-cat="%s"[^>]*>\s*%s\s*'
                             r'<span class="filter-count">%d</span>'
                             % (re.escape(c), re.escape(c), n))

    def test_recorded_demo_blocks_data_driven(self):
        demos = generate.load_demos()
        sessions = demos.get("sessions") or {}
        html = read(self.out, "projects.html")
        for p in self.site["projects"]:
            key = p.get("demo_key")
            if not key or key not in sessions:
                continue
            demo = sessions[key]
            self.assertIn('id="demo-%s"' % key, html)
            self.assertIn("RECORDED SESSION", html)
            self.assertIn("RECORDED SESSION &mdash; %s %s"
                          % (demo["tool"], demo["version"]), html)
            self.assertIn('data-demo="%s"' % key, html)
            # static transcript ships inline (no-JS fallback)
            self.assertIn(generate.esc(demo["command"]), html)
            # honesty copy: typed replay, nothing executes in the browser
            self.assertIn("typed replay", html)
            self.assertIn("nothing executes in your browser", html)
            # transcript text is escaped (no raw markup from tool output)
            self.assertNotIn("<script>alert", html)

    def test_demos_json_structure_is_typing_script(self):
        demos = generate.load_demos()
        self.assertIn("recorded_at", demos)
        for tool, demo in (demos.get("sessions") or {}).items():
            self.assertEqual(tool, demo["tool"])
            self.assertTrue(demo["version"])
            self.assertTrue(demo["command"])
            self.assertIsInstance(demo["script"], list)
            self.assertGreater(len(demo["script"]), 0)
            for step in demo["script"]:
                self.assertIn("delay_ms", step)
                self.assertIn("text", step)
                self.assertGreaterEqual(step["delay_ms"], 0)
                self.assertNotIn("\x1b[", step["text"])  # ANSI stripped

    def test_demos_json_shipped_to_docs_data(self):
        demos_src = SITE_DIR / "data" / "demos.json"
        if demos_src.exists():
            self.assertIn("data/demos.json", self.files)
            shipped = json.loads((self.out / "data" / "demos.json")
                                 .read_text(encoding="utf-8"))
            self.assertEqual(set(shipped.get("sessions") or {}),
                             set(generate.load_demos()["sessions"]))

    def test_inline_demos_data_is_valid_json(self):
        html = read(self.out, "projects.html")
        m = re.search(r'<script type="application/json" id="demos-data">(.*?)</script>',
                      html, re.S)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        self.assertTrue(data.get("sessions"))

    def test_terminal_js_css_and_reduced_motion(self):
        js = (SITE_DIR / "templates" / "enhance.js").read_text(encoding="utf-8")
        self.assertIn(".term[data-demo]", js)
        self.assertIn("IntersectionObserver", js)
        self.assertIn("term-replay", js)
        css = read(self.out, "style.css")
        self.assertIn(".term", css)
        self.assertIn(".t-cmd", css)
        self.assertIn(".t-ok", css)
        self.assertIn("@keyframes term-blink", css)
        self.assertRegex(css, r"@media \(prefers-reduced-motion: reduce\)[\s\S]*term")
        self.assertIn(".index-row", css)
        self.assertRegex(css, r"@media \(max-width: 900px\)[\s\S]*\.index-row")


class TestEscaping(unittest.TestCase):
    def test_hostile_strings_are_escaped(self):
        site = make_site(extra_projects=[{
            "repo": "evil/x", "name": '<script>alert("x")</script>',
            "category": "Utilities", "status": "beta",
            "install": 'git clone "x" && rm -rf / <>&',
            "description": "desc & <b>not bold</b>",
            "slug": "evil",
        }])
        out, _ = build_to_tmp(site)
        card = read(out, "index.html")
        self.assertNotIn("<script>alert", card)
        self.assertIn("&lt;script&gt;alert", card)
        proj = read(out, "projects/evil.html")
        self.assertNotIn("<b>not bold</b>", proj)
        self.assertIn("&amp;", proj)
        self.assertIn("&lt;&gt;&amp;", proj)  # install command escaped in <pre>

    def test_quotes_escaped_in_attributes(self):
        site = make_site(extra_projects=[{
            "repo": 'evil/q" onmouseover="alert(1)', "name": "q",
            "category": "Utilities", "slug": "q",
        }])
        out, _ = build_to_tmp(site)
        html = read(out, "index.html")
        self.assertNotIn(' onmouseover="alert(1)" href', html.replace("&quot;", '"'))

    def test_ampersand_in_desc(self):
        site = make_site(extra_projects=[{
            "repo": "evil/a", "name": "a", "category": "Utilities",
            "description": "fast & dirty", "slug": "a",
        }])
        out, _ = build_to_tmp(site)
        self.assertIn("fast &amp; dirty", read(out, "index.html"))


class TestHelpers(unittest.TestCase):
    def test_parse_repo_payload(self):
        repo = {"description": " d ", "topics": ["cli"], "stargazers_count": 7,
                "pushed_at": "2026-12-01T00:00:00Z"}
        rels = [{"draft": True, "tag_name": "v0"},
                {"draft": False, "tag_name": "v1.0.0", "published_at": "2026-11-28T10:00:00Z",
                 "html_url": "https://github.com/x/y/releases/tag/v1.0.0"}]
        data = generate.parse_repo_payload(repo, rels)
        self.assertEqual(data["stars"], 7)
        self.assertEqual(data["latest_release"]["tag"], "v1.0.0")
        self.assertEqual(data["latest_release"]["date"], "2026-11-28")
        self.assertEqual(data["description"], "d")

    def test_slugify(self):
        self.assertEqual(generate.slugify("dbcheck"), "dbcheck")
        self.assertEqual(generate.slugify("QR Generate!"), "qr-generate")

    def test_missing_snapshot_entry_is_tolerated(self):
        site = make_site()
        out, files = build_to_tmp(site, snapshot={})
        self.assertIn("index.html", files)
        self.assertIn("projects/dbcheck.html", files)

    def test_duplicate_slug_rejected(self):
        site = make_site(extra_projects=[{"repo": "x/y", "name": "dbcheck",
                                          "category": "CLI Tools"}])
        with self.assertRaises(SystemExit):
            build_to_tmp(site)


if __name__ == "__main__":
    unittest.main()
