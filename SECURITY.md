# Security Policy

Vault 966 is a self-hosted application that may run near private media metadata,
local credentials, and personal usage logs. Treat private runtime data as out of
scope for source control and public discussion.

First-run setup does not require an existing login session, but it is restricted to
the local machine. Connect directly over loopback (`127.0.0.1`, `localhost`, or
`::1`); remote clients, non-loopback hostnames, and requests carrying forwarding
headers are rejected. Both the claim and owner setup POSTs require the browser's
matching `Origin`; a missing or different origin is rejected.

The owner must personally authorize initial setup from an interactive local
Terminal. After the intended private SQLite database has been initialized and any
required migration or archival has been separately approved, use the project's
Python environment and replace the placeholder with your intended database path:

```sh
python scripts/vault_setup_claim.py --database "/path/to/private-database.sqlite"
```

The command requires an existing regular database file (not a symlink), owned by
the current user with no group or other access. It
prompts for the owner name and a new 20–128 character one-time code, which is
entered privately, not passed as a command-line argument. Do not reuse the Vault
password for the code.

On the same machine, open `http://127.0.0.1:8000/setup/claim` (or the configured
local port), enter the code, and complete the owner-password form in the same
browser. The claim expires after ten minutes and binds once to that browser. The
owner creation consumes it atomically. After the first successful setup, a grant
cannot be issued or used to replace the owner credentials. Never share a claim
code, owner password, or private database path in public reports.

## API documentation access

The default `VAULT_API_DOCS_POLICY=local` restricts `/docs`, `/redoc`,
`/openapi.json` and all documentation assets to a direct loopback client and
loopback Host. Forwarded/proxy headers, remote peers and nonloopback hosts are
not accepted. This check also applies when authentication is disabled and
before CORS can handle a documentation request. The explicit `public` mode
makes those documentation surfaces public; it does not change authentication
or authorization for API data routes. Health, liveness and readiness remain
separately public as documented in the README. OpenAPI generation from source
does not require an HTTP documentation request.

Documentation uses reviewed local Swagger UI/ReDoc bundles and no external CDN
resources or persisted credentials. The docs pages restrict images, frames and
network resources to avoid external requests. ReDoc alone requires dynamic
inline style *elements* for its UI; that allowance is scoped to its HTML
response, while script CSP, style attributes and the rest of Vault's CSP stay
strict. No external worker permission is added. See
[asset provenance and notices](api/assets/api_docs/README.md) for the exact
versions, SHA-256 digests and single documented offline attribution-image
replacement.

## Supported Versions

Security fixes are accepted for the current `public-main` branch. If release
branches are introduced later, this policy should be updated with explicit support
windows.

## Reporting a Vulnerability

Preferred reporting path: GitHub private vulnerability reporting, available from
the repository's Security tab. Please avoid opening public issues that include
exploit details, credentials, private logs, database rows, or other sensitive
data. If the private reporting flow is unavailable, open a minimal public issue
asking for a maintainer contact path, or contact the repository owner through
GitHub.

Include:

- A concise description of the affected behavior.
- Steps to reproduce using synthetic data.
- Impact and affected route, command, or file when known.
- Suggested remediation if available.

Do not include:

- `.env` values, API keys, session tokens, or passwords.
- Local database contents, backups, or private movie exports.
- Logs containing request bodies, profile names, personal identifiers, or local
  network details.

## Security Review Focus

Reviewers should pay special attention to:

- Authentication and authorization on every route.
- Strict input validation and length limits.
- User-controlled data rendered into HTML or JavaScript.
- SQL construction and ORM filtering.
- Open redirects and unsafe URL handling.
- Security headers, content type handling, and CSP compatibility.
- Logging behavior that could expose private data.

## Codex Security Fit

Vault 966 is a good candidate for deeper security review because it combines a
self-hosted authenticated UI, local runtime data, external metadata providers,
OpenAI-compatible embedding calls, generated API clients, import files, and a
macOS service deployment path. Security review should prioritize narrow,
reviewable fixes and avoid bulk data changes unless a maintainer explicitly
approves them.
