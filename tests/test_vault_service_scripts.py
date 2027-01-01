import hashlib
import os
import shlex
import shutil
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from api.config import settings

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "scripts" / "vault_runtime.sh"
SERVICE = ROOT / "scripts" / "vault_service.sh"
WATCHDOG = ROOT / "scripts" / "vault_watchdog.sh"
CODEX_CHECK = ROOT / "scripts" / "codex_check.sh"


def write_executable(path: Path, contents: str) -> None:
    path.write_text(textwrap.dedent(contents))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def runtime_env(tmp_path: Path, python_script: str, curl_exit: int) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    python = bin_dir / "python"
    write_executable(python, python_script)
    write_executable(
        bin_dir / "curl",
        f"""\
        #!/usr/bin/env bash
        exit {curl_exit}
        """,
    )

    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "PYTHON": str(python),
            "STARTUP_GRACE": "0",
            "HEALTH_INTERVAL": "0.05",
            "HEALTH_FAILURE_LIMIT": "1",
            "SHUTDOWN_GRACE": "1",
            "SUPERVISOR_INTERVAL": "0.05",
        }
    )
    return env


def _curl_headers(
    status: str,
    content_type: str | None = None,
    location: str | None = None,
    extra_headers: tuple[tuple[str, str], ...] = (),
) -> str:
    lines = [f"HTTP/1.1 {status} Test"]
    if content_type:
        lines.append(f"Content-Type: {content_type}")
    if location:
        lines.append(f"Location: {location}")
    lines.extend(f"{name}: {value}" for name, value in extra_headers)
    return "\\r\\n".join(lines) + "\\r\\n\\r\\n"


def verify_env(
    tmp_path: Path,
    *,
    status: str,
    content_type: str | None = None,
    location: str | None = None,
    followed_status: str | None = None,
    followed_content_type: str | None = None,
    extra_headers: tuple[tuple[str, str], ...] = (),
    body_bytes: bytes = b"",
    curl_exit: int = 0,
    interim_headers: str = "",
) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "curl-calls"
    body_fixture = tmp_path / "fixture-body"
    body_fixture.write_bytes(body_bytes)
    initial_headers = interim_headers + _curl_headers(status, content_type, location, extra_headers)
    final_headers = _curl_headers(
        followed_status or status,
        followed_content_type if followed_status else content_type,
    )
    write_executable(
        bin_dir / "curl",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$@" > {shlex.quote(str(calls))}
        headers=""
        body=""
        follow=0
        while (( $# )); do
          case "$1" in
            --dump-header)
              headers="$2"
              shift 2
              ;;
            --output)
              body="$2"
              shift 2
              ;;
            --location)
              follow=1
              shift
              ;;
            *)
              shift
              ;;
          esac
        done
        cp {shlex.quote(str(body_fixture))} "$body"
        if (( follow )) && [[ -n {shlex.quote(followed_status or '')} ]]; then
          printf '%b' {shlex.quote(final_headers)} > "$headers"
          printf '%s' {shlex.quote(followed_status or '')}
        else
          printf '%b' {shlex.quote(initial_headers)} > "$headers"
          printf '%s' {shlex.quote(status)}
        fi
        exit {curl_exit}
        """,
    )

    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "PATH": f"{bin_dir}:{env['PATH']}",
            "TMPDIR": str(tmp_path),
        }
    )
    return env, calls


def test_verify_requires_an_explicit_response_contract(tmp_path: Path) -> None:
    env, calls = verify_env(tmp_path, status="200", content_type="application/json")

    result = subprocess.run(
        ["/bin/bash", str(SERVICE), "verify", "/health"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 2
    assert "verify <path> <status> <mime|none> [location]" in result.stderr
    assert not calls.exists()


def test_verify_rejects_an_initial_redirect_instead_of_following_it(
    tmp_path: Path,
) -> None:
    env, calls = verify_env(
        tmp_path,
        status="302",
        content_type="text/html; charset=utf-8",
        location="/login",
        followed_status="200",
        followed_content_type="application/json",
    )

    result = subprocess.run(
        [
            "/bin/bash",
            str(SERVICE),
            "verify",
            "/readyz",
            "200",
            "application/json",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 1
    assert "returned initial HTTP 302; expected 200" in result.stderr
    assert "--location" not in calls.read_text().splitlines()


def test_verify_requires_the_exact_response_mime(tmp_path: Path) -> None:
    env, _calls = verify_env(tmp_path, status="200", content_type="text/html; charset=utf-8")

    accepted = subprocess.run(
        ["/bin/bash", str(SERVICE), "verify", "/login", "200", "text/html"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    rejected = subprocess.run(
        [
            "/bin/bash",
            str(SERVICE),
            "verify",
            "/login",
            "200",
            "application/json",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert accepted.returncode == 0
    assert "initial HTTP 200 MIME text/html" in accepted.stdout
    assert rejected.returncode == 1
    assert "returned MIME text/html; expected application/json" in rejected.stderr


def test_verify_requires_the_exact_redirect_location(tmp_path: Path) -> None:
    env, _calls = verify_env(tmp_path, status="303", location="/login")

    accepted = subprocess.run(
        [
            "/bin/bash",
            str(SERVICE),
            "verify",
            "/logout",
            "303",
            "none",
            "/login",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    rejected = subprocess.run(
        [
            "/bin/bash",
            str(SERVICE),
            "verify",
            "/logout",
            "303",
            "none",
            "/setup",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert accepted.returncode == 0
    assert "Location: /login" in accepted.stdout
    assert rejected.returncode == 1
    assert "returned Location /login; expected /setup" in rejected.stderr


def run_verify(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", str(SERVICE), "verify", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )


# Feed the script the actual headers produced by the in-process test app, not
# a second handwritten approximation of its policy. No real service is used.
@pytest.mark.parametrize(
    ("path", "status", "mime"),
    [
        ("/health", "200", "application/json"),
        ("/login", "200", "text/html"),
        ("/ui/movies?q=Matrix", "200", "text/html"),
        ("/ui/movies/1", "200", "text/html"),
        ("/ui/discover", "200", "text/html"),
        ("/static/css/base.css", "200", "text/css"),
    ],
)
def test_verify_checks_security_headers_on_actual_app_contract(
    tmp_path: Path, client, path: str, status: str, mime: str
) -> None:
    response = client.get(path, follow_redirects=False)
    assert str(response.status_code) == status
    env, calls = verify_env(
        tmp_path,
        status=status,
        content_type=response.headers["content-type"],
        body_bytes=response.content,
        extra_headers=tuple(
            (name, value)
            for name, value in response.headers.multi_items()
            if name.lower() != "content-type"
        ),
    )
    options = ["--security-headers"]
    if mime == "text/css":
        options.extend(["--sha256", hashlib.sha256(response.content).hexdigest()])
    result = run_verify(env, path, status, mime, *options)
    assert result.returncode == 0, result.stderr
    assert "Security headers: verified" in result.stdout
    assert calls.read_text().splitlines()[0] == "--disable"
    assert "--noproxy" in calls.read_text().splitlines()
    assert "--globoff" in calls.read_text().splitlines()
    assert "--location" not in calls.read_text().splitlines()
    assert not list(tmp_path.glob("vault966-verify.*"))


@pytest.mark.parametrize(
    ("path", "status", "mime", "expected_location"),
    [
        ("/ui/movies", "302", "none", "/login"),
        ("/movies/", "401", "application/json", None),
    ],
)
def test_verify_checks_signed_out_routes(
    tmp_path: Path,
    client,
    monkeypatch,
    path: str,
    status: str,
    mime: str,
    expected_location: str | None,
) -> None:
    monkeypatch.setattr(settings, "disable_auth", False)
    monkeypatch.setattr(settings, "login_access_key", "synthetic-key")
    monkeypatch.setattr(settings, "login_passcode", "synthetic-passcode")
    response = client.get(path, follow_redirects=False)
    assert str(response.status_code) == status
    assert response.headers.get("location") == expected_location
    env, _ = verify_env(
        tmp_path,
        status=status,
        content_type=response.headers.get("content-type"),
        location=response.headers.get("location"),
        extra_headers=tuple(
            (name, value)
            for name, value in response.headers.multi_items()
            if name.lower() not in {"location", "content-type"}
        ),
    )
    args = [path, status, mime] + ([expected_location] if expected_location else [])
    result = run_verify(env, *args, "--security-headers")
    assert result.returncode == 0, result.stderr
    assert "Security headers: verified" in result.stdout


@pytest.mark.parametrize(
    "header",
    [
        "content-security-policy",
        "x-content-type-options",
        "x-frame-options",
        "referrer-policy",
        "permissions-policy",
        "cross-origin-opener-policy",
        "cross-origin-resource-policy",
    ],
)
@pytest.mark.parametrize("corruption", ["missing", "bad", "duplicate"])
def test_verify_rejects_security_header_regressions(
    tmp_path: Path, client, header: str, corruption: str
) -> None:
    response = client.get("/health", follow_redirects=False)
    headers = [
        (name, value)
        for name, value in response.headers.multi_items()
        if name.lower() != "content-type" and (name.lower() != header or corruption == "duplicate")
    ]
    if corruption != "missing":
        headers.append((header.upper(), "bad-header-value"))
    env, _ = verify_env(
        tmp_path,
        status="200",
        content_type="application/json",
        extra_headers=tuple(headers),
    )

    result = run_verify(env, "/health", "200", "application/json", "--security-headers")

    assert result.returncode == 1
    assert "/health" in result.stderr
    assert header in result.stderr.lower()
    assert "bad-header-value" not in result.stderr
    assert not list(tmp_path.glob("vault966-verify.*"))


def test_verify_checks_served_bytes_instead_of_only_asset_mime(tmp_path: Path) -> None:
    # Both versions could be served as valid CSS; only the expected bytes pass.
    expected = b".hero{color:blue}"
    digest = hashlib.sha256(expected).hexdigest()
    env, _ = verify_env(
        tmp_path, status="200", content_type="TEXT/CSS; charset=utf-8", body_bytes=expected
    )
    accepted = run_verify(
        env, "/static/css/base.css", "200", "text/css", "--sha256", digest.upper()
    )
    assert accepted.returncode == 0, accepted.stderr
    assert f"SHA-256: {digest}" in accepted.stdout

    env, _ = verify_env(
        tmp_path, status="200", content_type="text/css", body_bytes=b".hero{color:red}"
    )
    rejected = run_verify(env, "/static/css/base.css", "200", "text/css", "--sha256", digest)
    assert rejected.returncode == 1
    assert "/static/css/base.css" in rejected.stderr
    assert f"expected {digest}" in rejected.stderr
    assert ".hero" not in rejected.stderr
    assert not list(tmp_path.glob("vault966-verify.*"))


def test_verify_reads_final_response_headers_after_interim_block(tmp_path: Path) -> None:
    env, _ = verify_env(
        tmp_path,
        status="200",
        content_type="text/css",
        interim_headers=_curl_headers("103", "application/json"),
    )
    result = run_verify(env, "/static/css/base.css", "200", "text/css")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("status", "mime", "location", "duplicate"),
    [
        ("200", "text/css", None, ("content-type", "text/html")),
        ("302", "none", "/login", ("LOCATION", "/setup")),
    ],
)
def test_verify_rejects_ambiguous_response_contract(
    tmp_path: Path, status: str, mime: str, location: str | None, duplicate: tuple[str, str]
) -> None:
    env, _ = verify_env(
        tmp_path,
        status=status,
        content_type=None if mime == "none" else mime,
        location=location,
        extra_headers=(duplicate,),
    )
    args = ["/example", status, mime] + ([location] if location else [])
    result = run_verify(env, *args)
    assert result.returncode == 1
    assert "duplicate" in result.stderr
    assert duplicate[0].lower() in result.stderr.lower()
    assert not list(tmp_path.glob("vault966-verify.*"))


@pytest.mark.parametrize(
    "args",
    [
        ("--sha256",),
        ("--sha256", "not-a-digest"),
        ("--sha256", "a" * 64, "--sha256", "b" * 64),
        ("--security-headers", "--security-headers"),
        ("--unknown",),
    ],
)
def test_verify_rejects_invalid_options_before_request(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    env, calls = verify_env(tmp_path, status="200", content_type="text/css")
    result = run_verify(env, "/static/css/base.css", "200", "text/css", *args)
    assert result.returncode == 2
    assert not calls.exists()


@pytest.mark.parametrize(
    "path",
    ["https://elsewhere.example/login", "//elsewhere.example/login", "/some path", "/x#fragment"],
)
def test_verify_rejects_nonlocal_or_ambiguous_path_before_request(
    tmp_path: Path, path: str
) -> None:
    env, calls = verify_env(tmp_path, status="200", content_type="text/html")
    result = run_verify(env, path, "200", "text/html")
    assert result.returncode == 2
    assert not calls.exists()


def test_verify_cleans_up_temp_artifacts_on_transport_failure(tmp_path: Path) -> None:
    env, _ = verify_env(tmp_path, status="200", content_type="text/html", curl_exit=7)
    result = run_verify(env, "/login", "200", "text/html")
    assert result.returncode == 1
    assert "/login" in result.stderr and "could not be reached" in result.stderr
    assert not list(tmp_path.glob("vault966-verify.*"))


def test_codex_live_requires_database_readiness(tmp_path: Path) -> None:
    project = tmp_path / "project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(CODEX_CHECK, scripts / "codex_check.sh")
    calls = tmp_path / "vault-service-calls"
    write_executable(
        scripts / "vault_service.sh",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {shlex.quote(str(calls))}
        """,
    )

    result = subprocess.run(
        ["/bin/bash", str(scripts / "codex_check.sh"), "live"],
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0
    assert calls.read_text().splitlines() == [
        "restart",
        "verify /health 200 application/json --security-headers",
        "verify /readyz 200 application/json",
        "verify /login 200 text/html --security-headers",
    ]
    assert "Live service verified: /health, /readyz, and /login" in result.stdout


def test_runtime_terminates_unhealthy_child_to_exit(tmp_path: Path) -> None:
    env = runtime_env(
        tmp_path,
        """\
        #!/usr/bin/env bash
        trap '' TERM
        while true; do :; done
        """,
        curl_exit=1,
    )

    started = time.monotonic()
    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert time.monotonic() - started < 4
    assert result.returncode == 137
    assert "Vault is unhealthy" in result.stderr
    assert "terminating it so launchd can restart it" in result.stderr


def test_runtime_preserves_child_exit_status(tmp_path: Path) -> None:
    env = runtime_env(
        tmp_path,
        """\
        #!/usr/bin/env bash
        sleep 0.2
        exit 23
        """,
        curl_exit=0,
    )

    started = time.monotonic()
    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert time.monotonic() - started < 2
    assert result.returncode == 23
    assert "health monitor stopped unexpectedly" not in result.stderr


def test_runtime_child_exits_between_supervisor_probes(tmp_path: Path) -> None:
    child_pid_file = tmp_path / "child.pid"
    release = tmp_path / "release"
    monitor_stopped = tmp_path / "monitor-stopped"
    env = runtime_env(
        tmp_path,
        f"""\
        #!/usr/bin/env bash
        printf '%s\\n' "$$" > {shlex.quote(str(child_pid_file))}
        while [[ ! -f {shlex.quote(str(release))} ]]; do sleep 0.01; done
        exit 23
        """,
        curl_exit=0,
    )
    # Synchronize the child's normal exit with the supervisor's monitor probe.
    # The monitor in turn observes the stopped child and exits normally.
    write_executable(
        tmp_path / "bin" / "ps",
        f"""\
        #!/usr/bin/env bash
        for ((i=0; i<100; i++)); do
          [[ -s {shlex.quote(str(child_pid_file))} ]] && break
          sleep 0.01
        done
        child_pid=$(cat {shlex.quote(str(child_pid_file))})
        target="${{!#}}"
        if [[ "$target" != "$child_pid" ]]; then
          touch {shlex.quote(str(release))}
          for ((i=0; i<100; i++)); do
            state=$(/bin/ps -o state= -p "$target" 2>/dev/null)
            state="${{state//[[:space:]]/}}"
            if [[ -z "$state" || "$state" == Z* ]]; then
              touch {shlex.quote(str(monitor_stopped))}
              printf 'Z\\n'
              exit 0
            fi
            sleep 0.01
          done
          exit 1
        fi
        exec /bin/ps "$@"
        """,
    )
    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert release.exists()
    assert monitor_stopped.exists()
    assert result.returncode == 23, result.stderr
    assert "health monitor stopped unexpectedly" not in result.stderr, result.stderr


def test_runtime_terminates_child_when_monitor_really_dies(tmp_path: Path) -> None:
    env = runtime_env(
        tmp_path,
        """\
        #!/usr/bin/env bash
        while true; do sleep 0.05; done
        """,
        curl_exit=0,
    )
    # Kill only the isolated monitor process that invokes this fake curl.
    write_executable(
        tmp_path / "bin" / "curl",
        """\
        #!/usr/bin/env bash
        kill -KILL "$PPID"
        """,
    )
    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0
    assert "health monitor stopped unexpectedly" in result.stderr


def test_runtime_ignores_forwarded_headers_without_trusted_proxy_config(
    tmp_path: Path,
) -> None:
    calls = tmp_path / "python-calls"
    env = runtime_env(
        tmp_path,
        f"""\
        #!/usr/bin/env bash
        printf '%s\\n' "$*" > {calls!s}
        exit 0
        """,
        curl_exit=0,
    )

    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0, result.stderr
    command = calls.read_text(encoding="utf-8")
    assert "--proxy-headers" not in command
    assert "--forwarded-allow-ips" not in command
    assert "--no-proxy-headers" in command


def test_runtime_trusts_only_explicitly_configured_proxy_ips(tmp_path: Path) -> None:
    calls = tmp_path / "python-calls"
    env = runtime_env(
        tmp_path,
        f"""\
        #!/usr/bin/env bash
        if [[ "$1" == *"validate_trusted_proxy_ips.py" ]]; then
          exec {shlex.quote(sys.executable)} "$@"
        fi
        printf '%s\\n' "$*" > {calls!s}
        exit 0
        """,
        curl_exit=0,
    )
    env["VAULT_TRUSTED_PROXY_IPS"] = "127.0.0.1,::1"

    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0, result.stderr
    command = calls.read_text(encoding="utf-8")
    assert "--proxy-headers" in command
    assert "--forwarded-allow-ips=127.0.0.1,::1" in command


def test_runtime_rejects_ambiguous_trusted_proxy_config(tmp_path: Path) -> None:
    env = runtime_env(
        tmp_path,
        f"""\
        #!/usr/bin/env bash
        if [[ "$1" == *"validate_trusted_proxy_ips.py" ]]; then
          exec {shlex.quote(sys.executable)} "$@"
        fi
        exit 99
        """,
        curl_exit=0,
    )
    env["VAULT_TRUSTED_PROXY_IPS"] = "*"

    result = subprocess.run(
        ["/bin/bash", str(RUNTIME)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 2
    assert "VAULT_TRUSTED_PROXY_IPS is invalid" in result.stderr


def test_trusted_proxy_validator_accepts_exact_ips_and_rejects_wildcards() -> None:
    validator = ROOT / "scripts" / "validate_trusted_proxy_ips.py"
    accepted = subprocess.run(
        [sys.executable, str(validator)],
        env={**os.environ, "VAULT_TRUSTED_PROXY_IPS": "127.0.0.1,::1"},
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert accepted.returncode == 0, accepted.stderr
    for invalid_value in ("*", "127.0.0.1/8", "localhost", "127.0.0.1,", " 127.0.0.1"):
        rejected = subprocess.run(
            [sys.executable, str(validator)],
            env={**os.environ, "VAULT_TRUSTED_PROXY_IPS": invalid_value},
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert rejected.returncode == 2
        assert "exact proxy IP addresses" in rejected.stderr


def test_docker_compose_uses_direct_mode_without_proxy_header_trust() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "--proxy-headers" not in compose
    assert '--forwarded-allow-ips="*"' not in compose
    assert "--no-proxy-headers" in compose


def test_all_supported_direct_uvicorn_launchers_disable_proxy_headers() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    server = (ROOT / "scripts" / "vault_server.sh").read_text(encoding="utf-8")
    makefile = (ROOT / "Makefile.txt").read_text(encoding="utf-8")
    aliases = (ROOT / "scripts" / "dev_aliases.sh").read_text(encoding="utf-8")
    siri = (ROOT / "docs" / "siri-shortcut.md").read_text(encoding="utf-8")

    assert "--no-proxy-headers" in dockerfile
    assert "--no-proxy-headers" in server
    assert makefile.count("--no-proxy-headers") == 2
    assert aliases.count("--no-proxy-headers") == 2
    assert "--no-proxy-headers" in siri


def test_service_copies_only_validated_trusted_proxy_config_to_launchd(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SERVICE, scripts / "vault_service.sh")
    for script_name in (
        "vault_runtime.sh",
        "vault_watchdog.sh",
        "sqlite_maintenance.py",
        "validate_trusted_proxy_ips.py",
    ):
        shutil.copy2(ROOT / "scripts" / script_name, scripts)
    (project / "requirements.txt").write_text("", encoding="utf-8")
    (project / "vault.db").write_text("seed database\n", encoding="utf-8")

    home = tmp_path / "home"
    support = home / "Library" / "Application Support" / "Vault966"
    venv = support / ".venv" / "bin"
    venv.mkdir(parents=True)
    python = venv / "python"
    python.symlink_to(Path(sys.executable))
    config = support / "config" / "trusted_proxy_ips"
    config.parent.mkdir()
    config.write_text("127.0.0.1,::1\n", encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "uv", "#!/usr/bin/env bash\nexit 0\n")
    write_executable(
        bin_dir / "rsync",
        """\
        #!/usr/bin/env bash
        src="${@: -2:1}"
        dst="${@: -1}"
        mkdir -p "$dst/scripts"
        cp "$src/requirements.txt" "$dst/requirements.txt"
        for script in vault_runtime.sh vault_watchdog.sh sqlite_maintenance.py validate_trusted_proxy_ips.py; do
          cp "$src/scripts/$script" "$dst/scripts/$script"
        done
        """,
    )
    write_executable(
        bin_dir / "launchctl", '#!/usr/bin/env bash\n[[ "$1" == print ]] && exit 1\nexit 0\n'
    )
    write_executable(bin_dir / "curl", "#!/usr/bin/env bash\nexit 0\n")
    write_executable(bin_dir / "plutil", "#!/usr/bin/env bash\nexit 0\n")
    env = os.environ.copy()
    env.update({"HOME": str(home), "PATH": f"{bin_dir}:{env['PATH']}"})

    result = subprocess.run(
        ["/bin/bash", str(scripts / "vault_service.sh"), "restart"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 0, result.stderr
    plist = home / "Library" / "LaunchAgents" / "com.vault966.server.plist"
    assert "<key>VAULT_TRUSTED_PROXY_IPS</key>" in plist.read_text(encoding="utf-8")
    assert "<string>127.0.0.1,::1</string>" in plist.read_text(encoding="utf-8")


def test_service_rejects_invalid_trusted_proxy_config_before_writing_plist(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SERVICE, scripts / "vault_service.sh")
    for script_name in (
        "vault_runtime.sh",
        "vault_watchdog.sh",
        "sqlite_maintenance.py",
        "validate_trusted_proxy_ips.py",
    ):
        shutil.copy2(ROOT / "scripts" / script_name, scripts)
    (project / "requirements.txt").write_text("", encoding="utf-8")
    (project / "vault.db").write_text("seed database\n", encoding="utf-8")

    home = tmp_path / "home"
    support = home / "Library" / "Application Support" / "Vault966"
    (support / "config").mkdir(parents=True)
    (support / "config" / "trusted_proxy_ips").write_text("*\n", encoding="utf-8")
    python = support / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.symlink_to(Path(sys.executable))

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "uv", "#!/usr/bin/env bash\nexit 0\n")
    write_executable(
        bin_dir / "rsync",
        """\
        #!/usr/bin/env bash
        src="${@: -2:1}"
        dst="${@: -1}"
        mkdir -p "$dst/scripts"
        cp "$src/scripts/validate_trusted_proxy_ips.py" "$dst/scripts/validate_trusted_proxy_ips.py"
        """,
    )
    write_executable(
        bin_dir / "launchctl",
        '#!/usr/bin/env bash\n[[ "$1" == print ]] && exit 1\nexit 0\n',
    )
    write_executable(bin_dir / "plutil", "#!/usr/bin/env bash\nexit 0\n")
    env = os.environ.copy()
    env.update({"HOME": str(home), "PATH": f"{bin_dir}:{env['PATH']}"})

    result = subprocess.run(
        ["/bin/bash", str(scripts / "vault_service.sh"), "restart"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 2
    assert "VAULT_TRUSTED_PROXY_IPS is invalid" in result.stderr
    assert not (home / "Library" / "LaunchAgents" / "com.vault966.server.plist").exists()


def test_service_rejects_dangling_trusted_proxy_config_symlink(tmp_path: Path) -> None:
    project = tmp_path / "project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SERVICE, scripts / "vault_service.sh")
    for script_name in ("vault_runtime.sh", "vault_watchdog.sh", "sqlite_maintenance.py"):
        (scripts / script_name).write_text("", encoding="utf-8")
    (project / "requirements.txt").write_text("", encoding="utf-8")
    (project / "vault.db").write_text("seed database\n", encoding="utf-8")

    home = tmp_path / "home"
    config = home / "Library" / "Application Support" / "Vault966" / "config"
    config.mkdir(parents=True)
    (config / "trusted_proxy_ips").symlink_to(config / "missing")
    support = home / "Library" / "Application Support" / "Vault966"
    python = support / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.symlink_to(Path(sys.executable))

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "uv", "#!/usr/bin/env bash\nexit 0\n")
    write_executable(bin_dir / "rsync", "#!/usr/bin/env bash\nexit 0\n")
    write_executable(
        bin_dir / "launchctl",
        '#!/usr/bin/env bash\n[[ "$1" == print ]] && exit 1\nexit 0\n',
    )
    write_executable(bin_dir / "plutil", "#!/usr/bin/env bash\nexit 0\n")
    env = os.environ.copy()
    env.update({"HOME": str(home), "PATH": f"{bin_dir}:{env['PATH']}"})

    result = subprocess.run(
        ["/bin/bash", str(scripts / "vault_service.sh"), "restart"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 1
    assert "Trusted proxy configuration must be a regular file" in result.stderr


def test_start_force_restarts_loaded_service(tmp_path: Path) -> None:
    home = tmp_path / "home"
    plist = home / "Library" / "LaunchAgents" / "com.vault966.server.plist"
    plist.parent.mkdir(parents=True)
    plist.touch()

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl-calls"
    write_executable(
        bin_dir / "launchctl",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {calls!s}
        if [[ "$1" == "print" ]]; then
          exit 0
        fi
        """,
    )
    write_executable(
        bin_dir / "curl",
        """\
        #!/usr/bin/env bash
        exit 0
        """,
    )

    env = os.environ.copy()
    env.update({"HOME": str(home), "PATH": f"{bin_dir}:{env['PATH']}"})
    result = subprocess.run(
        ["/bin/bash", str(SERVICE), "start"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0
    assert "kickstart -k gui/" in calls.read_text()


def test_start_retries_transient_bootstrap_failure(tmp_path: Path) -> None:
    home = tmp_path / "home"
    plist = home / "Library" / "LaunchAgents" / "com.vault966.server.plist"
    plist.parent.mkdir(parents=True)
    plist.touch()

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl-calls"
    loaded = tmp_path / "loaded-targets"
    attempts = tmp_path / "bootstrap-attempts"
    write_executable(
        bin_dir / "launchctl",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {calls!s}
        case "$1" in
          print)
            grep -qx "$2" {loaded!s} 2>/dev/null
            ;;
          bootstrap)
            label="$(basename "$3" .plist)"
            if [[ "$label" == "com.vault966.server" ]]; then
              count="$(cat {attempts!s} 2>/dev/null || echo 0)"
              count=$((count + 1))
              printf '%s' "$count" > {attempts!s}
              if [[ "$count" -eq 1 ]]; then
                echo "Bootstrap failed: transient launchd state" >&2
                exit 5
              fi
            fi
            printf '%s/%s\n' "$2" "$label" >> {loaded!s}
            ;;
          bootout)
            touch {loaded!s}
            grep -vx "$2" {loaded!s} > {loaded!s}.next || true
            mv {loaded!s}.next {loaded!s}
            ;;
        esac
        """,
    )
    write_executable(
        bin_dir / "curl",
        """\
        #!/usr/bin/env bash
        exit 0
        """,
    )

    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "PATH": f"{bin_dir}:{env['PATH']}",
            "LAUNCHCTL_BOOTSTRAP_DELAY": "0",
        }
    )
    result = subprocess.run(
        ["/bin/bash", str(SERVICE), "start"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0, result.stderr
    assert attempts.read_text() == "2"
    assert "bootout gui/" in calls.read_text()


def test_restart_cleans_stale_deploy_artifacts(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "scripts").mkdir()
    shutil.copy2(SERVICE, project / "scripts" / "vault_service.sh")
    for script_name in (
        "vault_runtime.sh",
        "vault_watchdog.sh",
        "sqlite_maintenance.py",
    ):
        (project / "scripts" / script_name).write_text("", encoding="utf-8")
    (project / "requirements.txt").write_text("", encoding="utf-8")
    (project / "vault.db").write_text("seed database\n", encoding="utf-8")
    (project / ".git").write_text("gitdir: /tmp/worktree\n", encoding="utf-8")

    home = tmp_path / "home"
    support = home / "Library" / "Application Support" / "Vault966"
    app = support / "app"
    data = support / "data"
    venv_python = support / ".venv" / "bin" / "python"
    app.mkdir(parents=True)
    data.mkdir(parents=True)
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("", encoding="utf-8")
    venv_python.chmod(venv_python.stat().st_mode | stat.S_IXUSR)

    for stale_dir in (".codex", ".agents", "skills", "reports", "node_modules"):
        (app / stale_dir).mkdir()
        (app / stale_dir / "stale.txt").write_text("stale\n", encoding="utf-8")
    for stale_file in (
        ".git",
        "vault.db.bak",
        "vault.db.before-service-20260706.bak",
        "vault.db-journal",
        "movie 2.py",
    ):
        (app / stale_file).write_text("stale\n", encoding="utf-8")
    existing_database = data / "vault.db"
    existing_database.write_text("live database\n", encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    events = tmp_path / "events"
    loaded = tmp_path / "loaded-targets"
    domain = f"gui/{os.getuid()}"
    loaded.write_text(
        "\n".join(
            (
                f"{domain}/com.vault966.server",
                f"{domain}/com.vault966.watchdog",
                f"{domain}/com.vault966.maintenance",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    rsync_calls = tmp_path / "rsync-calls"
    uv_calls = tmp_path / "uv-calls"
    write_executable(
        bin_dir / "rsync",
        f"""\
        #!/usr/bin/env bash
        printf 'rsync\n' >> {events!s}
        printf '%s\n' "$*" > {rsync_calls!s}
        src="${{@: -2:1}}"
        dst="${{@: -1}}"
        mkdir -p "$dst/scripts"
        cp "$src/requirements.txt" "$dst/requirements.txt"
        cp "$src/scripts/vault_runtime.sh" "$dst/scripts/vault_runtime.sh"
        cp "$src/scripts/vault_watchdog.sh" "$dst/scripts/vault_watchdog.sh"
        cp "$src/scripts/sqlite_maintenance.py" "$dst/scripts/sqlite_maintenance.py"
        """,
    )
    write_executable(
        bin_dir / "uv",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {uv_calls!s}
        exit 0
        """,
    )
    write_executable(
        bin_dir / "launchctl",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {events!s}
        case "$1" in
          print)
            grep -qx "$2" {loaded!s} 2>/dev/null
            ;;
          bootout)
            touch {loaded!s}
            grep -vx "$2" {loaded!s} > {loaded!s}.next || true
            mv {loaded!s}.next {loaded!s}
            ;;
          bootstrap)
            label="$(basename "$3" .plist)"
            printf '%s/%s\n' "$2" "$label" >> {loaded!s}
            ;;
        esac
        """,
    )
    for command in ("plutil", "curl"):
        write_executable(
            bin_dir / command,
            """\
            #!/usr/bin/env bash
            exit 0
            """,
        )

    env = os.environ.copy()
    env.update({"HOME": str(home), "PATH": f"{bin_dir}:{env['PATH']}"})
    result = subprocess.run(
        ["/bin/bash", str(project / "scripts" / "vault_service.sh"), "restart"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0, result.stderr
    assert "--exclude .git " in rsync_calls.read_text()
    assert uv_calls.exists()
    event_lines = events.read_text(encoding="utf-8").splitlines()
    assert event_lines.index("rsync") > event_lines.index(f"bootout {domain}/com.vault966.server")
    for stale_path in (
        ".git",
        ".codex",
        ".agents",
        "skills",
        "reports",
        "node_modules",
        "vault.db.bak",
        "vault.db.before-service-20260706.bak",
        "vault.db-journal",
        "movie 2.py",
    ):
        assert not (app / stale_path).exists()
    assert app.joinpath("vault.db").is_symlink()
    assert app.joinpath("vault.db").resolve() == existing_database
    assert existing_database.read_text(encoding="utf-8") == "live database\n"


def test_watchdog_restarts_after_repeated_health_failures(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl-calls"
    attempts = tmp_path / "curl-attempts"
    write_executable(
        bin_dir / "curl",
        f"""\
        #!/usr/bin/env bash
        printf 'x' >> {attempts!s}
        exit 1
        """,
    )
    write_executable(
        bin_dir / "launchctl",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {calls!s}
        """,
    )

    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "DOMAIN": "gui/501",
            "HEALTH_ATTEMPTS": "3",
            "HEALTH_RETRY_DELAY": "0",
        }
    )
    result = subprocess.run(
        ["/bin/bash", str(WATCHDOG)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0
    assert attempts.read_text() == "xxx"
    assert calls.read_text().strip() == "kickstart -k gui/501/com.vault966.server"
    assert "health unavailable after 3 attempts" in result.stderr


def test_watchdog_does_not_restart_healthy_service(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl-calls"
    write_executable(
        bin_dir / "curl",
        """\
        #!/usr/bin/env bash
        exit 0
        """,
    )
    write_executable(
        bin_dir / "launchctl",
        f"""\
        #!/usr/bin/env bash
        printf '%s\n' "$*" >> {calls!s}
        """,
    )

    env = os.environ.copy()
    env.update({"PATH": f"{bin_dir}:{env['PATH']}"})
    result = subprocess.run(
        ["/bin/bash", str(WATCHDOG)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0
    assert not calls.exists()


@pytest.mark.parametrize(
    ("actual_path", "checked_path"),
    [
        ("/login", "/ui/movies?q=Matrix"),
        ("/ui/movies/1", "/login"),
    ],
)
def test_verify_rejects_wrong_route_specific_artwork_policy(
    tmp_path, client, actual_path, checked_path
):
    response = client.get(actual_path, follow_redirects=False)
    assert response.status_code == 200
    env, _ = verify_env(
        tmp_path,
        status="200",
        content_type=response.headers["content-type"],
        extra_headers=tuple(
            (name, value)
            for name, value in response.headers.multi_items()
            if name.lower() != "content-type"
        ),
    )
    result = run_verify(env, checked_path, "200", "text/html", "--security-headers")
    assert result.returncode == 1
    assert checked_path in result.stderr
    assert "Content-Security-Policy" in result.stderr
