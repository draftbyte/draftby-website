# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Live command-center hero widget: the hero embeds a status panel that
  fetches `command-center/data/state.json` at view time (repo count,
  latest release, sync age) and degrades gracefully to honest build-time
  static values when the fetch fails or JS is off.
- "The Lab" section: experiments and work-in-progress listed explicitly as
  NOT shipped, visually distinct (dashed borders) from shipped tools.
- Per-project Quickstart section rendered from each repository's README
  first section: fetched via the GitHub API during `--fetch`, cached in
  `docs/cache/readmes.json` (committed), reused by offline builds, with a
  graceful fallback to the existing install block when no README exists.
- Working mobile navigation: hamburger toggle at ≤640px (aria-expanded,
  Escape closes, links close the menu, ≥44px tap targets) — replaces the
  previous always-visible-crowded nav instead of hiding links.
- Scroll reveal via IntersectionObserver with a full
  `prefers-reduced-motion` kill-switch and a no-JS-safe default (content
  visible without JS).
- Press-down brutalist card interaction: cards sink into their hard shadow
  on hover/focus/active (deliberately not magnetic/lift).
- Unit tests grown to 27: lab rendering, README extraction/escaping/caching,
  hero widget fallback, mobile nav markup/CSS.

### Changed

- Card hover behavior changed from lift-out to press-down (intentional).
- Tests updated for the `card reveal` markup.

### Added

- Static showcase generator (`generate.py`, Python stdlib only): reads
  `site.yml`, merges GitHub API data from a committed snapshot or a live
  fetch, and writes the site into `docs/` (GitHub Pages).
- Project cards and category filter for the fixed category set
  (CLI Tools, Web Templates, Utilities).
- Nightly GitHub Actions workflow (04:20 UTC) that regenerates `docs/` from
  live GitHub API data and commits when it changes.
- Neo-brutalist restyle of the showcase (portfolio-reference design system).
- Unit tests (16, stdlib `unittest`), with card/filter expectations made
  data-driven.
