# Demo Data

Vault 966 needs public examples that exercise maintenance workflows without
exposing the live collection. Files under `data/samples/` are synthetic and safe
to use in docs, screenshots, tests, and issue reproduction.

## Run the interactive demo

From a clean public Git checkout on macOS or Linux (Windows contributors can
use WSL), use Python 3.12 and the normal developer dependencies:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -I scripts/run_demo.py
```

If you already set up the development environment, only the last command is
needed. On macOS arm64 you can use the tested hash lock
(`-r requirements-dev.lock --require-hashes`) instead.

The demo command seeds the five fictional movies from the legacy sample below
into a new temporary SQLite database, starts the local app without login on
**127.0.0.1:8765 (loopback only)**, and prints the location of the isolated database
plus links to open in a separate/private browser window:

- [Library](http://127.0.0.1:8765/ui/movies) — browse and filter the five
  fictional titles, including both `Sample Moon` release years.
- [Vault Health](http://127.0.0.1:8765/ui/movies/health) — review synthetic
  metadata and missing artwork.
- [Review flags](http://127.0.0.1:8765/ui/movies/health?view=flags#review-workbench)
  — try resolving `Paper Comet`'s explicit example flag.
- [Source differences](http://127.0.0.1:8765/ui/movies/health?view=differences#review-workbench)
  — the fictional source lists a different runtime for `Neon Harbor`.
- [Ambiguous matches](http://127.0.0.1:8765/ui/movies/health?view=ambiguous#review-workbench)
  — choose between the two `Sample Moon` entries.
- [New movies](http://127.0.0.1:8765/ui/movies/health?view=new#review-workbench)
  — `Clockwork River` exists only in the fabricated source snapshot.
- [Pick a movie](http://127.0.0.1:8765/ui/match) — explore the local recommendation
  flow; `The Last Lantern` remains a trusted example for the demo.

External provider identifiers, artwork URLs, API credentials and real profile
data are deliberately omitted. Scores and ownership fields are fictional, and
some missing-ID reviews are pre-acknowledged solely to exercise browsing and
recommendations. Provider search and trailer workflows have no configured
credentials in this demo.

The launcher stages the current **committed** runtime files into a newly created
private temporary tree, with a synthetic home directory and explicit fresh
database URL. It rejects symbolic links and sensitive file types in the runtime
archive, does not import your working-tree `.env` or inherited provider
settings, does not use the repository `vault.db` or macOS live app-support
database, and does not expose the unauthenticated demo on your LAN. Do not use
real collection uploads or a network tunnel with this auth-free demo. Use a
separate/private browser window so the demo's cookies remain separate from
those of any existing Vault installation.

Ctrl+C stops the demo and removes its disposable tree. Each invocation creates
a new seed; edits are not persisted. If you need a different unused local port,
pass `--port 8766` and use the printed URLs; the launcher rejects Vault's usual
live port (8000) and doesn't accept a user-specified database path.

## Legacy Import Sample

`data/samples/vault966_demo_legacy.csv` is a fictional 21-column legacy import
file. It follows the same header expected by `scripts/prepare_legacy_vault_csv.py`
and intentionally includes review cases:

- `Sample Moon` appears with two release years to exercise title/year review.
- `Paper Comet` reuses an IMDb-style ID to exercise duplicate identifier review.
- Poster URLs are blank so artwork audit workflows can demonstrate missing art
  without referencing real collection assets.

Generate staged output and a JSON review report outside the source tree:

```bash
.venv/bin/python scripts/prepare_legacy_vault_csv.py \
  --input data/samples/vault966_demo_legacy.csv \
  --output /tmp/vault966_demo_legacy.staged.csv \
  --report /tmp/vault966_demo_legacy.review.json
```

Expected result:

```text
Staged 5 rows; review issues: 2
```

Use this sample for contributor onboarding, screenshots, issue reproduction, and
Codex workflow examples. Do not replace it with rows from the private database or
with exports from the live service.

## Demo Screenshots

Public-safe screenshots live under `reports/demo-screenshots/`. They were
captured from the real UI with a temporary SQLite database seeded only with
fictional titles such as `Sample Moon`, `Paper Comet`, `Neon Orchard`, and
`Velvet Satellite`.

The screenshot set covers:

- Library browsing in grid view.
- The Vault Health review workbench with a synthetic metadata flag.
- A Flic-ranked list filtered to a synthetic watch-night scenario.

Do not regenerate these screenshots from the live database, private collection
exports, real profile names, local paths, or logs.
