"""Exercise Uvicorn over a real socket, without starting the Vault service."""

import socket
import signal
import subprocess
import sys
import time

import httpx
import pytest


@pytest.fixture(params=[False, True], ids=["direct", "trusted-loopback"])
def uvicorn_probe(tmp_path, request):
    (tmp_path / "probe.py").write_text("""async def app(scope, receive, send):
    if scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.accept"})
        while True:
            event = await receive()
            if event["type"] == "websocket.disconnect":
                return
            if event["type"] == "websocket.receive":
                await send({"type": "websocket.send", "text": event["text"]})
    else:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": scope["client"][0].encode()})
""")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    args = [
        sys.executable,
        "-m",
        "uvicorn",
        "probe:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--lifespan",
        "off",
        "--timeout-keep-alive",
        "1",
    ]
    args += (
        ["--proxy-headers", "--forwarded-allow-ips=127.0.0.1"]
        if request.param
        else ["--no-proxy-headers"]
    )
    with (tmp_path / "server.log").open("w+") as log:
        process = subprocess.Popen(args, cwd=tmp_path, stdout=log, stderr=log)
        try:
            url = f"http://127.0.0.1:{port}"
            for _ in range(100):
                if process.poll() is not None:
                    log.seek(0)
                    pytest.fail(log.read())
                try:
                    if httpx.get(url, timeout=0.2, trust_env=False).status_code == 200:
                        break
                except httpx.TransportError:
                    time.sleep(0.05)
            else:
                pytest.fail("Uvicorn did not become ready")
            yield url, port, request.param
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                pytest.fail("Uvicorn did not shut down gracefully")
        assert process.returncode in (0, -signal.SIGTERM)
        log.seek(0)
        assert "Finished server process" in log.read()


def test_connection_close_and_proxy_trust(uvicorn_probe):
    url, port, trusted = uvicorn_probe
    response = httpx.get(url, trust_env=False, headers={"X-Forwarded-For": "198.51.100.7"})
    assert response.text == ("198.51.100.7" if trusted else "127.0.0.1")
    with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
        client.sendall(
            b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: keep-alive, ClOsE\r\n\r\n"
        )
        chunks = []
        while chunk := client.recv(4096):
            chunks.append(chunk)
        assert b"200 OK" in b"".join(chunks)
        assert b"connection: close" in b"".join(chunks).lower()


def test_websocket_survives_http_keepalive(uvicorn_probe):
    from websockets.sync.client import connect

    url, _, _ = uvicorn_probe
    with connect(url.replace("http://", "ws://"), proxy=None) as client:
        time.sleep(1.5)
        client.send("still connected")
        assert client.recv(timeout=3) == "still connected"


def _wait_for_probe(process, log_path, predicate):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if predicate():
            return
        if process.poll() is not None:
            pytest.fail(log_path.read_text())
        time.sleep(0.02)
    pytest.fail(f"Timed out waiting for server state:\n{log_path.read_text()}")


@pytest.mark.parametrize("http_impl", ["auto", "h11"])
def test_sigterm_finishes_active_response_and_closes_connection(tmp_path, http_impl):
    # Delay response headers until shutdown is in progress, so the server must
    # advertise connection closure and deliver every byte before it exits.
    (tmp_path / "shutdown_probe.py").write_text("""import asyncio
from pathlib import Path

async def app(scope, receive, send):
    Path("request-started").touch()
    while not Path("release-response").exists():
        await asyncio.sleep(0.01)
    body = b"vault-response-" * 8192
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body[:32768], "more_body": True})
    await send({"type": "http.response.body", "body": body[32768:]})
""")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    args = [
        sys.executable,
        "-m",
        "uvicorn",
        "shutdown_probe:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--http",
        http_impl,
        "--lifespan",
        "off",
        "--no-proxy-headers",
    ]
    log_path = tmp_path / "shutdown.log"
    with log_path.open("w") as log:
        process = subprocess.Popen(args, cwd=tmp_path, stdout=log, stderr=log)
        try:
            _wait_for_probe(process, log_path, lambda: "Uvicorn running on" in log_path.read_text())
            with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
                client.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                _wait_for_probe(process, log_path, lambda: (tmp_path / "request-started").exists())
                process.terminate()
                _wait_for_probe(
                    process,
                    log_path,
                    lambda: "Waiting for connections to close" in log_path.read_text(),
                )
                (tmp_path / "release-response").touch()
                chunks = []
                while chunk := client.recv(65536):
                    chunks.append(chunk)
            headers, body = b"".join(chunks).split(b"\r\n\r\n", 1)
            assert b"200 OK" in headers
            assert b"connection: close" in headers.lower()
            assert body == b"vault-response-" * 8192
            assert process.wait(timeout=5) in (0, -signal.SIGTERM)
            assert "Finished server process" in log_path.read_text()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
