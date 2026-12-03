# DraftByte showcase website — workflow

## Layout of this repository

```
generate.py        generator (Python stdlib only)
site.yml           site content: site meta, fixed categories, projects
templates/         base.html, style.css, enhance.js (design system + JS)
data/snapshot.json committed GitHub-API fixture (offline mode)
test_generate.py   unit tests (stdlib unittest)
docs/              GENERATED static site — GitHub Pages serves /docs
```

## Regenerating the site locally

```sh
python3 generate.py --snapshot data/snapshot.json --out docs
python3 -m unittest test_generate.py -v
```

Commit `docs/` after every regeneration — the deployed site is whatever is
committed under `docs/`, never the working tree.

## Scheduled regeneration (GitHub Actions)

`.github/workflows/regenerate.yml` runs daily at 04:20 UTC: it fetches live
data for every repo listed in `site.yml` via `generate.py --fetch`, rebuilds
`docs/`, and commits if anything changed. New releases therefore appear on the
site automatically.

Required settings (repo → Settings → Actions → General → Workflow permissions):
**Read and write permissions** — the workflow needs `contents: write` to push
the regenerated `docs/` commit. The workflow YAML also declares
`permissions: contents: write` explicitly.

Secrets: `GITHUB_TOKEN` is provided automatically by Actions (no manual
secret needed); the generator only adds it as a Bearer header, never logs it.

## Adding a project

1. Add an entry to `projects:` in `site.yml` (copy the dbcheck shape; the
   `repo` field must match the GitHub slug).
2. Add its category if new, to the fixed `categories:` list.
3. Run `python3 generate.py --snapshot data/snapshot.json --out docs` and
   commit — or let the nightly Actions run pick it up via `--fetch`.
