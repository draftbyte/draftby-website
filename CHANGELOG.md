# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
