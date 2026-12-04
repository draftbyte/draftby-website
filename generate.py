#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent) per DraftByte's AI policy; self-reported, pending human review.
"""DraftByte project-showcase static site generator (Python stdlib only).

Usage:
  python3 generate.py --snapshot data/snapshot.json --out docs   # offline mode
  python3 generate.py --fetch --out docs                          # live GitHub API

Reads site.yml, merges GitHub API data (committed snapshot or live fetch),
and writes index.html, about.html, contact.html, style.css and
projects/<slug>.html into --out (default: docs/, which GitHub Pages serves).

site.yml is parsed by a deliberately narrow reader (see parse_site_yaml): the
file is human-edited with a fixed shape, so a full YAML parser is unnecessary.
"""

import argparse
import html
import json
import os
import re
import shutil
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = SITE_DIR / "templates"
DEFAULT_OUT = SITE_DIR / "docs"
GITHUB_API = "https://api.github.com"
TIMEOUT_S = 30
USER_AGENT = "draftbyte-showcase-generator/1.0"

CATEGORIES = ("CLI Tools", "Web Templates", "Utilities")
NAV = (("", "Home"), ("about", "About"), ("contact", "Contact"))

STATUS_CLASSES = {
    "released": "status-released",
    "beta": "status-beta",
    "draft": "status-draft",
    "wip": "status-draft",
    "planned": "status-planned",
}

ICONS = {
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
    "layout": ('<rect x="3" y="4" width="18" height="16" rx="2"/>'
               '<line x1="3" y1="10" x2="21" y2="10"/><line x1="10" y1="10" x2="10" y2="20"/>'),
    "wrench": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.5-2.5 2.6-2.6z"/>',
    "db": ('<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
           '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>'),
}
CATEGORY_ICONS = {"CLI Tools": "terminal", "Web Templates": "layout", "Utilities": "wrench"}

# Inline SVG favicon: dark rounded square, light "D" glyph. Data URI, no extra file.
FAVICON_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
               "<rect width='32' height='32' rx='7' fill='#1a1c1e'/>"
               "<path d='M10 8h6.5a8 8 0 0 1 0 16H10z' fill='none' stroke='#faf9f7' stroke-width='2.6'/>"
               "</svg>")
FAVICON = "data:image/svg+xml," + FAVICON_SVG.replace("#", "%23").replace("<", "%3C").replace(">", "%3E").replace("'", "%27")


# ---------------------------------------------------------------------------
# Minimal YAML reader for the fixed site.yml shape.
# Supports: 2-space indentation, scalars, lists ("- item" and "- key: value"),
# inline comments, quoted strings, and | / > block scalars.
# ---------------------------------------------------------------------------
def _strip_comment(line):
    out, in_s = [], None
    for ch in line:
        if in_s:
            out.append(ch)
            if ch == in_s:
                in_s = None
        elif ch in "\"'":
            in_s = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _parse_scalar(v):
    v = v.strip()
    if not v:
        return ""
    if v[0] == v[-1] and len(v) >= 2 and v[0] in "\"'":
        return v[1:-1]
    return v


def _parse_value(v):
    """Scalars plus one extension: inline lists like [A, B, C] (used by categories)."""
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        return [_parse_scalar(item) for item in inner.split(",")] if inner else []
    return _parse_scalar(v)


def _finish_block(block, style):
    key, holder, _block_style, lines = block
    nonempty = [ln for ln in lines if ln.strip()]
    min_ind = min((len(ln) - len(ln.lstrip(" ")) for ln in nonempty), default=0)
    dedented = [ln[min_ind:] if ln.strip() else "" for ln in lines]
    text_val = "\n".join(dedented).strip("\n")
    if style == ">":
        text_val = re.sub(r"\n(?=\S)", " ", text_val)
    holder[key] = text_val


def parse_site_yaml(text):
    """Parse site.yml into {"site": {...}, "categories": [...], "projects": [...]}."""
    root = {}
    stack = [(-1, root)]
    current_item = None
    block = None  # [key, holder, style, lines]
    block_indent = -1

    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        content = line.strip()

        if block is not None:
            if indent > block_indent:
                block[3].append(raw)
                continue
            _finish_block(block, block[2])
            block = None

        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if content.startswith("- "):
            rest = content[2:].strip()
            if isinstance(parent, list):
                if ":" in rest and not rest.startswith(('"', "'")):
                    item = {}
                    parent.append(item)
                    current_item = item
                    k, _, v = rest.partition(":")
                    item[_parse_scalar(k)] = _parse_scalar(v)
                    stack.append((indent + 1, item))
                else:
                    parent.append(_parse_scalar(rest))
                    current_item = None
            continue

        if ":" in content:
            k, _, v = content.partition(":")
            k = _parse_scalar(k)
            v = v.strip()
            if v in ("|", ">", "|-", ">-", "|+", ">+"):
                holder = parent if isinstance(parent, dict) else current_item
                block = [k, holder, v[0], []]
                block_indent = indent
                continue
            if v == "":
                child = [] if k in ("projects", "notes", "categories") else {}
                if isinstance(parent, dict):
                    parent[k] = child
                elif current_item is not None:
                    current_item[k] = child
                stack.append((indent, child))
            else:
                if isinstance(parent, dict):
                    parent[k] = _parse_value(v)
                elif current_item is not None:
                    current_item[k] = _parse_value(v)

    if block is not None:
        _finish_block(block, block[2])
    if isinstance(root.get("projects"), dict):
        root["projects"] = list(root["projects"].values())
    return root


# ---------------------------------------------------------------------------
# GitHub API fetch (--fetch only; offline-safe pure functions are unit-tested)
# ---------------------------------------------------------------------------
def github_request(path, token=None):
    url = path if path.startswith("http") else GITHUB_API + path
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    token = token or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer %s" % token)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_repo_payload(repo_json, releases_json):
    """Extract snapshot fields from GitHub API payloads. Pure function."""
    releases = releases_json or []
    latest = None
    for rel in releases:
        if not rel.get("draft"):
            latest = rel
            break
    return {
        "description": (repo_json.get("description") or "").strip(),
        "topics": list(repo_json.get("topics") or []),
        "stars": int(repo_json.get("stargazers_count") or 0),
        "pushed_at": repo_json.get("pushed_at") or "",
        "latest_release": {
            "tag": (latest.get("tag_name") or "") if latest else "",
            "date": (latest.get("published_at") or "")[:10] if latest else "",
            "url": (latest.get("html_url") or "") if latest else "",
        },
    }


def fetch_snapshot(repo_slugs, token=None):
    snapshot = {}
    for slug in repo_slugs:
        owner, name = slug.split("/", 1)
        repo_json = github_request("/repos/%s/%s" % (owner, name), token)
        releases_json = github_request("/repos/%s/%s/releases" % (owner, name), token)
        snapshot[slug] = parse_repo_payload(repo_json, releases_json)
    return snapshot


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def icon_svg(name):
    body = ICONS.get(name or "", ICONS["wrench"])
    return ('<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
            'aria-hidden="true">%s</svg>' % body)


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def load_template(name):
    return (TEMPLATES_DIR / name).read_text(encoding="utf-8")


def base_page(site, title, body, root="", active_nav=None, meta_description=None, canonical=None):
    nav = []
    for slug, label in NAV:
        href = root + ((slug + ".html") if slug else "index.html")
        cur = ' aria-current="page"' if slug == active_nav else ""
        nav.append('<a href="%s"%s>%s</a>' % (href, cur, esc(label)))
    site_url = (site.get("site") or {}).get("url", "").rstrip("/")
    if canonical is None:
        canonical = (root + (active_nav or "index") + ".html") if site_url else ""
    canonical = (site_url + "/" + canonical.lstrip("/")) if site_url else ""
    desc = meta_description or (site.get("site") or {}).get("description", "")
    colophon = "Generated by generate.py — the site is a view of the repositories, not a second copy of the truth."
    return load_template("base.html") % {
        "title": esc(title),
        "body": body,
        "nav": "\n      ".join(nav),
        "root": root,
        "year": date.today().year,
        "meta_description": esc(" ".join(desc.split())),
        "canonical": esc(canonical),
        "colophon": esc(colophon),
        "favicon": esc(FAVICON),
    }


def relative_date(iso):
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    days = (datetime.now(timezone.utc) - dt).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 30:
        return "%d days ago" % days
    months = days // 30
    if months < 12:
        return "%d month%s ago" % (months, "" if months == 1 else "s")
    return "%d year%s ago" % (days // 365, "" if days // 365 == 1 else "s")


def card_html(p, snap, root=""):
    snap = snap or {}
    cat = p.get("category", "Utilities")
    icon_name = p.get("icon") or CATEGORY_ICONS.get(cat, "wrench")
    desc = " ".join((snap.get("description") or p.get("description") or "").split())
    stars = int(snap.get("stars") or 0)
    status = (p.get("status") or "draft").lower()
    status_cls = STATUS_CLASSES.get(status, "status-draft")
    pushed = relative_date(snap.get("pushed_at", ""))
    href = root + "projects/%s.html" % esc(p["slug"])
    meta_bits = ['<span class="badge %s">%s</span>' % (status_cls, esc(status))]
    if pushed:
        meta_bits.append('<span class="caption">Updated %s</span>' % esc(pushed))
    if stars:
        meta_bits.append('<span class="caption">%d star%s</span>' % (stars, "" if stars == 1 else "s"))
    return (
        '<article class="card" data-category="%s">'
        '<a class="card-link" href="%s">'
        '<div class="card-head">'
        '<span class="card-icon">%s</span>'
        '<div><div class="card-name">%s</div><div class="card-repo">%s</div></div>'
        '</div>'
        '<p class="card-desc">%s</p>'
        '<div class="card-meta">%s</div>'
        "</a></article>"
    ) % (
        esc(cat), href, icon_svg(icon_name),
        esc(p.get("name") or p["slug"]), esc(p["repo"]),
        esc(desc), "".join(meta_bits),
    )


def code_block(text, copyable=False):
    copy_attr = ' data-copy="%s"' % esc(text) if copyable else ""
    btn = '<button class="copy-btn" type="button" aria-label="Copy to clipboard">Copy</button>' if copyable else ""
    return '<pre class="cmd"%s><code>%s</code>%s</pre>' % (copy_attr, esc(text), btn)


def project_page(p, snap, site):
    slug = p["slug"]
    repo = p["repo"]
    snap = snap or {}
    cat = p.get("category", "Utilities")
    status = (p.get("status") or "draft").lower()
    status_cls = STATUS_CLASSES.get(status, "status-draft")
    rel = snap.get("latest_release") or {}
    topics = snap.get("topics") or []
    desc = " ".join((snap.get("description") or p.get("description") or "").split())

    chips = ""
    if topics:
        chips = '<div class="chips">%s</div>' % "".join(
            '<span class="chip">%s</span>' % esc(t) for t in topics)

    head = (
        '<div class="proj-head container">'
        '<p><a class="back-link" href="../index.html">&larr; All projects</a></p>'
        '<h1>%s</h1>'
        '<p class="proj-sub">'
        '<span class="badge %s">%s</span>'
        '<span class="chip">%s</span>'
        '<a href="https://github.com/%s"><code>%s</code></a>'
        "</p>"
        "%s"
        "</div>"
    ) % (esc(p.get("name") or slug), status_cls, esc(status), esc(cat),
         esc(repo), esc(repo), chips)

    sections = ['<div class="proj-body container prose">']
    if desc:
        sections.append('<p class="lead">%s</p>' % esc(desc))
    if p.get("notes"):
        notes = p["notes"] if isinstance(p["notes"], list) else [p["notes"]]
        sections.append('<section class="proj-section"><h2>Notes</h2><ul>%s</ul></section>'
                        % "".join("<li>%s</li>" % esc(n) for n in notes))
    if p.get("install"):
        sections.append('<section class="proj-section"><h2>Install</h2>%s</section>'
                        % code_block(p["install"], copyable=True))
    if p.get("demo"):
        sections.append('<section class="proj-section"><h2>Example output</h2>%s</section>'
                        % code_block(p["demo"]))
    if rel.get("tag"):
        rel_url = rel.get("url") or ("https://github.com/%s/releases" % repo)
        sections.append(
            '<section class="proj-section"><h2>Changelog</h2>'
            '<div class="release-row"><span class="badge status-released">%s</span>'
            "<span>%s &middot; "
            '<a href="%s">release notes on GitHub</a></span></div>'
            "</section>"
            % (esc(rel["tag"]), esc(rel.get("date", "")), esc(rel_url)))
    sections.append(
        '<p><a class="btn" href="https://github.com/%s">View on GitHub</a>'
        ' <a class="btn-ghost" href="https://github.com/%s/issues">Issues</a></p>' % (esc(repo), esc(repo)))
    sections.append("</div>")
    sections.append('<script>%s</script>' % load_template("enhance.js"))

    meta = desc or ("Documentation for %s, part of DraftByte." % slug)
    return base_page(site, "%s" % (p.get("name") or slug), "\n".join(sections),
                     root="../", meta_description=meta, canonical="projects/%s.html" % slug)


def index_html(projects, snapshot, site, categories=CATEGORIES):
    """Home page: hero line + filter bar (all categories, incl. zero-count) + card grid."""
    snapshot = snapshot or {}
    counts = {c: sum(1 for p in projects if p.get("category", "Utilities") == c) for c in categories}

    btns = ['<button class="filter-btn" type="button" data-cat="all" aria-pressed="true">All'
            '<span class="filter-count">%d</span></button>' % len(projects)]
    for c in categories:
        btns.append('<button class="filter-btn" type="button" data-cat="%s" aria-pressed="false">%s'
                    '<span class="filter-count">%d</span></button>' % (esc(c), esc(c), counts[c]))

    cards = [card_html(p, snapshot.get(p["repo"], snapshot.get(p["slug"]))) for p in projects]
    if not cards:
        cards = ['<p class="muted">No projects yet — the first release is on its way.</p>']

    tagline = (site.get("site") or {}).get("tagline", "")
    n = len(projects)
    stats = (
        '<div class="hero-stats">'
        '<div class="stat-chip"><b>%d</b><span>PROJECTS SHIPPED</span></div>'
        '<div class="stat-chip"><b>$0</b><span>BUILD COST</span></div>'
        '<div class="stat-chip"><b>0</b><span>TRACKERS · NO ANALYTICS</span></div>'
        '<div class="stat-chip"><b>100%%</b><span>OFFLINE-FIRST TOOLS</span></div>'
        "</div>"
    ) % n
    body = (
        '<section class="hero container">'
        '<div class="hero-top">'
        '<span class="sticker sticker-lime tilt-l">SMALL TOOLS · BIG HONESTY</span>'
        '<span class="sticker sticker-violet tilt-r">AI DRAFTS · HUMAN AUDIT</span>'
        '<span class="sticker tilt-l">STATIC · NO TRACKING</span>'
        "</div>"
        '<h1 class="display">Small tools,<br>'
        '<span class="hl">honestly</span> <span class="hl2">built.</span></h1>'
        '<p class="lead">%s Each project ships with a provenance record: what the AI '
        "drafted, what a human verified, and what remains unverified.</p>"
        "%s"
        "</section>"
        '<div class="marquee-band" aria-hidden="true">'
        '<div class="track">'
        "<span>BUILD</span><span class=\"g\">◆</span><span>AUDIT</span><span class=\"g\">◆</span>"
        "<span>SHIP IT</span><span class=\"g\">◆</span><span>VERIFY</span><span class=\"g\">◆</span>"
        "<span>NO TRACKERS</span><span class=\"g\">◆</span><span>REPEAT</span><span class=\"g\">◆</span>"
        "<span>BUILD</span><span class=\"g\">◆</span><span>AUDIT</span><span class=\"g\">◆</span>"
        "<span>SHIP IT</span><span class=\"g\">◆</span><span>VERIFY</span><span class=\"g\">◆</span>"
        "<span>NO TRACKERS</span><span class=\"g\">◆</span><span>REPEAT</span><span class=\"g\">◆</span>"
        "</div></div>"
        '<section class="section container">'
        '<div class="section-head">'
        '<span class="no">01</span>'
        "<h2>The Toolbox</h2>"
        '<p class="section-sub">Every tool is a view of its repository — filter by category, click through for the full story.</p>'
        "</div>"
        '<div class="filter-bar" role="group" aria-label="Filter projects by category">%s</div>'
        '<div class="grid">%s</div>'
        "</section>"
        '<script>%s</script>'
    ) % (esc(tagline) + " " if tagline else "", stats, "".join(btns), "".join(cards),
         load_template("enhance.js"))
    return base_page(site, "Projects", body, active_nav="")


def about_html(site):
    body = (
        '<div class="page-body container prose">'
        '<h1 class="page-title">About DraftByte</h1>'
        '<div class="hero-top">'
        '<span class="sticker sticker-lime tilt-l">OFFLINE-FIRST</span>'
        '<span class="sticker sticker-tangerine tilt-r">DEPENDENCY-LIGHT</span>'
        '<span class="sticker tilt-l">PROVENANCE ON EVERY TOOL</span>'
        "</div>"
        '<p class="lead">DraftByte is a small workshop for offline, dependency-light '
        "tools — built as AI-assisted drafts that a human reviews and verifies "
        "before release.</p>"
        "<p>It is for people running software on constrained machines — Termux "
        "sessions, minimal containers, CI jobs — who want small tools and an honest "
        "account of how those tools were made.</p>"
        "<h2>How the projects are made</h2>"
        "<ul>"
        "<li>Every tool ships with a provenance record: what the AI drafted, what "
        "a human checked, and what remains unverified.</li>"
        "<li><code>dbcheck</code> validates those records — structure, evidence "
        "hashes and commit binding. It is a checker, not a certification.</li>"
        "<li>Claims about what has been verified are self-reported and limited to "
        "what the files in a repository actually show.</li>"
        "</ul>"
        "<h2>Why the site is generated</h2>"
        "<p>This site is a view of the repositories, not a second copy of the truth. "
        "Project data comes from the GitHub API on a schedule, so new releases "
        "appear here without anyone editing HTML by hand. A stale website is worse "
        "than no website; a generated one cannot go stale.</p>"
        '<p>See <a href="https://github.com/draftbyte/draftbyte">the main repository</a> '
        "for the AI policy, contribution guidelines and the provenance schema.</p>"
        "</div>"
    )
    return base_page(site, "About", body, active_nav="about")


def contact_html(site):
    body = (
        '<div class="page-body container prose">'
        '<h1 class="page-title">Contact</h1>'
        '<div class="hero-top">'
        '<span class="sticker sticker-violet tilt-l">GITHUB FIRST</span>'
        '<span class="sticker sticker-pink tilt-r">NO TRACKING · NO FORMS</span>'
        "</div>"
        '<p class="lead">The fastest way to reach the project is through GitHub. '
        "There is no contact form, no email address, no analytics and no tracking "
        "on this site — it is plain static HTML.</p>"
        '<ul class="contact-list">'
        '<li><span class="contact-label">Bugs &amp; ideas</span><span>'
        '<a href="https://github.com/draftbyte/draftbyte/issues">Open an issue</a> '
        "on the main repository — a short reproduction is worth a thousand words."
        "</span></li>"
        '<li><span class="contact-label">Proposing a tool</span><span>Read '
        '<a href="https://github.com/draftbyte/draftbyte/blob/main/CONTRIBUTING.md">'
        "CONTRIBUTING.md</a> first, then open a discussion.</span></li>"
        '<li><span class="contact-label">Security</span><span>Follow '
        '<a href="https://github.com/draftbyte/draftbyte/blob/main/SECURITY.md">'
        "SECURITY.md</a> — please do not open public issues for vulnerabilities."
        "</span></li>"
        "</ul>"
        "</div>"
    )
    return base_page(site, "Contact", body, active_nav="contact")


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def build(site, snapshot, out_dir):
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "projects").mkdir(parents=True)

    categories = site.get("categories") or list(CATEGORIES)
    projects = []
    for p in site.get("projects", []):
        proj = dict(p)
        proj["slug"] = proj.get("slug") or slugify(proj.get("name") or proj["repo"].split("/")[-1])
        if proj["slug"] in {q["slug"] for q in projects}:
            raise SystemExit("error: duplicate project slug %r" % proj["slug"])
        if proj.get("category", "Utilities") not in categories:
            raise SystemExit("error: project %r has unknown category %r (not in site.yml categories)"
                             % (proj["slug"], proj.get("category")))
        projects.append(proj)

    snapshot = snapshot or {}
    for p in projects:
        data = snapshot.get(p["repo"]) or snapshot.get(p["slug"]) or {}
        (out / "projects" / ("%s.html" % p["slug"])).write_text(
            project_page(p, data, site), encoding="utf-8")

    (out / "index.html").write_text(index_html(projects, snapshot, site, categories), encoding="utf-8")
    (out / "about.html").write_text(about_html(site), encoding="utf-8")
    (out / "contact.html").write_text(contact_html(site), encoding="utf-8")
    (out / "style.css").write_text(load_template("style.css"), encoding="utf-8")
    return sorted(str(f.relative_to(out)) for f in out.rglob("*") if f.is_file())


def load_snapshot(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="DraftByte showcase site generator")
    ap.add_argument("--site", default=str(SITE_DIR / "site.yml"))
    ap.add_argument("--snapshot", help="path to a JSON snapshot (offline mode)")
    ap.add_argument("--fetch", action="store_true",
                    help="fetch fresh data from the GitHub API (GITHUB_TOKEN honored)")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args(argv)

    site = parse_site_yaml(Path(args.site).read_text(encoding="utf-8"))
    slugs = [p["repo"] for p in site.get("projects", []) if p.get("repo")]

    if args.fetch and args.snapshot:
        ap.error("--fetch and --snapshot are mutually exclusive")
    if args.fetch:
        snapshot = fetch_snapshot(slugs)
    else:
        snapshot = load_snapshot(args.snapshot or str(SITE_DIR / "data" / "snapshot.json"))
        # offline hygiene: only keep slugs referenced by site.yml
        snapshot = {k: v for k, v in snapshot.items() if k in slugs or k in
                    {p.get("slug") for p in site.get("projects", [])}}

    files = build(site, snapshot, args.out)
    print("wrote %d files to %s" % (len(files), args.out))
    for f in files:
        print("  " + f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
