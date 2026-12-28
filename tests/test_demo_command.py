"""Test the documented command from a fresh clone, not a real Vault service."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.request import ProxyHandler, Request, build_opener
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/run_demo.py"


def run_demo(*args: str, isolated: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *(["-I"] if isolated else []), str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=5,
    )


@pytest.mark.parametrize(
    "args", [("--port", "8000"), ("--port", "0"), ("--database", "/tmp/unsafe.sqlite3")]
)
def test_demo_refuses_live_port_and_caller_database_target(args: tuple[str, ...]) -> None:
    result = run_demo(*args)
    assert result.returncode == 2
    assert "Seeded" not in result.stdout


def test_demo_requires_isolated_python() -> None:
    result = run_demo(isolated=False)
    assert result.returncode == 2
    assert "isolated mode" in result.stderr


@pytest.mark.skipif(os.name != "posix", reason="Demo supports POSIX shells")
def test_public_demo_command_seeds_and_serves_only_disposable_data(tmp_path: Path) -> None:
    checkout = tmp_path / "fresh-public-clone"
    # Use Git objects from the tested checkout. Copy the launcher to also
    # exercise a contributor's uncommitted change to the launcher itself.
    subprocess.run(
        ["git", "clone", "--shared", str(ROOT), str(checkout)],
        check=True,
        capture_output=True,
        timeout=20,
    )
    script = checkout / "scripts/run_demo.py"
    shutil.copy2(SCRIPT, script)

    fake_home = tmp_path / "home"
    fake_support = fake_home / "Library/Application Support/Vault966/data"
    fake_support.mkdir(parents=True)
    sentinel = fake_support / "vault.db"
    sentinel.write_bytes(b"not-a-database: untouched sentinel")
    (checkout / "vault.db").symlink_to(sentinel)
    (checkout / ".env").write_text(
        f"DATABASE_URL=sqlite:///{sentinel}\nTMDB_API_KEY=untrusted-synthetic-key\nDISABLE_AUTH=false\n",
        encoding="utf-8",
    )
    fake_tmp = fake_home / "wrong-temp"
    fake_tmp.mkdir()
    environment = os.environ.copy()
    environment.update(
        HOME=str(fake_home),
        DATABASE_URL=f"sqlite:///{sentinel}",
        DISABLE_AUTH="false",
        TMDB_API_KEY="untrusted-synthetic-env",
        TMPDIR=str(fake_tmp),
    )

    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    opener = build_opener(ProxyHandler({}))

    def fetch(path: str) -> str:
        with opener.open(base + path, timeout=3) as response:
            assert response.status == 200
            return response.read().decode("utf-8")

    log = tmp_path / "demo.log"
    database = None
    with log.open("w") as output:
        demo = subprocess.Popen(
            [sys.executable, "-I", str(script), "--port", str(port)],
            cwd=checkout,
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                startup = log.read_text(encoding="utf-8")
                match = re.search(r"^Database: (.+)$", startup, re.MULTILINE)
                if match:
                    database = Path(match.group(1))
                if demo.poll() is not None:
                    pytest.fail("Demo exited before readiness:\n" + startup)
                if database is not None:
                    try:
                        if '"status":"ready"' in fetch("/readyz"):
                            break
                    except OSError:
                        pass
                time.sleep(0.1)
            else:
                pytest.fail("Demo did not become ready:\n" + log.read_text())

            assert database is not None
            workspace = database.parent
            assert workspace.parent == Path("/tmp").resolve()
            assert workspace.name.startswith("vault966-demo-")
            assert database.name == "demo.sqlite3"
            assert database.is_file() and not database.is_symlink()
            assert not (workspace / "app/.env").exists()
            assert not (workspace / "app/vault.db").exists()
            assert "untrusted-synthetic" not in log.read_text(encoding="utf-8")

            with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
                assert connection.execute(
                    "SELECT vault_id, imdb_id, tmdb_id FROM movies ORDER BY vault_id"
                ).fetchall() == [(f"VDEMO{i:03d}", None, None) for i in range(1, 6)]
                assert connection.execute("SELECT count(*) FROM movie_flags").fetchone() == (1,)
                assert connection.execute("SELECT count(*) FROM source_snapshots").fetchone() == (
                    1,
                )
                assert connection.execute(
                    "SELECT count(*) FROM profile_credentials"
                ).fetchone() == (0,)

            library = fetch("/ui/movies")
            for title in ("Neon Harbor", "The Last Lantern", "Sample Moon", "Paper Comet"):
                assert title in library
            assert "Vault Health" in fetch("/ui/movies/health")
            assert "Paper Comet" in fetch("/ui/movies/health?view=flags")
            assert "Sample Moon" in fetch("/ui/movies/health?view=ambiguous")
            assert "Clockwork River" in fetch("/ui/movies/health?view=new")
            assert "Neon Harbor" in fetch("/ui/movies/health?view=differences")
            assert "The Last Lantern" in fetch("/ui/match?show=1")

            # The auth-free demo is loopback only and rejects arbitrary hosts.
            with pytest.raises(HTTPError) as unexpected_host:
                opener.open(
                    Request(base + "/health", headers={"Host": "elsewhere.invalid"}), timeout=3
                )
            assert unexpected_host.value.code == 400

            # Exercise one actual review mutation to prove the browser demo is
            # interactive and its writes are in the disposable database.
            resolve = Request(
                base + "/ui/movies/health/review/flags/5/resolve",
                data=b"",
                headers={"Origin": base},
                method="POST",
            )
            with opener.open(resolve, timeout=3) as response:
                assert response.status == 200
            with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
                assert connection.execute("SELECT count(*) FROM movie_flags").fetchone() == (0,)
        finally:
            if demo.poll() is None:
                demo.send_signal(signal.SIGINT)
                try:
                    demo.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    demo.kill()
                    demo.wait(timeout=3)
            assert demo.poll() is not None
    assert database is not None and not database.parent.exists()
    assert sentinel.read_bytes() == b"not-a-database: untouched sentinel"
    assert (checkout / "vault.db").is_symlink()
    assert (checkout / "vault.db").resolve() == sentinel
    assert list(fake_tmp.iterdir()) == []
    assert list(fake_support.iterdir()) == [sentinel]


@pytest.mark.parametrize(
    "path", ["api/.env", "scripts/accidental.sqlite3", "static/unsafe-link.png"]
)
def test_demo_rejects_sensitive_or_linked_tracked_runtime_entry(tmp_path: Path, path: str) -> None:
    checkout = tmp_path / "fresh-public-clone"
    subprocess.run(
        ["git", "clone", "--shared", str(ROOT), str(checkout)],
        check=True,
        capture_output=True,
        timeout=20,
    )
    script = checkout / "scripts/run_demo.py"
    shutil.copy2(SCRIPT, script)
    sentinel = tmp_path / "sentinel"
    sentinel.write_text("synthetic sentinel must not be read or modified", encoding="utf-8")
    candidate = checkout / path
    if path.endswith("-link.png"):
        candidate.symlink_to(sentinel)
    else:
        candidate.write_text("synthetic tracked marker", encoding="utf-8")

    subprocess.run(
        ["git", "-C", str(checkout), "add", "-f", path],
        check=True,
        capture_output=True,
        timeout=5,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(checkout),
            "-c",
            "user.name=Synthetic Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "Synthetic unsafe fixture",
        ],
        check=True,
        capture_output=True,
        timeout=10,
    )
    result = subprocess.run(
        [sys.executable, "-I", str(script)],
        cwd=checkout,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert "Unexpected runtime tree entry" in result.stderr
    assert path in result.stderr
    assert "Seeded" not in result.stdout
    assert "synthetic tracked marker" not in result.stderr
    assert "synthetic sentinel must not be read or modified" not in result.stderr
    assert sentinel.read_text(encoding="utf-8") == "synthetic sentinel must not be read or modified"
