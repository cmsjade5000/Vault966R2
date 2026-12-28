#!/usr/bin/env python3
"""Run a disposable, synthetic-only Vault UI from a public Git checkout."""

from __future__ import annotations

import argparse
import csv
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = "data/samples/vault966_demo_legacy.csv"
RUNTIME_PATHS = ("api", "core", "templates", "static", "scripts", SAMPLE)
DEFAULT_PORT = 8765


def demo_port(text: str) -> int:
    try:
        port = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if port == 8000 or not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError(
            "choose a port from 1024 to 65535 other than Vault's live port 8000"
        )
    return port


def demo_environment(workspace: Path) -> dict[str, str]:
    """Allow only known, synthetic settings. Never load the caller's .env."""
    home = workspace / "home"
    scratch = workspace / "tmp"
    home.mkdir(mode=0o700)
    scratch.mkdir(mode=0o700)
    return {
        "PATH": os.defpath,
        "HOME": str(home),
        "TMPDIR": str(scratch),
        "TEMP": str(scratch),
        "TMP": str(scratch),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "DATABASE_URL": f"sqlite:///{workspace / 'demo.sqlite3'}",
        "DISABLE_AUTH": "true",
        "APP_NAME": "Vault 966 Synthetic Demo",
        "LOG_STYLE": "console",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def safe_archive_path(name: str) -> bool:
    path = Path(name)
    suffix = path.suffix.lower()
    return (
        not path.is_absolute()
        and not any(part.startswith(".") or part == ".." for part in path.parts)
        and suffix not in {".db", ".sqlite", ".sqlite3", ".log", ".env", ".key", ".pem"}
        and not any(
            part.lower().endswith((".db-wal", ".db-shm", ".db-journal")) for part in path.parts
        )
        and (suffix != ".csv" or name == SAMPLE)
    )


def stage_runtime(app_root: Path, environment: dict[str, str]) -> None:
    """Extract committed runtime files only, never a live database or local .env."""

    def run_git(*arguments: str) -> bytes:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), *arguments],
            env=environment,
            cwd=app_root,
        )

    # Validate Git's tree metadata first. Do not even archive a tracked
    # credential/database or symbolic link accidentally included in a runtime path.
    entries = run_git("ls-tree", "-r", "-z", "HEAD", "--", *RUNTIME_PATHS)
    for entry in entries.decode("utf-8").split("\0"):
        if not entry:
            continue
        metadata, name = entry.split("\t", 1)
        mode, kind, _ = metadata.split()
        if mode not in {"100644", "100755"} or kind != "blob" or not safe_archive_path(name):
            raise RuntimeError(f"Unexpected runtime tree entry: {name}")

    archive = run_git("archive", "--format=tar", "HEAD", *RUNTIME_PATHS)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
        for member in source.getmembers():
            if not (member.isdir() or member.isfile()) or not safe_archive_path(member.name):
                raise RuntimeError(f"Unexpected runtime archive entry: {member.name}")
        source.extractall(app_root, filter="data")


def seed_demo(app_root: Path) -> int:
    # Imports occur only after staging and replacing the process environment.
    # The app's absolute paths and Path.home() now point into the temporary tree.
    import api.models  # noqa: F401
    from api.db import SessionLocal, bootstrap_sqlite_schema, engine
    from api.models.movie import Genre, Movie
    from api.models.movie_review import MovieReviewCheck
    from api.models.person import Person, Role, RoleType
    from api.services.movie_flags import set_movie_flag
    from api.services.movie_review import detect_review_issues
    from api.services.profiles import get_profiles
    from api.services.source_sync import create_draft_snapshot, reconcile_snapshot

    expected_db = app_root.parent / "demo.sqlite3"
    if (
        engine.url.get_backend_name() != "sqlite"
        or engine.url.database is None
        or Path(engine.url.database) != expected_db
        or expected_db.exists()
        or expected_db.is_symlink()
    ):
        raise RuntimeError("Demo requires its own new disposable SQLite database")
    # Create the database through the same bootstrap path as a local install.
    bootstrap_sqlite_schema()
    with (app_root / SAMPLE).open(encoding="utf-8", newline="") as sample:
        rows = list(csv.DictReader(sample))
    # Explicitly bind this demo to the known sample rather than accept a
    # collection path, user uploads, provider identifiers or artwork URLs.
    if [row["vault_id"] for row in rows] != [f"VDEMO{i:03d}" for i in range(1, 6)]:
        raise RuntimeError("Unexpected synthetic sample rows")

    with SessionLocal() as db:
        profiles = get_profiles(db)
        admin_id = profiles[0].id
        genres: dict[str, Genre] = {}
        people: dict[str, Person] = {}
        movies: dict[str, Movie] = {}
        for index, row in enumerate(rows):
            movie = Movie(
                id=index + 1,
                vault_id=row["vault_id"],
                title=row["title"],
                year=int(row["release_year"]),
                runtime=int(row["runtime_min"]),
                certificate=row["certificate"],
                plot=row["plot_summary"],
                imdb_rating=float(row["imdb_rating"]),
                rt_score=int(row["rt_percent"]),
                keywords=row["keywords"].split(";"),
                original_language="en",
                owned_4k=index % 2 == 0,
                collection=row["franchise"] or None,
            )
            for name in row["genres"].split(";"):
                if name not in genres:
                    genres[name] = Genre(name=name)
                movie.genres.append(genres[name])
            role_names = [(row["director"], RoleType.DIRECTOR)]
            role_names.extend((name, RoleType.ACTOR) for name in row["top_3_actors"].split(";"))
            for order, (name, role_type) in enumerate(role_names):
                if name not in people:
                    people[name] = Person(name=name)
                movie.roles.append(
                    Role(person=people[name], role_type=role_type, billing_order=order)
                )
            db.add(movie)
            movies[row["vault_id"]] = movie
        db.flush()

        # Two titles remain available for discovery without pretending the
        # fictional sample IDs identify real films. An intentional review
        # acknowledgment records that external IDs are unavailable in this demo.
        for vault_id in ("VDEMO001", "VDEMO002"):
            movie = movies[vault_id]
            for issue in detect_review_issues(movie):
                if issue.issue_type == "missing_external_ids":
                    db.add(
                        MovieReviewCheck(
                            movie_id=movie.id,
                            issue_type=issue.issue_type,
                            issue_fingerprint=issue.fingerprint,
                            decision="looks_right",
                            checked_by_profile_id=admin_id,
                        )
                    )
        set_movie_flag(
            db,
            movies["VDEMO005"],
            reason="Human review",
            notes="Synthetic example: the legacy sample reuses an external identifier.",
            reported_by_profile_id=admin_id,
        )
        db.commit()

        # Exercise the real local Source Sync workflow with invented ownership
        # rows: changed runtime, ambiguous title, exact match, source-only title.
        # Never attach the deliberately colliding sample's provider IDs.
        source_text = io.StringIO(newline="")
        writer = csv.writer(source_text)
        writer.writerow(
            ["Title", "Time", "Director", "Year", "Genre", "Content Rating", "Release Date", "HD"]
        )
        writer.writerows(
            [
                ["Neon Harbor", 117, "Mara Chen", 2024, "Mystery", "PG-13", "", "HD"],
                ["The Last Lantern", 98, "Julian Reed", 2021, "Adventure", "PG", "", "HD"],
                ["Sample Moon", 105, "Anika Bell", "", "Drama", "PG-13", "", "HD"],
                ["Paper Comet", 89, "Noah Kim", 2022, "Comedy", "G", "", "HD"],
                ["Clockwork River", 96, "Demo Director", 2023, "Adventure", "PG", "", "HD"],
            ]
        )
        snapshot = create_draft_snapshot(
            db,
            filename="synthetic-demo-collection.csv",
            content=source_text.getvalue().encode(),
            profile_id=admin_id,
        )
        reconcile_snapshot(db, snapshot)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=demo_port, default=DEFAULT_PORT)
    args = parser.parse_args()

    if os.name != "posix":
        parser.error("Run the demo in a macOS or Linux shell (WSL works on Windows).")
    if not sys.flags.isolated:
        parser.error("Use Python isolated mode: python -I scripts/run_demo.py")
    if not (ROOT / ".git").exists():
        parser.error("Run the demo from a public Git checkout, not a deployed application.")
    # Do not honor a caller-provided TMPDIR and never offer a database/output path.
    # /tmp is intentionally independent from the repo and live app-support root.
    if ROOT.is_relative_to((Path.home() / "Library/Application Support/Vault966").resolve()):
        parser.error("Run the demo from a public Git checkout outside Vault app support.")

    with tempfile.TemporaryDirectory(prefix="vault966-demo-", dir="/tmp") as directory:
        workspace = Path(directory).resolve()
        app_root = workspace / "app"
        app_root.mkdir(mode=0o700)
        environment = demo_environment(workspace)
        stage_runtime(app_root, environment)
        os.environ.clear()
        os.environ.update(environment)
        os.chdir(app_root)
        sys.path.insert(0, str(app_root))

        try:
            # Avoid bytecode writes to the caller's checkout or imported code.
            sys.dont_write_bytecode = True
            count = seed_demo(app_root)
            from api.main import app
            from starlette.middleware.trustedhost import TrustedHostMiddleware
            import uvicorn

            app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
            base = f"http://127.0.0.1:{args.port}"
            print(
                f"Seeded {count} fictional movies in a disposable database.\n"
                f"Database: {workspace / 'demo.sqlite3'}\n"
                "No real data, provider credentials or live service are used.\n"
                "Use a separate/private browser window for the local demo:\n"
                f"  Library:      {base}/ui/movies\n"
                f"  Vault Health: {base}/ui/movies/health\n"
                f"  Review flags: {base}/ui/movies/health?view=flags#review-workbench\n"
                f"  Review matches: {base}/ui/movies/health?view=ambiguous#review-workbench\n"
                f"  Pick a movie: {base}/ui/match\n"
                "Ctrl+C stops the server and removes the disposable demo.",
                flush=True,
            )
            uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
        finally:
            # The cwd must be outside the staged copy before tempdir cleanup.
            os.chdir(workspace.parent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
