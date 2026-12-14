"""The warm engine reports what the binary path reports: stderr (inkex.errormsg,
where the engine says why it did nothing) and a nonzero exit as BinaryError.
Before, every warm call returned stderr '' and swallowed SystemExit, so
check_machine_file / engine_message never heard the engine (binary.py
run_extension_full; warm_worker.py run / handle)."""

from __future__ import annotations

import os
import socket
import struct
import tempfile
import threading

import pytest

from cli_anything_inkstitch import binary
from cli_anything_inkstitch.errors import BinaryError

# the warm worker listens on a unix socket (binary.py _warm_call); Windows has none
pytestmark = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"),
                                reason="warm worker is unix-socket only")


def _serve_once(path, frame):
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)
    s.listen(1)

    def run():
        conn, _ = s.accept()
        conn.makefile("rb").readline()
        conn.sendall(frame)
        conn.close()
        s.close()
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


@pytest.fixture
def sock(monkeypatch):
    d = tempfile.mkdtemp(prefix="warm")
    path = os.path.join(d, "s")
    monkeypatch.setenv("INKSTITCH_WARM_SOCKET", path)
    monkeypatch.delenv("INKSTITCH_WARM_REMOTE", raising=False)
    yield path


def _no_binary(*a, **k):
    raise AssertionError("fell back to the binary")


def test_new_frame_carries_the_engines_stderr(sock, monkeypatch, tmp_path):
    err = b"Please select at least one satin column."
    t = _serve_once(sock, struct.pack(">I", 3) + b"abc" + struct.pack(">I", len(err)) + err
                    + struct.pack(">i", 0))
    monkeypatch.setattr(binary.subprocess, "run", _no_binary)
    out, stderr = binary.run_extension_full("/fake", "output", str(tmp_path / "x.svg"),
                                            capture_stdout=True)
    t.join(2)
    assert out == b"abc"
    assert stderr == err.decode()


def test_old_frame_still_reads(sock, monkeypatch, tmp_path):
    t = _serve_once(sock, struct.pack(">I", 3) + b"abc")
    monkeypatch.setattr(binary.subprocess, "run", _no_binary)
    assert binary.run_extension_full("/fake", "output", str(tmp_path / "x.svg"),
                                     capture_stdout=True) == (b"abc", "")
    t.join(2)


def test_nonzero_exit_raises_like_the_binary(sock, monkeypatch, tmp_path):
    err = b"Traceback: boom"
    t = _serve_once(sock, struct.pack(">I", 0) + struct.pack(">I", len(err)) + err
                    + struct.pack(">i", 1))
    monkeypatch.setattr(binary.subprocess, "run", _no_binary)
    with pytest.raises(BinaryError):
        binary.run_extension_full("/fake", "output", str(tmp_path / "x.svg"), capture_stdout=True)
    t.join(2)

