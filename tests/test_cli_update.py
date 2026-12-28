"""scripts/cli_update.py: the updater other projects call (ROADMAP U-1).

GitHub is a small in-memory stand-in; git is real, against a local bare repository.
"""
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("cli_update", ROOT / "scripts" / "cli_update.py")
cu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cu)

OLD, NEW, NEWER, OTHER = "a" * 40, "b" * 40, "c" * 40, "d" * 40
REPO = "me/shop"
RUN = "https://example.test/run/1"


class FakeGitHub:
    def __init__(self):
        self.main = NEW
        self.status = "ahead"
        self.files = ["src/cli_anything_inkstitch/cli.py"]
        self.checks = [("completed", "success")]
        self.cli_commits = [{"parents": [1], "commit": {"message": "Better satins (#7) by @someone\n\nWhy"}},
                            {"parents": [1, 2], "commit": {"message": "Merge pull request #7 from x/y"}}]
        self.pulls, self.issues, self.calls = [], [], []
        self.pull_commits = [{"commit": {"author": {"email": cu.BOT_EMAIL}}, "parents": [1]}]
        self.may_open_pulls = True
        self.pin_log = []

    def __call__(self, path, method="GET", body=None):
        self.calls.append((method, path, body))
        cli = f"repos/{cu.CLI_REPO}/"
        if path == cli + "commits/main":
            return {"sha": self.main}
        if path.startswith(cli + "compare/"):
            return {"status": self.status, "files": [{"filename": f} for f in self.files],
                    "commits": self.cli_commits}
        if path.startswith(cli) and "/check-runs" in path:
            return {"check_runs": [{"status": s, "conclusion": c, "app": {"slug": "github-actions"}}
                                   for s, c in self.checks]}
        assert not path.startswith(cli), f"unexpected call to the CLI repository: {method} {path}"
        rest = path.removeprefix(f"repos/{REPO}").lstrip("/")
        if rest == "":
            return {"default_branch": "main", "allow_squash_merge": True}
        for kind, store in (("pulls", self.pulls), ("issues", self.issues)):
            if rest.startswith(kind + "?"):
                return [x for x in store if "state=all" in rest or x["state"] == "open"]
            if rest == kind and method == "POST":
                if kind == "pulls" and not self.may_open_pulls:
                    raise cu.ApiError("GitHub Actions is not permitted to create or approve pull requests")
                store.append({"number": len(self.pulls) + len(self.issues) + 1, "state": "open",
                              "html_url": "https://example.test/x", **body})
                return store[-1]
            m = re.fullmatch(kind + r"/(\d+)", rest)
            if m and method == "PATCH":
                item = next(x for x in store if x["number"] == int(m[1]))
                item.update(body)
                return item
        if re.fullmatch(r"pulls/\d+/commits\?per_page=100", rest):
            return self.pull_commits
        if rest.startswith("commits?path="):
            return [{"commit": {"message": m}} for m in self.pin_log]
        if rest.endswith("/dispatches"):
            return None
        raise AssertionError(f"unexpected call: {method} {path}")


@pytest.fixture
def github(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(cu, "gh", fake)
    return fake


@pytest.fixture
def pin(tmp_path):
    f = tmp_path / "cli-version.txt"
    f.write_text(OLD + "\n")
    return f


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project checkout with a pin, and its bare remote."""
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True, capture_output=True)
    monkeypatch.chdir(work)
    (work / "cli-version.txt").write_text(OLD + "\n")
    cu.git("checkout", "-q", "-B", "main")
    cu.git("add", ".")
    cu.git("-c", "user.name=me", "-c", "user.email=me@example.test", "commit", "-q", "-m", "start")
    cu.git("push", "-q", "origin", "main")
    return work


class TestPin:
    @pytest.mark.parametrize("text", [
        "{}\n",
        "click\r\ncli-anything-inkstitch @ git+https://github.com/Eshu-Ruky/cli-anything-inkstitch@{}\r\n",
        "FROM python:3.12\nARG CLI_COMMIT={}\n",
        "other @ git+https://x/other@" + OTHER + "\ncli-anything-inkstitch @ git+https://x/y@{}\n",
    ])
    def test_moves_only_the_cli_commit(self, tmp_path, text):
        f = tmp_path / "pin"
        f.write_bytes(text.format(OLD).encode())
        cu.apply_pin(f, NEW)
        assert f.read_bytes() == text.format(NEW).encode()

    @pytest.mark.parametrize("text", ["", "cli-anything-inkstitch @ git+https://x/y@main", OLD[:7],
                                      f"{OLD}\n{OTHER}\n", "f" * 64])
    def test_refuses_what_is_not_one_full_commit(self, text):
        with pytest.raises(cu.UpdateError):
            cu.read_pin(text)

    def test_refuses_to_write_a_non_commit(self, pin):
        with pytest.raises(cu.UpdateError):
            cu.apply_pin(pin, "main")
        assert pin.read_text() == OLD + "\n"


class TestCheck:
    def test_new_cli_is_tested(self, github, pin):
        assert cu.check(REPO, pin)[0] == NEW

    def test_already_newest(self, github, pin):
        github.main = OLD
        assert cu.check(REPO, pin)[0] is None

    @pytest.mark.parametrize("status", ["behind", "diverged"])
    def test_never_moves_a_pin_that_is_not_behind_main(self, github, pin, status):
        github.status = status
        assert cu.check(REPO, pin)[0] is None

    def test_docs_and_tests_only(self, github, pin):
        github.files = ["docs/ROADMAP.md", "tests/test_x.py", "skills/x/SKILL.md"]
        assert cu.check(REPO, pin)[0] is None

    def test_a_cut_file_list_counts_as_a_change(self, github, pin):
        github.files = ["docs/x.md"] * cu.COMPARE_FILE_LIMIT
        assert cu.check(REPO, pin)[0] == NEW

    @pytest.mark.parametrize("checks", [
        [], [("completed", "success"), ("in_progress", None)],
        [("completed", "success"), ("completed", "failure")]])
    def test_waits_for_the_clis_own_tests(self, github, pin, checks):
        github.checks = checks
        assert cu.check(REPO, pin)[0] is None

    @pytest.mark.parametrize("state", ["open", "closed"])
    def test_offers_each_version_once(self, github, pin, state):
        github.pulls = [{"number": 1, "state": state, "body": cu.marker(NEW)}]
        assert cu.check(REPO, pin)[0] is None
        github.main = NEWER
        assert cu.check(REPO, pin)[0] == NEWER

    def test_an_undone_update_does_not_come_back(self, github, pin):
        github.pin_log = ["Undo it", f"Update\n\n{cu.marker(NEW)}"]
        assert cu.check(REPO, pin, go_live=True)[0] is None
        github.main = NEWER
        assert cu.check(REPO, pin, go_live=True)[0] == NEWER

    def test_go_live_takes_over_a_waiting_pull_request_but_not_a_closed_one(self, github, pin):
        github.pulls = [{"number": 1, "state": "open", "body": cu.marker(NEW)}]
        assert cu.check(REPO, pin, go_live=True)[0] == NEW
        github.pulls[0]["state"] = "closed"
        assert cu.check(REPO, pin, go_live=True)[0] is None

    def test_leaves_a_pull_request_edited_by_hand(self, github, pin):
        github.pulls = [{"number": 1, "state": "open", "body": cu.marker(OTHER)}]
        mine = {"commit": {"author": {"email": "me@example.test"}}, "parents": [1]}
        github.pull_commits.append({**mine, "parents": [1, 2]})  # the "Update branch" button
        assert cu.check(REPO, pin)[0] == NEW
        github.pull_commits.append(mine)
        assert cu.check(REPO, pin)[0] is None

    def test_a_failed_version_is_retried_only_after_closing_its_issue(self, github, pin):
        issue = cu.failed(REPO, NEW, RUN)
        assert cu.check(REPO, pin)[0] is None
        issue["state"] = "closed"
        assert cu.check(REPO, pin)[0] == NEW


class TestPropose:
    def remote_file(self):
        cu.git("fetch", "-q", "origin")
        return cu.git("show", f"origin/{cu.BRANCH}:cli-version.txt")

    def test_opens_one_pull_request_and_moves_it_on(self, github, project):
        cu.failed(REPO, OTHER, RUN)
        cu.propose(REPO, Path("cli-version.txt"), NEW, RUN)
        assert self.remote_file() == NEW
        assert cu.git("show", "origin/main:cli-version.txt") == OLD  # nothing went live
        assert [i["state"] for i in github.issues] == ["closed"]
        body = github.pulls[0]["body"]
        assert "\n- Better satins (7) by someone\n" in body and "Merge pull request" not in body

        cu.git("checkout", "-q", "main")  # the next run starts from a fresh checkout
        cu.propose(REPO, Path("cli-version.txt"), NEWER, RUN)
        assert self.remote_file() == NEWER
        assert len(github.pulls) == 1 and cu.marker(NEWER) in github.pulls[0]["body"]
        assert cu.git("rev-list", "--count", f"origin/main..origin/{cu.BRANCH}") == "1"

    def test_says_which_setting_is_off(self, github, project):
        github.may_open_pulls = False
        with pytest.raises(cu.UpdateError, match="Settings > Actions"):
            cu.propose(REPO, Path("cli-version.txt"), NEW, RUN)


class TestGoLive:
    def test_saves_to_main_without_a_pull_request(self, github, project, tmp_path):
        github.may_open_pulls = False
        github.pulls = [{"number": 1, "state": "open", "body": cu.marker(NEW)}]
        # someone else pushed after this checkout was made
        other = tmp_path / "other"
        subprocess.run(["git", "clone", "-q", str(tmp_path / "remote.git"), str(other)], check=True)
        (other / "page.html").write_text("hi")
        for cmd in (["add", "."], ["-c", "user.name=me", "-c", "user.email=me@example.test",
                                   "commit", "-q", "-m", "page"], ["push", "-q", "origin", "main"]):
            subprocess.run(["git", "-C", str(other), *cmd], check=True)

        cu.go_live(REPO, Path("cli-version.txt"), NEW, RUN, "deploy.yml")
        cu.git("fetch", "-q", "origin", "main")
        assert cu.git("show", "FETCH_HEAD:cli-version.txt") == NEW
        assert cu.git("show", "FETCH_HEAD:page.html") == "hi"
        assert cu.marker(NEW) in cu.git("log", "-1", "--format=%B", "FETCH_HEAD")
        assert github.pulls[0]["state"] == "closed"
        assert github.calls[-1][1].endswith("workflows/deploy.yml/dispatches")
        assert github.calls[-1][2] == {"ref": "main"}

    def test_a_refused_push_starts_no_deploy(self, github, project, tmp_path):
        hook = tmp_path / "remote.git" / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        with pytest.raises(cu.UpdateError, match="git push failed"):
            cu.go_live(REPO, Path("cli-version.txt"), NEW, RUN, "deploy.yml")
        assert not [c for c in github.calls if c[1].endswith("/dispatches")]


def test_a_new_failure_replaces_the_old_issue(github):
    cu.failed(REPO, OLD, RUN)
    cu.failed(REPO, NEW, RUN)
    assert [i["state"] for i in github.issues] == ["closed", "open"]


def test_check_writes_the_step_output(github, pin, tmp_path, monkeypatch):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    assert cu.main(["check", "--pin-file", str(pin)]) == 0
    assert out.read_text() == f"commit={NEW}\n"
    assert cu.main(["check", "--pin-file", str(tmp_path / "missing")]) == 1


def test_shipped_paths_cover_the_package():
    """A package outside SHIPPED would change without reaching any project."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    packages = json.loads(re.search(r"^packages = (\[.*\])$", text, re.M)[1])
    assert packages and all(p.startswith(cu.SHIPPED) for p in packages)
