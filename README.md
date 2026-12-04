# draftby-website

DraftByte project showcase — a static site generated from a YAML config and
GitHub API data, deployed via GitHub Pages. AI drafts, honest human audit:
every listed project ships with a provenance record of what was drafted,
verified, and left unverified.

## Why this exists

DraftByte's public face must match the tools' philosophy: small, offline,
dependency-light, honest. Instead of hand-editing HTML (which drifts), the
site is regenerated from `site.yml` + GitHub API data, so release and repo
stats on the page can't silently rot.

## Architecture

```
site.yml            human-edited site content (site meta, categories, projects)
                    parsed by a deliberately narrow YAML reader (fixed shape:
                    scalars, lists, dicts, | and > blocks — no anchors/flow)
generate.py         stdlib-only generator
  --snapshot FILE   offline mode: merge committed fixture data/snapshot.json
  --fetch           live mode: call api.github.com for every repo in site.yml
templates/          base.html, style.css, enhance.js (design system + JS)
data/snapshot.json  committed GitHub-API fixture (offline mode / tests)
test_generate.py    16 stdlib unittest tests (generator, cards, filters)
docs/               GENERATED static site — what GitHub Pages actually serves
```

```
site.yml + data ──► generate.py ──► docs/ ──► GitHub Pages
                       ▲
        test_generate.py (offline, fixture-based)
```

## How it updates

- **Manual:** edit `site.yml` (add projects, categories), then
  `python3 generate.py --snapshot data/snapshot.json --out docs` and commit.
- **Automated:** `.github/workflows/regenerate.yml` runs daily at 04:20 UTC,
  fetches live data for every repo in `site.yml`, rebuilds `docs/`, and
  commits only if something changed. New releases therefore appear on the
  site without manual work. See WORKFLOW.md for required workflow
  permissions (`contents: write`).

## Running the tests

```sh
python3 -m unittest discover -v
```

Tests run fully offline against the committed snapshot fixture.

## Limitations

- The minimal YAML reader is intentional: `site.yml` must keep its fixed
  shape (no anchors, flow syntax, or arbitrary structures).
- `--fetch` needs network and hits the unauthenticated GitHub API rate limit
  (60 req/h); the committed snapshot is the fallback.
- `docs/` is a build artifact: it is committed only because GitHub Pages
  serves from the branch, never hand-edit it — regenerate instead.
- Project descriptions in `site.yml` are curated by hand; GitHub API data
  (stars, pushes, releases) is live but the prose is not auto-summarized.
