# Codex Runbook

This runbook is the handoff surface for Codex sessions working in Vault 966.

## Start Every Task

1. Read `AGENTS.md`.
2. Run `git status --short` and keep unrelated changes separate.
3. Treat this repository as source and `~/Library/Application Support/Vault966/app`
   as the deployed copy.
4. Preserve `.env`, database files, logs with user data, and credentials.

## Skills

Project skills live in `skills/` and are exposed to Codex through
`.agents/skills` symlinks. Use them when the task matches their description:

- `metadata-cleanup`: flagged movie metadata corrections.
- `poster-backdrop-audit`: artwork coverage and replacement review.
- `movie-import-review` or `csv-import-guard`: imports and CSV validation.
- `duplicate-resolution`: duplicate movie detection and merge planning.
- `database-health-check`: collection anomaly audits.
- `test-suite-runner`: full test execution summaries.
- `vault-security-audit`: security scan summaries.

For contributor-facing examples and expected outputs, see
[Codex Skill Examples](codex-skill-examples.md).

## Verification Commands

Use these Make targets instead of assembling ad hoc command sequences:

```bash
make codex.status
make codex.check
make codex.full
make codex.live
```

- `codex.status` prints git state, Codex skill links, and service status.
- `codex.check` runs the default quick verification suite (no client generation).
- `codex.full` runs Python/JS lint and tests plus the CI OpenAPI/generated-client
  drift check using the same Python interpreter and an in-memory SQLite
  configuration. A generated-file difference fails the full check.
- `codex.live` restarts the deployed macOS service and checks live HTTP routes,
  including security headers on representative HTML and JSON responses; use it
  only for an authorized live-service change.

Run focused tests while iterating, then use the narrowest target that proves the
changed behavior. For shared application changes, finish with `make codex.live`.

## Live Service Contract

The iPad uses the deployed app under
`~/Library/Application Support/Vault966/app`, not the repository checkout.
After Python, template, CSS, JavaScript, config, or dependency changes:

1. Use the authorized release activation workflow in the
   [macOS release runbook](macos-release-runbook.md), or for legacy deployments
   only, `scripts/vault_service.sh restart` or `make codex.live`.
2. Verify the affected route or asset through `http://127.0.0.1:8000`.
3. Do not edit the deployed app directly unless recovering the service.

After activation, run these read-only probes against the loopback service. They
do not start or restart any service, read login credentials, or follow redirects:

```bash
scripts/vault_service.sh verify /readyz 200 application/json
scripts/vault_service.sh verify /health 200 application/json --security-headers
scripts/vault_service.sh verify /login 200 text/html --security-headers

# Verify an affected static file from the reviewed release, not the old live copy.
digest="$(shasum -a 256 static/css/base.css | awk '{print $1}')"
scripts/vault_service.sh verify /static/css/base.css 200 text/css --sha256 "$digest"

# An authenticated deployment normally redirects a signed-out library request.
scripts/vault_service.sh verify /ui/movies 302 none /login --security-headers
```

Use the command separately for each affected route or asset; it requires the
exact initial HTTP status, MIME type (without charset; use `none` for an absent
Content-Type), and Location for a redirect. Set Location to the expected
signed-out/pre-setup destination for the deployment. Use only safe, read-only
paths, never a URL containing a token or credentials. A redirect check proves
the sign-in gate, not the authenticated movie view; verify the latter separately.

`--security-headers` checks the app's current CSP and key browser protection
headers on the requested response; deliberate policy changes must update the
check. Rendered movie and Health HTML documents have the exact approved artwork
image-origin allowlist; JSON, login, and signed-out redirects keep the baseline
policy. The verifier selects the expected CSP by route and response type, not
by accepting either policy. HSTS is an HTTPS-only contract, not checked by
this direct HTTP probe.
`--sha256` detects stale content even when status and MIME are correct. For a
static asset, use the hash of the expected artifact bytes; do not derive the
expected digest by hashing the live response or an unreviewed checkout.
Either option may be used independently or together. Failure is nonzero and
identifies the failing route and contract; the command never prints body bytes,
cookies, or authorization headers.

## Noisy Artifacts

Ignore generated caches and local runtime artifacts. If duplicate Finder-style
files appear, such as `name 2.js` or `test_name 2.py`, confirm they are not
intentional before deleting them. Do not remove unrelated files from a dirty
worktree without explicit user approval.
