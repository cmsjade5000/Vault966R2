import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_security_workflow_runs_codeql_for_python_and_javascript() -> None:
    workflow = (ROOT / ".github/workflows/security.yml").read_text(encoding="utf-8")

    assert "github/codeql-action/init@v4" in workflow
    assert "github/codeql-action/analyze@v4" in workflow
    assert "languages: python,javascript-typescript" in workflow
    assert "security-events: write" in workflow
    assert "cron:" in workflow


def _verification_harness(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(ROOT / "scripts/codex_check.sh", scripts / "codex_check.sh")
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    for name in ("python", "npm", "make"):
        stub = bin_dir / name
        stub.write_text(
            '#!/bin/sh\nprintf "%s %s\\n" "$(basename "$0")" "$*" >> "$CALLS"\n'
            'if [ "$(basename "$0")" = make ]; then\n'
            '  printf "make DATABASE_URL=%s\\n" "$DATABASE_URL" >> "$CALLS"\n'
            '  exit "${MAKE_EXIT:-0}"\nfi\n',
            encoding="utf-8",
        )
        stub.chmod(0o755)
    service = scripts / "vault_service.sh"
    service.write_text('#!/bin/sh\nprintf "service %s\\n" "$*" >> "$CALLS"\n', encoding="utf-8")
    service.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "PYTHON": str(bin_dir / "python"),
        "CALLS": str(calls),
        "MAKE_EXIT": "0",
        "DATABASE_URL": "sqlite:///not-used.db",
    }
    return scripts / "codex_check.sh", calls, env


def test_local_full_runs_ci_openapi_check_but_quick_and_live_do_not(tmp_path: Path) -> None:
    script, calls, env = _verification_harness(tmp_path)
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "make openapi.check" in workflow

    subprocess.run(["bash", str(script), "full", "-q"], env=env, check=True)
    full = calls.read_text(encoding="utf-8").splitlines()
    assert full == [
        "python -m black --check .",
        "python -m ruff check .",
        "npm run lint",
        f"make openapi.check PYTHON={env['PYTHON']}",
        "make DATABASE_URL=sqlite://",
        "python -m pytest -q",
        "npm run test:js",
    ]
    calls.unlink()
    subprocess.run(["bash", str(script), "quick", "-q"], env=env, check=True)
    assert calls.read_text(encoding="utf-8").splitlines() == [
        "python -m pytest -q",
        "npm run lint",
        "npm run test:js",
    ]
    calls.unlink()
    # This runs the copied wrapper against a fake service script, never a live service.
    subprocess.run(["bash", str(script), "live"], env=env, check=True)
    assert calls.read_text(encoding="utf-8").splitlines() == [
        "service restart",
        "service verify /health 200 application/json --security-headers",
        "service verify /readyz 200 application/json",
        "service verify /login 200 text/html --security-headers",
    ]


def test_local_full_fails_if_ci_openapi_check_fails(tmp_path: Path) -> None:
    script, calls, env = _verification_harness(tmp_path)
    result = subprocess.run(["bash", str(script), "full"], env={**env, "MAKE_EXIT": "17"})
    assert result.returncode == 17
    commands = calls.read_text(encoding="utf-8").splitlines()
    assert commands[-2:] == [
        f"make openapi.check PYTHON={env['PYTHON']}",
        "make DATABASE_URL=sqlite://",
    ]
    assert not any(command.startswith("python -m pytest") for command in commands)
