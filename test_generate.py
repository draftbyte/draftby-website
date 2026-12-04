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


def build_to_tmp(site, snapshot=SNAPSHOT):
    tmp = tempfile.mkdtemp()
    files = generate.build(site, snapshot, tmp)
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
        self.assertEqual(html.count('<article class="card"'), n)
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
        self.assertIn("prefers-color-scheme", read(self.out, "style.css"))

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
