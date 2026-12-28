# Offline API documentation assets

The Swagger UI and ReDoc browser distributions are intentionally vendored so a
self-hosted instance never needs a CDN, external fonts, validator, or npm at runtime.
The package versions, upstream repository/registry URLs, published archive
SHA-512 integrity values, original archive filenames and file SHA-256 digests
are recorded in `provenance.json`. The archives are from the official upstream
npm registry. Verify registry integrity, package metadata and redistribution
terms before updating; do not run installation scripts to extract these assets.

- Swagger UI dist 5.36.0 (Apache-2.0), selected bundle, CSS, favicon, LICENSE,
  NOTICE and bundled notices copied byte-for-byte.
- ReDoc 2.5.4 (MIT), selected standalone bundle and LICENSE/bundled notices.
  The bundle has exactly one documented replacement relative to the upstream
  bytes: its hardcoded external attribution image URL becomes a transparent
  data GIF. The visible "API docs by Redocly" attribution text and link are
  retained. The manifest records both SHA-256 values and the exact replacement.
  No other vendor code is changed.
- The small initialization scripts and ReDoc stylesheet in this directory are
  Vault-owned, not upstream vendor files. They do not use an external schema
  URL, validator or persisted authorization. ReDoc's blob-worker search is
  disabled rather than relaxing worker CSP; the operation sidebar and native
  browser Find remain available.

Source maps and unused package files are intentionally omitted. Keep the
version-pinned assets, provenance and licenses coherent with the regression
tests. A vendor upgrade is a manually reviewed dependency update, not a
runtime download or npm install.
