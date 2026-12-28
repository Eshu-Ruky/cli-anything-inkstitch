"""Inkstitch binary discovery + invocation."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from cli_anything_inkstitch.errors import BinaryError

# The Inkscape user-extensions dir is where current Ink/Stitch releases
# actually install (the macOS pkg postinstaller moves the bundle there).
_INKSCAPE_EXT = "Library/Application Support/org.inkscape.Inkscape/config/inkscape/extensions"

SEARCH_PATHS = {
    "darwin": [
        str(Path.home() / _INKSCAPE_EXT / "inkstitch/inkstitch.app/Contents/MacOS/inkstitch"),
        "/Applications/Ink Stitch.app/Contents/MacOS/inkstitch",
        str(Path.home() / "Applications/Ink Stitch.app/Contents/MacOS/inkstitch"),
    ],
    "linux": [
        str(Path.home() / ".config/inkscape/extensions/inkstitch/bin/inkstitch"),
        "/opt/inkstitch/bin/inkstitch",
        "/usr/local/bin/inkstitch",
    ],
    "win32": [
        str(Path.home() / "AppData/Roaming/inkscape/extensions/inkstitch/bin/inkstitch.exe"),
        r"C:\Program Files\Ink Stitch\inkstitch.exe",
        r"C:\Program Files (x86)\Ink Stitch\inkstitch.exe",
    ],
}


def discover(explicit: str | None = None, project_session: dict | None = None) -> str | None:
    if explicit:
        return explicit
    env = os.environ.get("INKSTITCH_BINARY")
    if env:
        return env
    if project_session and project_session.get("inkstitch_binary"):
        return project_session["inkstitch_binary"]
    on_path = shutil.which("inkstitch") or shutil.which("inkstitch.exe")
    if on_path:
        return on_path
    system = platform.system().lower()
    key = "darwin" if system == "darwin" else ("win32" if system.startswith("win") else "linux")
    for candidate in SEARCH_PATHS.get(key, []):
        if Path(candidate).exists():
            return candidate
    return None


def detect_binary_version(binary: str | None) -> str | None:
    """Best-effort Ink/Stitch version from the VERSION file shipped with the binary.

    Candidate locations mirror inkstitch's own get_bundled_dir() resolution:
    macOS app bundles put VERSION in Contents/Resources (binary is in
    Contents/MacOS); Linux/Windows onedir builds put it next to or one level
    above the executable (pyinstaller 6 uses an _internal data dir).
    Returns the normalized version string (no leading 'v') or None.
    """
    if not binary:
        return None
    b = Path(binary)
    if not b.exists():
        return None
    candidates = [
        b.parent / "VERSION",
        b.parent / "_internal" / "VERSION",
        b.parent.parent / "VERSION",
        b.parent.parent / "Resources" / "VERSION",
    ]
    for c in candidates:
        try:
            if not c.is_file():
                continue
            first_line = c.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            if first_line and first_line[0].strip():
                # Real VERSION files look like "v3.2.2 (osx-arm64) 2025-06-15 10:46" —
                # keep only the version token.
                return first_line[0].split()[0].lstrip("v")
        except OSError:
            continue
    return None


def installed_version(explicit: str | None = None, project_session: dict | None = None) -> str | None:
    """Version of the Ink/Stitch binary that discovery would pick, or None."""
    return detect_binary_version(discover(explicit, project_session))


def require(explicit: str | None = None, project_session: dict | None = None) -> str:
    found = discover(explicit, project_session)
    if not found:
        raise BinaryError(
            "(discovery)",
            127,
            "Ink/Stitch binary not found. Pass --inkstitch-binary, set INKSTITCH_BINARY, "
            "or install from https://inkstitch.org/docs/install/",
        )
    return found


def _make_engine_user_dir() -> None:
    """Create the engine's settings folder before an engine needs it.

    `lib/utils/paths.py get_user_dir` tests for the folder and then calls
    os.makedirs without exist_ok, so two engines started together on a machine
    that has never run Ink/Stitch can both try, and the loser dies with
    FileExistsError and writes no output (4 of 144 paired runs measured; 0 with
    the folder there). `artifact/design_model.py stitch_sequence` starts such a
    pair. The path is platformdirs.user_config_dir('inkstitch'), as the engine
    asks for it; on Windows the engine is left to create its own.
    """
    if sys.platform == "win32":
        return
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME", "").strip() or os.path.expanduser("~/.config")
    try:
        os.makedirs(os.path.join(base, "inkstitch"), exist_ok=True)
    except OSError:
        pass  # read-only home: the engine reports that itself


def engine_env() -> dict:
    """Environment for an engine child.

    LANGUAGE=en_US (P9-2a): the engine translates its messages, troubleshoot
    problem names included (`lib/i18n.py get_languages` reads LANGUAGE first,
    then LC_ALL, LC_MESSAGES, LANG; `lib/elements/fill_stitch.py
    SmallFillWarning.name = _("Small Fill")`), and we match English names
    (`commands/validate.py AUTO_FIX_NAMES`). Under a German locale every
    auto-fixable issue was sorted as manual, silently.
    """
    _make_engine_user_dir()
    return {**os.environ, "INKSTITCH_OFFLINE_SCRIPT": "true", "LANGUAGE": "en_US"}


def run_extension(
    binary: str,
    extension: str,
    svg_path: str,
    args: dict | None = None,
    ids: list[str] | None = None,
    capture_stdout: bool = False,
    timeout: float = 300,
) -> bytes | None:
    """Run an extension; return its stdout (when capture_stdout) or None.

    A non-zero exit raises BinaryError, but exit 0 is NOT success: the engine
    exits 0 after printing errors to stderr (see engine_output.py). Callers
    that hand the result to the user should use run_extension_full and an
    engine_output check."""
    return run_extension_full(binary, extension, svg_path, args=args, ids=ids,
                              capture_stdout=capture_stdout, timeout=timeout)[0]


def run_extension_full(
    binary: str,
    extension: str,
    svg_path: str,
    args: dict | None = None,
    ids: list[str] | None = None,
    capture_stdout: bool = False,
    timeout: float = 300,
    env: dict | None = None,
) -> tuple[bytes | None, str]:
    """run_extension, also returning the engine's stderr text on success -- where
    Ink/Stitch puts the messages of failures it exits 0 on (inkstitch.py calls
    inkex.errormsg, then sys.exit(0)). The warm engines return it too (warm_worker.py
    run captures sys.stderr and the exit code). `env` adds to engine_env() for the binary; the
    warm engines, which answer only _WARM_EXTENSIONS, keep their own."""
    # A warm Ink/Stitch (warm_worker.py, Ink/Stitch run from source and kept loaded) answers the read-only renders
    # without a new process: ~1.1-1.5 s of startup per call gone (Bob, 2026-11-21: the editor felt slow; measured
    # 6.4 s -> ~2.6 s per edit on the champ-back design). Any failure falls back to the binary below.
    # Remote warm engine first (Bob 2026-11-27: the MS-01 computes ~2.5x faster per core than this web server), then
    # the local one, then the binary. A remote that is off or unreachable costs one short connect timeout.
    remote = os.environ.get("INKSTITCH_WARM_REMOTE")
    if remote and capture_stdout and extension in _WARM_EXTENSIONS:
        try:
            return _warm_call(remote, extension, args, ids, svg_path, timeout,
                              token=os.environ.get("INKSTITCH_WARM_TOKEN", ""))
        except _WarmExit:
            raise
        except Exception as e:  # noqa: BLE001 - the local engine is the fallback
            import sys as _sys
            print(f"remote warm engine failed ({e}); trying local", file=_sys.stderr)
    sock = os.environ.get("INKSTITCH_WARM_SOCKET")
    if sock and capture_stdout and extension in _WARM_EXTENSIONS and os.path.exists(sock):
        try:
            return _warm_call(sock, extension, args, ids, svg_path, timeout)
        except _WarmExit:
            raise
        except Exception as e:  # noqa: BLE001 - the binary is the fallback
            import sys as _sys
            print(f"warm engine failed ({e}); using the binary", file=_sys.stderr)
    cmd = [binary, f"--extension={extension}"]
    for k, v in (args or {}).items():
        cmd.append(f"--{k}={v}")
    for ident in ids or []:
        cmd.append(f"--id={ident}")
    cmd.append(svg_path)
    try:
        result = subprocess.run(
            cmd, env={**engine_env(), **(env or {})}, capture_output=True, check=False, timeout=timeout,
            # never inherit our stdin: under `mcp serve` (stdio) it is the
            # JSON-RPC stream, and a child reading it eats protocol bytes
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as e:
        raise BinaryError(extension, 124, f"timeout after {timeout}s") from e
    except FileNotFoundError as e:
        raise BinaryError(extension, 127, f"binary not executable: {binary}") from e
    if result.returncode != 0:
        raise BinaryError(extension, result.returncode, result.stderr.decode("utf-8", "replace"))
    return (result.stdout if capture_stdout else None), result.stderr.decode("utf-8", "replace")

_WARM_EXTENSIONS = {"stitch_plan_preview", "output", "editor_plan"}   # read-only: they print a result, never rewrite the SVG
# (editor_plan exists only in the warm worker: plan SVG + machine commands from one stitch plan)


class _WarmExit(BinaryError):
    """The warm engine ran and exited nonzero: the same failure the binary would
    report, so it is raised as is rather than retried on the binary."""


def _warm_call(sock_path: str, extension: str, args: dict | None, ids: list[str] | None,
               svg_path: str, timeout: float, token: str | None = None) -> tuple[bytes, str]:
    """sock_path: a unix socket path, or HOST:PORT for a remote warm engine (then the SVG travels in the request)."""
    import json as _json
    import socket as _socket
    import struct as _struct
    a = [f"--{k}={v}" for k, v in (args or {}).items()] + [f"--id={i}" for i in (ids or [])]
    req = {"extension": extension, "args": a, "svg": str(svg_path)}
    if token is not None:
        host, port = sock_path.rsplit(":", 1)
        s = _socket.create_connection((host, int(port)), timeout=2.0)
        req["token"] = token
        req["svg_text"] = open(svg_path, encoding="utf-8").read()
    else:
        s = _socket.socket(_socket.AF_UNIX)
        s.settimeout(timeout)
    s.settimeout(timeout)
    try:
        if token is None:
            s.connect(sock_path)
        s.sendall((_json.dumps(req) + "\n").encode())
        f = s.makefile("rb")
        (n,) = _struct.unpack(">I", f.read(4))
        if n == 0xFFFFFFFF:
            raise BinaryError(extension, 1, f.read().decode("utf-8", "replace"))
        data = f.read(n)
        if len(data) != n:
            raise BinaryError(extension, 1, "warm engine: short read")
        # newer workers follow with the engine's stderr and exit code; an older one closes here
        stderr, code = "", 0
        head = f.read(4)
        if len(head) == 4:
            (m,) = _struct.unpack(">I", head)
            stderr = f.read(m).decode("utf-8", "replace")
            tail = f.read(4)
            if len(tail) == 4:
                (code,) = _struct.unpack(">i", tail)
        if code:
            raise _WarmExit(extension, code, stderr)
        return data, stderr
    finally:
        s.close()


# ---------------------------------------------------------------- P9-2h
# The element behind each stitch. The frozen binary cannot tell (the engine's
# StitchGroup carries no element), so the trace runs Ink/Stitch from source
# (engine_trace.py, through warm_worker.py's bootstrap): a warm engine if one is
# configured, else a one-shot child of INKSTITCH_SRC_PYTHON. There is no binary
# fallback: an answer without the element would be a guess.

TRACE_SETUP_HINT = (
    "the stitch trace runs Ink/Stitch from source: set INKSTITCH_SRC_PYTHON to a Python "
    "that can import Ink/Stitch's requirements (scripts/setup_engine_source.sh builds one) "
    "and INKSTITCH_SRC (or INKSTITCH_SOURCE) to an Ink/Stitch v3.3.0 checkout, or point "
    "INKSTITCH_WARM_SOCKET / INKSTITCH_WARM_REMOTE at a warm engine")


def trace_source() -> str | None:
    from cli_anything_inkstitch.schema.extract import find_inkstitch_source
    src = os.environ.get("INKSTITCH_SRC")
    if src:
        return src if os.path.exists(os.path.join(src, "lib", "elements", "element.py")) else None
    found = find_inkstitch_source()
    return str(found) if found else None


def trace_available() -> bool:
    if os.environ.get("INKSTITCH_WARM_REMOTE"):
        return True
    sock = os.environ.get("INKSTITCH_WARM_SOCKET")
    if sock and os.path.exists(sock):
        return True
    py = os.environ.get("INKSTITCH_SRC_PYTHON")
    return bool(py and os.path.exists(py) and trace_source())


def run_trace(svg_path: str, fmt: str = "dst", ids: list[str] | None = None,
              timeout: float = 900) -> dict:
    """Export `svg_path` as `fmt` with the engine from source and return
    engine_trace.trace()'s dict (plan + machine stream, each stitch with its
    element, and the file bytes as hex)."""
    import json as _json
    import sys as _sys
    args = {"format": fmt}
    remote = os.environ.get("INKSTITCH_WARM_REMOTE")
    if remote:
        try:
            return _json.loads(_warm_call(remote, "element_map", args, ids, svg_path, timeout,
                                          token=os.environ.get("INKSTITCH_WARM_TOKEN", ""))[0])
        except Exception as e:  # noqa: BLE001 - the local engine is the fallback
            print(f"remote warm engine failed ({e}); trying local", file=_sys.stderr)
    sock = os.environ.get("INKSTITCH_WARM_SOCKET")
    if sock and os.path.exists(sock):
        try:
            return _json.loads(_warm_call(sock, "element_map", args, ids, svg_path, timeout)[0])
        except Exception as e:  # noqa: BLE001 - the one-shot child is the fallback
            print(f"warm engine failed ({e}); trying a one-shot source run", file=_sys.stderr)
    py = os.environ.get("INKSTITCH_SRC_PYTHON")
    src = trace_source()
    if not (py and os.path.exists(py) and src):
        from cli_anything_inkstitch.errors import UserError
        raise UserError(TRACE_SETUP_HINT)
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "warm_worker.py")
    cmd = [py, worker, "trace", os.path.abspath(svg_path), fmt, *(ids or [])]
    env = {**engine_env(), "INKSTITCH_SRC": src}
    try:
        result = subprocess.run(cmd, env=env, capture_output=True, check=False,
                                timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        raise BinaryError("trace", 124, f"timeout after {timeout}s") from e
    err = result.stderr.decode("utf-8", "replace")
    if result.returncode != 0 or not result.stdout.strip():
        raise BinaryError("trace", result.returncode or 1, err[-4000:])
    return _json.loads(result.stdout)
