import os
import shutil
from pathlib import Path

import pytest


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def workdir(tmp_path):
    """A temp directory where tests can put project + svg files."""
    return tmp_path


@pytest.fixture
def fixture_svg(workdir):
    """Copy multi_element.svg into the workdir and return the absolute path."""
    src = FIXTURES / "multi_element.svg"
    dst = workdir / "design.svg"
    shutil.copyfile(src, dst)
    return str(dst)


@pytest.fixture
def project_path(workdir):
    return str(workdir / "project.inkstitch-cli.json")


@pytest.fixture(autouse=True)
def _isolate_caches(tmp_path, monkeypatch):
    """Use per-test cache + config dirs so tests don't poison the user's home."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))


@pytest.fixture(autouse=True)
def _no_background_probe(monkeypatch):
    """The editor server measures the engine's fill methods in a daemon thread (about 30 s, cached).
    With a cache per test it starts again for every server test and outlives it, so its engine calls
    land in whatever test runs next: test_export_engine_check counted one as its own. The probe
    itself is tested in test_probe.py."""
    monkeypatch.setattr("cli_anything_inkstitch.artifact.server._warm_capability_probe",
                        lambda server: None)


# ---------------------------------------------------------------- fast everyday run
# `pytest --fast` (add `-n auto` for workers): skips every test that needs the Ink/Stitch binary
# and the ones marked slow. Most of a full run is engine startups (~0.85 s each, 1,351 of them on
# 2026-12-13: 29 of 35.8 minutes); the census of the fixture fonts is the single slowest test.
# The engine tests skip by the same `discover() is None` check they use on a machine without the
# binary, so --fast is exactly "this machine has no engine", not a second list to keep in step.
# The full suite (plain `pytest`) is still what a change must pass before it merges.

def pytest_addoption(parser):
    parser.addoption("--fast", action="store_true",
                     help="skip tests that need the Ink/Stitch binary and tests marked slow")


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: over ~10 s without the engine; skipped by --fast")
    if config.getoption("--fast"):
        # before the test modules import (their skipif marks call discover() at import time): the
        # installed engine is never found. A path a test hands over itself (explicit, a project's
        # inkstitch_binary, or INKSTITCH_BINARY set by the test: fake binaries) still counts, so the
        # user's own INKSTITCH_BINARY is dropped first.
        from cli_anything_inkstitch import binary
        os.environ.pop("INKSTITCH_BINARY", None)
        real = binary.discover

        def discover(explicit=None, project_session=None):
            if explicit or os.environ.get("INKSTITCH_BINARY") or (
                    project_session and project_session.get("inkstitch_binary")):
                return real(explicit, project_session)
            return None
        binary.discover = discover


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--fast"):
        return
    skip = pytest.mark.skip(reason="--fast: slow test")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)
