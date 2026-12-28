#!/usr/bin/env python3
"""Keep a project's pinned CLI commit up to date (ROADMAP U-1).

Run by .github/workflows/update-cli.yml inside the project that uses the CLI, never
in this repository. Setup and behaviour: docs/auto-update/README.md. Standard library
plus `git` and `gh`, both of which GitHub's runners ship.

    cli_update.py check   --pin-file F     is there an update to test? (writes step outputs)
    cli_update.py apply   --pin-file F --commit SHA
    cli_update.py propose --pin-file F --commit SHA [--go-live] [--deploy-workflow W]
    cli_update.py failed  --commit SHA     tell the owner once, and do not test it again
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

CLI_REPO = "Eshu-Ruky/cli-anything-inkstitch"
CLI_BRANCH = "main"
# the code an installed CLI consists of (pyproject.toml, [tool.hatch.build.targets.wheel]);
# a commit that touches none of it changes nothing for a project. The wheel also carries
# skills/, but those are guides whose lessons file moves with nearly every merge: they
# come along with the next code change instead of asking for an update of their own.
SHIPPED = ("src/", "pyproject.toml")
BRANCH = LABEL = "cli-update"
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
SHA = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{40}(?![0-9a-fA-F])")
# the compare API lists at most this many files, without saying that it cut the list
COMPARE_FILE_LIMIT = 300
CHANGES_LISTED = 20


class UpdateError(Exception):
    """Something the owner has to fix; the message says what."""


class ApiError(UpdateError):
    pass


def gh(path: str, method: str = "GET", body: dict | None = None):
    cmd = ["gh", "api", path, "-X", method]
    if body is not None:
        cmd += ["--input", "-"]
    done = subprocess.run(cmd, input=json.dumps(body) if body is not None else None,
                          capture_output=True, text=True)
    if done.returncode:
        raise ApiError(f"GitHub refused {method} {path}: {(done.stderr or done.stdout).strip()}")
    return json.loads(done.stdout) if done.stdout.strip() else None


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    if done.returncode:
        raise UpdateError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


# --- the pin -----------------------------------------------------------------

def read_pin(text: str) -> str:
    """The pinned CLI commit in a file: a file with only the commit in it, a
    requirements line, a Dockerfile ARG. With several commits in the file, the one on
    a line that names the CLI."""
    found = set(SHA.findall(text))
    if len(found) > 1:
        found = {sha for line in text.splitlines() if "cli-anything-inkstitch" in line
                 for sha in SHA.findall(line)}
    if len(found) != 1:
        raise UpdateError(
            "The pin file must hold one full 40-character CLI commit"
            + (", but it has none." if not found else ", but it has several for the CLI."))
    return found.pop()


def apply_pin(path: Path, commit: str) -> None:
    if not SHA.fullmatch(commit):
        raise UpdateError(f"Not a full commit: {commit!r}")
    # bytes in, bytes out: line endings stay as they are
    text = path.read_bytes().decode("utf-8")
    path.write_bytes(text.replace(read_pin(text), commit).encode("utf-8"))


# --- what to do --------------------------------------------------------------

def marker(commit: str) -> str:
    return f"<!-- cli-update: {commit} -->"


def compare(old: str, new: str) -> dict:
    return gh(f"repos/{CLI_REPO}/compare/{old}...{new}")


def ships_changes(diff: dict) -> bool:
    files = diff.get("files") or []
    if len(files) >= COMPARE_FILE_LIMIT:
        return True
    names = [n for f in files for n in (f["filename"], f.get("previous_filename")) if n]
    return any(n.startswith(SHIPPED) for n in names)


def cli_ci_problem(commit: str) -> str | None:
    """Why the CLI's own tests do not vouch for this commit yet, or None."""
    runs = gh(f"repos/{CLI_REPO}/commits/{commit}/check-runs?per_page=100")["check_runs"]
    runs = [r for r in runs if r["app"]["slug"] == "github-actions"]
    if not runs or any(r["status"] != "completed" for r in runs):
        return "the CLI's own tests have not finished on it"
    if any(r["conclusion"] not in ("success", "skipped", "neutral") for r in runs):
        return "the CLI's own tests failed on it"
    return None


def update_pulls(repo: str) -> list[dict]:
    owner = repo.split("/")[0]
    return gh(f"repos/{repo}/pulls?head={owner}:{BRANCH}&state=all&per_page=100")


def failure_issues(repo: str) -> list[dict]:
    return gh(f"repos/{repo}/issues?labels={LABEL}&state=open&per_page=100")


def edited_by_hand(repo: str, pull: dict) -> bool:
    """Someone added their own commits to the update branch. Merges from the main
    branch (the "Update branch" button) do not count."""
    commits = gh(f"repos/{repo}/pulls/{pull['number']}/commits?per_page=100")
    return any(c["commit"]["author"]["email"] != BOT_EMAIL and len(c["parents"]) < 2
               for c in commits)


def check(repo: str, pin_file: Path) -> tuple[str | None, str]:
    """(commit to test or None, reason in words)."""
    old = read_pin(pin_file.read_text(encoding="utf-8"))
    new = gh(f"repos/{CLI_REPO}/commits/{CLI_BRANCH}")["sha"]
    short = new[:7]
    if old == new:
        return None, f"Already on the newest CLI ({short})."
    diff = compare(old, new)
    if diff["status"] != "ahead":
        return None, (f"The pinned commit {old[:7]} is not part of the CLI's {CLI_BRANCH} branch, "
                      "so it was pinned by hand. Left alone.")
    if not ships_changes(diff):
        return None, f"CLI {short} only changes docs, skills or tests. Nothing to update."
    problem = cli_ci_problem(new)
    if problem:
        return None, f"CLI {short} is waiting: {problem}."
    for pull in update_pulls(repo):
        if marker(new) in (pull.get("body") or ""):
            state = "is open" if pull["state"] == "open" else "was already merged or closed"
            return None, f"Pull request {pull['number']} for CLI {short} {state}."
        if pull["state"] == "open" and edited_by_hand(repo, pull):
            return None, (f"Pull request {pull['number']} has commits added by hand. "
                          "Merge or close it to get newer updates.")
    for issue in failure_issues(repo):
        if marker(new) in (issue.get("body") or ""):
            return None, (f"CLI {short} failed this project's tests (issue {issue['number']}). "
                          "Close the issue to try it again.")
    return new, f"CLI {short} is new. Testing it."


# --- telling the owner ---------------------------------------------------------

def change_list(diff: dict) -> str:
    """First line of each CLI commit, newest first. Merges are left out: theirs often
    names only the branch. No @ and no #: in the project's own repository they would
    notify people and link to its unrelated issues."""
    titles = [c["commit"]["message"].splitlines()[0] for c in diff["commits"] if len(c["parents"]) < 2]
    return "\n".join("- " + re.sub(r"[@#]", "", t) for t in reversed(titles[-CHANGES_LISTED:]))


def pull_body(old: str, new: str, run_url: str) -> str:
    changes = change_list(compare(old, new))
    return "\n\n".join(filter(None, [
        marker(new),
        f"Moves the embroidery CLI from `{old[:7]}` to `{new[:7]}`. "
        f"This project's sample tests [passed on it]({run_url}).",
        f"What changed in the CLI:\n\n{changes}" if changes else "",
        f"[All CLI changes](https://github.com/{CLI_REPO}/compare/{old}...{new})",
        "Merge to take the update. Close to skip it; the next CLI version gets a new pull request.",
    ]))


def close_failure_issues(repo: str, keep: int | None = None) -> None:
    for issue in failure_issues(repo):
        if issue["number"] != keep:
            gh(f"repos/{repo}/issues/{issue['number']}", "PATCH", {"state": "closed"})


def propose(repo: str, pin_file: Path, commit: str, run_url: str) -> dict:
    """Push the update branch and open its pull request, or move the open one on."""
    old = read_pin(pin_file.read_text(encoding="utf-8"))
    apply_pin(pin_file, commit)
    git("checkout", "-q", "-B", BRANCH)
    git("add", "--", str(pin_file))
    title = f"Update the embroidery CLI to {commit[:7]}"
    git("-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "commit", "-q", "-m", title)
    # the branch belongs to this script; check() stops when someone else committed to it
    git("push", "-q", "--force", "origin", f"HEAD:refs/heads/{BRANCH}")
    content = {"title": title, "body": pull_body(old, commit, run_url)}
    open_pull = next((p for p in update_pulls(repo) if p["state"] == "open"), None)
    if open_pull:
        pull = gh(f"repos/{repo}/pulls/{open_pull['number']}", "PATCH", content)
    else:
        base = gh(f"repos/{repo}")["default_branch"]
        try:
            pull = gh(f"repos/{repo}/pulls", "POST", {**content, "head": BRANCH, "base": base})
        except ApiError as e:
            if "not permitted to create" in str(e):
                raise UpdateError(
                    "GitHub Actions may not open pull requests here. Turn on Settings > Actions > "
                    "General > Allow GitHub Actions to create and approve pull requests.") from e
            raise
    close_failure_issues(repo)
    return pull


def go_live(repo: str, pull: dict, deploy_workflow: str, wait: float = 5) -> None:
    info = gh(f"repos/{repo}")
    method = next((m for m, key in (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"),
                                    ("rebase", "allow_rebase_merge")) if info.get(key)), "merge")
    head = git("rev-parse", "HEAD")  # merge exactly what was tested
    for attempt in range(5):  # GitHub needs a moment to work out that a new PR can merge
        try:
            gh(f"repos/{repo}/pulls/{pull['number']}/merge", "PUT",
               {"merge_method": method, "sha": head})
            break
        except ApiError:
            if attempt == 4:
                raise
            time.sleep(wait)
    if deploy_workflow:
        # a merge made with the workflow's own token starts no other workflow
        gh(f"repos/{repo}/actions/workflows/{deploy_workflow}/dispatches", "POST",
           {"ref": info["default_branch"]})


def failed(repo: str, commit: str, run_url: str) -> dict:
    issue = gh(f"repos/{repo}/issues", "POST", {
        "title": f"CLI update {commit[:7]} failed this project's tests",
        "labels": [LABEL],
        "body": "\n\n".join([
            marker(commit),
            f"This project stays on the CLI version it has. [See the failed run]({run_url}).",
            "The next CLI version is tested by itself. To try this one again, close this issue.",
        ])})
    close_failure_issues(repo, keep=issue["number"])
    return issue


def report(text: str, **outputs: str) -> None:
    print(text)
    for var, lines in (("GITHUB_STEP_SUMMARY", [text]),
                       ("GITHUB_OUTPUT", [f"{k}={v}" for k, v in outputs.items()])):
        if os.environ.get(var) and lines:
            with open(os.environ[var], "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["check", "apply", "propose", "failed"])
    p.add_argument("--pin-file", type=Path)
    p.add_argument("--commit")
    p.add_argument("--go-live", action="store_true")
    p.add_argument("--deploy-workflow", default="")
    a = p.parse_args(argv)
    if a.command != "failed" and not a.pin_file:
        p.error("--pin-file is required")
    if a.command != "check" and not a.commit:
        p.error("--commit is required")
    try:
        if a.pin_file and not a.pin_file.is_file():
            raise UpdateError(f"There is no pin file {a.pin_file}.")
        if a.command == "apply":
            apply_pin(a.pin_file, a.commit)
            return 0
        repo = os.environ["GITHUB_REPOSITORY"]
        run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}"
                   f"/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}")
        if a.command == "check":
            commit, reason = check(repo, a.pin_file)
            report(reason, commit=commit or "")
        elif a.command == "propose":
            pull = propose(repo, a.pin_file, a.commit, run_url)
            if a.go_live:
                go_live(repo, pull, a.deploy_workflow)
            report(f"{'Merged' if a.go_live else 'Ready to merge'}: {pull['html_url']}")
        else:
            report(f"Told the owner: {failed(repo, a.commit, run_url)['html_url']}")
    except UpdateError as e:
        print(f"::error::{str(e).replace(chr(10), ' ')}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
