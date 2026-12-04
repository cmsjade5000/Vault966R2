"""Keep the server and regenerated client on the corrected TLS trust bundle."""

from importlib.metadata import version
from pathlib import Path
import ssl
import tomllib

import certifi
import httpx
from packaging.specifiers import SpecifierSet
from packaging.version import Version

from client_py.vault966r2_client.client import Client as GeneratedClient
from scripts.generate_clients import generate_python_client

ROOT = Path(__file__).resolve().parents[1]


def test_certifi_bundle_removes_compromised_root():
    assert Version(version("certifi")) >= Version("2026.10.19")
    context = ssl.create_default_context(cafile=certifi.where())
    common_names = {
        value
        for certificate in context.get_ca_certs()
        for attributes in certificate["subject"]
        for key, value in attributes
        if key == "commonName"
    }
    assert "emSign ECC Root CA - G3" not in common_names
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_httpx_default_trust_uses_certifi(monkeypatch):
    for name in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
        monkeypatch.delenv(name, raising=False)
    # Host proxy configuration must not affect this offline trust-store probe.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    create_default_context = ssl.create_default_context
    cafiles = []

    def record_context(*args, **kwargs):
        cafiles.append(kwargs.get("cafile"))
        return create_default_context(*args, **kwargs)

    monkeypatch.setattr(ssl, "create_default_context", record_context)
    with httpx.Client():
        pass
    assert cafiles
    assert set(cafiles) == {certifi.where()}


def test_regenerated_client_preserves_certifi_minimum(tmp_path):
    output_dir = tmp_path / "client_py"
    generate_python_client(output_dir)
    generated = (output_dir / "pyproject.toml").read_text()
    assert generated == (ROOT / "client_py" / "pyproject.toml").read_text()
    dependencies = tomllib.loads(generated)["tool"]["poetry"]["dependencies"]
    specifier = SpecifierSet(dependencies["certifi"])
    assert "2026.7.22" not in specifier
    assert "2026.10.18" not in specifier
    assert "2026.10.19" in specifier


def test_generated_client_uses_explicit_certifi_context(monkeypatch):
    create_context = ssl.create_default_context
    cafiles = []

    def track_context(*args, **kwargs):
        cafiles.append(kwargs.get("cafile"))
        return create_context(*args, **kwargs)

    monkeypatch.setattr(ssl, "create_default_context", track_context)
    monkeypatch.setenv("SSL_CERT_FILE", "/ignored-when-trust-env-is-disabled")
    with GeneratedClient(base_url="https://vault.invalid", httpx_args={"trust_env": False}):
        pass
    assert certifi.where() in cafiles


def test_generated_client_package_declares_its_transport():
    generated = (ROOT / "client_py" / "pyproject.toml").read_text()
    dependencies = tomllib.loads(generated)["tool"]["poetry"]["dependencies"]
    assert "httpx" not in dependencies
    assert Version(version("httpx2")) in SpecifierSet(dependencies["httpx2"])
