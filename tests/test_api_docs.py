"""Developer documentation access policy, local assets and schema integrity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.config import Settings, settings
from api.main import ApiDocsAccessMiddleware, CONTENT_SECURITY_POLICY

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "api/assets/api_docs"
SURFACES = [
    "/docs",
    "/redoc",
    "/openapi.json",
    "/docs-assets/swagger/swagger-ui-bundle.js",
    "/docs-assets/redoc/redoc.standalone.js",
    "/docs-assets/swagger-init.js",
    "/docs-assets/redoc-init.js",
]


def test_docs_policy_configuration_defaults_to_local_and_validates(monkeypatch):
    monkeypatch.delenv("VAULT_API_DOCS_POLICY", raising=False)
    assert Settings(_env_file=None).api_docs_policy == "local"
    monkeypatch.setenv("VAULT_API_DOCS_POLICY", "public")
    assert Settings(_env_file=None).api_docs_policy == "public"
    monkeypatch.setenv("VAULT_API_DOCS_POLICY", "unknown")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def docs_client(client, *, base_url="http://127.0.0.1", peer="127.0.0.1", root_path=""):
    return TestClient(
        client.app,
        base_url=base_url,
        client=(peer, 50000),
        root_path=root_path,
    )


@pytest.mark.parametrize("disable_auth", [True, False])
@pytest.mark.parametrize(
    ("base_url", "peer"),
    [
        ("http://127.0.0.1:8765", "127.0.0.1"),
        ("http://localhost:8765", "127.0.0.1"),
        ("http://[::1]:8765", "::1"),
    ],
)
def test_direct_local_docs_available_without_login(
    client, monkeypatch, disable_auth, base_url, peer
):
    monkeypatch.setattr(settings, "api_docs_policy", "local")
    monkeypatch.setattr(settings, "disable_auth", disable_auth)
    local = docs_client(client, base_url=base_url, peer=peer)
    for route in SURFACES:
        response = local.get(route)
        assert response.status_code == 200, route
        assert response.headers["cache-control"] == "no-store"
    assert local.get("/openapi.json").json() == client.app.openapi()
    assert local.get("/docs/oauth2-redirect", follow_redirects=False).status_code == 404


@pytest.mark.parametrize("disable_auth", [True, False])
@pytest.mark.parametrize(
    ("base_url", "peer", "headers"),
    [
        ("http://vault.example.invalid", "198.51.100.9", {}),
        ("http://127.0.0.1", "198.51.100.9", {}),
        ("http://vault.example.invalid", "127.0.0.1", {}),
        ("http://127.0.0.1", "127.0.0.1", {"X-Forwarded-For": "198.51.100.9"}),
        ("http://127.0.0.1", "127.0.0.1", {"Forwarded": "for=198.51.100.9"}),
        ("http://127.0.0.1", "127.0.0.1", {"X-Forwarded-Host": "vault.example.invalid"}),
        ("http://127.0.0.1", "127.0.0.1", {"CF-Connecting-IP": "198.51.100.9"}),
        ("http://127.0.0.1", "127.0.0.1", {"X-Real-IP": "198.51.100.9"}),
        ("http://127.0.0.1", "127.0.0.1", {"True-Client-IP": "198.51.100.9"}),
    ],
)
def test_local_docs_policy_denies_remote_or_forwarded_surfaces(
    client, monkeypatch, disable_auth, base_url, peer, headers
):
    monkeypatch.setattr(settings, "api_docs_policy", "local")
    monkeypatch.setattr(settings, "disable_auth", disable_auth)
    remote = docs_client(client, base_url=base_url, peer=peer)
    for route in SURFACES + [
        "/docs/",
        "/redoc/",
        "/openapi.json/",
        "/docs-assets",
        "/docs/oauth2-redirect",
    ]:
        response = remote.get(route, headers=headers, follow_redirects=False)
        assert response.status_code == 403, route
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.json()["request_id"] == response.headers["X-Request-ID"]
        assert "paths" not in response.json()
    for route in ["/health", "/livez", "/readyz"]:
        assert remote.get(route, headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        [("Host", "127.0.0.1"), ("Host", "vault.example.invalid")],
        [("Host", "127.0.0.1:65536")],
        [("Host", "127.0.0.1@vault.example.invalid")],
        [("Host", "localhost.")],
    ],
)
def test_docs_rejects_ambiguous_or_nonlocal_host(client, monkeypatch, headers):
    monkeypatch.setattr(settings, "api_docs_policy", "local")
    monkeypatch.setattr(settings, "disable_auth", True)
    local = docs_client(client)
    assert local.get("/openapi.json", headers=headers).status_code == 403


def test_docs_policy_covers_reverse_proxy_root_path(client, monkeypatch):
    monkeypatch.setattr(settings, "api_docs_policy", "local")
    monkeypatch.setattr(settings, "disable_auth", True)
    remote = docs_client(
        client, base_url="http://vault.example.invalid", peer="198.51.100.9", root_path="/prefix"
    )
    for route in SURFACES:
        assert remote.get("/prefix" + route, follow_redirects=False).status_code == 403


def test_local_docs_gate_runs_before_cors_preflight(monkeypatch):
    monkeypatch.setattr(settings, "api_docs_policy", "local")
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://example.invalid"],
        allow_methods=["GET"],
        allow_headers=["Authorization"],
    )
    app.add_middleware(ApiDocsAccessMiddleware)
    remote = TestClient(app, base_url="http://vault.example.invalid", client=("198.51.100.9", 4000))
    response = remote.options(
        "/openapi.json",
        headers={
            "Origin": "https://example.invalid",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers


def test_explicit_public_docs_opt_in_does_not_bypass_private_api_auth(client, monkeypatch):
    monkeypatch.setattr(settings, "api_docs_policy", "public")
    monkeypatch.setattr(settings, "disable_auth", False)
    monkeypatch.setattr(settings, "login_access_key", "synthetic-key")
    monkeypatch.setattr(settings, "login_passcode", "synthetic-passcode")
    monkeypatch.setattr(settings, "admin_token", "synthetic-bearer")
    remote = docs_client(client, base_url="http://vault.example.invalid", peer="198.51.100.9")
    forwarded = {"X-Forwarded-For": "198.51.100.9"}
    for route in SURFACES:
        assert remote.get(route, headers=forwarded).status_code == 200
    assert remote.get("/movies/", headers=forwarded).status_code == 401
    assert remote.get("/movies/flags", headers=forwarded).status_code == 401
    assert (
        remote.get(
            "/movies/flags",
            headers={**forwarded, "Authorization": "Bearer synthetic-bearer"},
        ).status_code
        == 200
    )


def test_docs_html_uses_local_static_files_and_narrow_csp(client, monkeypatch):
    monkeypatch.setattr(settings, "api_docs_policy", "local")
    local = docs_client(client)
    swagger = local.get("/docs")
    redoc = local.get("/redoc")
    for response in (swagger, redoc):
        assert response.status_code == 200
        assert "<script src=" in response.text
        assert "<script>" not in response.text
        assert "<style>" not in response.text
        assert "script-src 'self';" in response.headers["Content-Security-Policy"]
        assert "style-src-attr 'none';" in response.headers["Content-Security-Policy"]
        assert "connect-src 'self'" in response.headers["Content-Security-Policy"]
        assert "img-src 'self' data:;" in response.headers["Content-Security-Policy"]
        assert "frame-src 'none';" in response.headers["Content-Security-Policy"]
        assert "https://" not in response.text
    assert "unsafe-inline" not in swagger.headers["Content-Security-Policy"]
    assert redoc.headers["Content-Security-Policy"].count("'unsafe-inline'") == 1
    assert "style-src-elem 'self' 'unsafe-inline';" in redoc.headers["Content-Security-Policy"]
    for route in ("/health", "/login", "/openapi.json", "/docs-assets/redoc-init.js"):
        assert local.get(route).headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert local.get("/static/vendor/api-docs/swagger-ui-bundle.js").status_code == 404
    init = local.get("/docs-assets/swagger-init.js").text
    assert "validatorUrl: null" in init and "persistAuthorization: false" in init
    assert "disableSearch: true" in local.get("/docs-assets/redoc-init.js").text


def test_vendored_asset_bytes_match_pinned_manifest_and_reviewed_patch():
    manifest = json.loads((ASSETS / "provenance.json").read_text())
    files = {}
    for package in manifest["packages"]:
        assert package["archive"].startswith("https://registry.npmjs.org/")
        assert package["archive_integrity"].startswith("sha512-")
        assert any(path.endswith("/LICENSE") for path in package["files"])
        for path, record in package["files"].items():
            data = (ASSETS / path).read_bytes()
            assert hashlib.sha256(data).hexdigest() == record["sha256"]
            files[path] = record
            if "modification" in record:
                replacement = record["modification"]["replace_once"]
                old = replacement["from"].encode()
                new = replacement["to"].encode()
                assert data.count(new) == 1 and old not in data
                reconstructed = data.replace(new, old)
                assert hashlib.sha256(reconstructed).hexdigest() == record["upstream_sha256"]
    actual = {
        str(path.relative_to(ASSETS))
        for directory in ("swagger", "redoc")
        for path in (ASSETS / directory).iterdir()
        if path.is_file()
    }
    assert set(files) == actual
    assert (ASSETS / "swagger/LICENSE").is_file()
    assert (ASSETS / "redoc/LICENSE").is_file()


def test_openapi_generation_remains_identical_independent_of_docs_policy(client, monkeypatch):
    expected = (ROOT / "openapi/openapi.json").read_text(encoding="utf-8")
    for policy in ("local", "public"):
        monkeypatch.setattr(settings, "api_docs_policy", policy)
        assert json.dumps(client.app.openapi(), indent=2, sort_keys=True) == expected
