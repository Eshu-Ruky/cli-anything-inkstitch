"""P9-1c: `mcp serve --transport http` (Streamable HTTP) for remote agents.

The real CLI is started as a server process; the real MCP client connects
over HTTP. Controls: without the token a request is refused (401) while the
same request with it succeeds; a non-loopback bind without a token never
starts.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

pytest.importorskip("mcp")
pytest.importorskip("uvicorn")

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(*extra, env=None):
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "cli_anything_inkstitch", "mcp", "serve",
         "--transport", "http", "--port", str(port), *extra],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, **(env or {})})
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise AssertionError(proc.stderr.read().decode())
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return proc, f"http://127.0.0.1:{port}/mcp"
        except OSError:
            time.sleep(0.2)
    proc.kill()
    raise AssertionError("server did not start")


def _stop(proc):
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _client(url: str, token: str | None = None):
    from mcp import Client
    if token is None:
        return Client(url)
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    return Client(streamable_http_client(url, http_client=http))


def _initialize(url: str, token: str | None) -> int:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "t", "version": "0"}}}).encode()
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_http_session_drives_a_project(tmp_path):
    svg = tmp_path / "d.svg"
    svg.write_text(
        f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
        '<path id="sq" d="M5,5 H35 V25 H5 Z" style="fill:#1565c0;stroke:none"/></svg>')
    proj = str(tmp_path / "p.json")
    proc, url = _start()
    try:
        async def go():
            async with _client(url) as c:
                names = {t.name for t in (await c.list_tools()).tools}
                assert {"document_open", "params_set", "batch"} <= names
                r = await c.call_tool("document_open", {"project": proj, "svg": str(svg)})
                assert not r.is_error, r.content[0].text
                r = await c.call_tool("params_set", {"project": proj, "id": "sq",
                                                     "stitch_type": "auto_fill",
                                                     "extra_options": {"row_spacing_mm": 0.3}})
                assert not r.is_error, r.content[0].text
        asyncio.run(go())
        assert 'row_spacing_mm="0.3"' in svg.read_text()
    finally:
        _stop(proc)


def test_token_is_required_when_set():
    proc, url = _start(env={"INKSTITCH_MCP_TOKEN": "s3cret"})
    try:
        assert _initialize(url, None) == 401
        assert _initialize(url, "wrong") == 401
        assert _initialize(url, "s3cret") == 200

        async def go():
            async with _client(url, "s3cret") as c:
                assert any(t.name == "doctor" for t in (await c.list_tools()).tools)
        asyncio.run(go())
    finally:
        _stop(proc)


def test_control_no_token_server_answers_without_header():
    proc, url = _start()
    try:
        assert _initialize(url, None) == 200
    finally:
        _stop(proc)


def test_non_loopback_without_token_is_refused():
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "mcp", "serve",
                        "--transport", "http", "--host", "0.0.0.0", "--port",
                        str(_free_port())],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
                       env={k: v for k, v in os.environ.items()
                            if k != "INKSTITCH_MCP_TOKEN"})
    assert r.returncode != 0
    assert "token" in (r.stderr + r.stdout)
