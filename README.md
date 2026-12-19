# capturethesun

Static redesign of capturethesun.com (Solar Living, Inc.).

`python build.py` turns the crawl of the old site in `_mirror/` into `site/`.
Preview locally: `python -m http.server -d site 8765`.

Pushing to `main` publishes a preview to GitHub Pages (built with `DEMO_PREFIX`:
prefixed links, noindex, contact form disconnected).
