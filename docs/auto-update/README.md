# Keeping a project on the newest CLI

A project pins one CLI commit, so a CLI change cannot break it unasked. This setup looks for a newer
commit, runs the project's own sample tests on it, and opens a pull request that waits for you.
It is for private use: nothing is published, and the CLI is installed from GitHub.

## Add it to a project

1. **Pin the CLI.** Keep the full 40-character commit in one file. Any of these works:
   - a file with only the commit in it, such as `cli-version.txt`
   - a `requirements.txt` line: `cli-anything-inkstitch @ git+https://github.com/Eshu-Ruky/cli-anything-inkstitch@<commit>`
   - a Dockerfile line: `ARG CLI_COMMIT=<commit>`
2. **Have a sample test.** One command that installs the pinned CLI and makes a few real designs. It
   runs on Ubuntu 24.04, gets the new commit as `$CLI_COMMIT`, and must fail when a design is wrong.
   Check the stitches, not only the exit code. If it needs Ink/Stitch, copy the install step of the
   `test-engine` job in this repository's `ci.yml`, or build the project's Docker image and run the samples
   in it. Set `sample-files` to keep the previews it makes: they are on the test run's page for 14 days,
   and the pull request links to that page.
3. **Copy [`cli-update.yml`](cli-update.yml)** to `.github/workflows/` and set `pin-file` and `test-command`.
4. **Let it open pull requests:** Settings > Actions > General > "Allow GitHub Actions to create and
   approve pull requests".
5. **Try it** with the "Run workflow" button, then remove the `#` signs in front of `schedule`.

## What it does

| Situation | Result |
|---|---|
| Newer CLI, sample tests pass | One pull request, listing what changed. A later CLI moves the same pull request on. |
| Sample tests fail | One issue, and the project keeps its version. That CLI is not tested again until you close the issue. |
| You close the pull request | That CLI version is skipped. The next one gets a new pull request. |
| You commit to the pull request | It is left alone until you merge or close it. |
| CLI change touches only docs, skills or tests | Nothing. |
| CLI's own tests are running or failed | Nothing yet; it looks again next time. |
| Pinned commit is not on CLI `main` | Nothing: you pinned it by hand. |

## Going live without waiting

Set `go-live: true` and an update that passes the sample tests is saved straight to the main branch, with
no pull request. Step 4 above is then not needed. The sample tests are the only check, so switch it on only
where they are good. To undo an update, revert its commit: that CLI version is not taken again, the next one is.

A host that watches the repository, such as Google Cloud Run with "Connect to repo", deploys the update by
itself. If the project deploys from a GitHub workflow, set `deploy-workflow` and allow `actions: write`:
GitHub starts no workflow for a push made by another workflow. That deploy workflow needs a
`workflow_dispatch` trigger.

If the main branch is protected so that nobody can push to it, go-live cannot save the update and the run fails.

## Good to know

- Merging changes the pin in the repository. If you deploy the project by hand, the new CLI is live only
  after your next deploy.
- The project's other checks wait on the update pull request until you press "Approve workflows to run".
  GitHub does this for pull requests opened by a workflow. The sample tests have already run by then.
- In a public repository GitHub switches a schedule off after 60 days without activity. The Actions tab
  shows a button to turn it back on.
- The new CLI is tested in a job that can only read the project. Only the jobs that open the pull request
  or the issue can write.
- Projects use this repository's `update-cli.yml` from `main`, so a fix here reaches all of them. Keep
  its name and inputs stable.

## Why not Renovate

[Renovate](https://docs.renovatebot.com/modules/datasource/git-refs/) can follow the newest commit of a
branch and open the same kind of pull request. But it would open one for every CLI commit, docs included,
it does not check that the CLI's own tests passed, and it still needs the sample tests as a separate
workflow. Its hosted app is also one more service with write access to the projects. It is the better
choice if a project should have all its other dependencies updated too.
