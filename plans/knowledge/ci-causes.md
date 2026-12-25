# CI causes

One entry per live break. Each entry names the cause, the evidence, and the rule that stops it coming back.

## 2026-12-14 - no workflow at all, so a workflow-only change started no job (K-7 / P9) - StepOne

Cause (K-7): the repository had no file in `.github/workflows/`. No workflow can start on a change, so a change that touches only `.github/workflows/**` started no job on a pull request and no job on a push to `main`. That is the P9 gap.

Evidence: `git ls-files` at `1bbcc85` ("docs: add the MIT license") listed `LICENSE` only. The repository had 0 workflow files and 0 workflow runs.

Fix: add `.github/workflows/workflow-check.yml`. It runs on `pull_request` when `.github/workflows/**` changes, and on a push to `main` with the same path filter. It runs `scripts/check_workflows.py`, the same checker that pre-push-audit uses (rules P1-P8), over every file in `.github/workflows/`. The job is read-only (`permissions: contents: read`), has a 5 minute timeout, pins its action to a full commit SHA, and keys concurrency on `github.ref`, so a push run on `refs/heads/main` does not cancel a pull request run on `refs/pull/<number>/merge`.

Rule (P9): every repository needs one check that runs on a workflow-file change, on both the pull request and the main push. When you add a workflow or change its paths, confirm that a pull request touching only `.github/workflows/**` starts a job, and that the merge to `main` starts one too.

## 2026-12-16 - stale self-check template copies failed the canonical comparison (K-11) - pre-push-audit, Orca, VacuaInterval, automations

Cause (K-11): P22 now compares every repository's `.github/self-check/self_check.py` with the canonical `scripts/self_check.py` in this repository, and P22 also checks that each repository's `.github/workflows/self-check.yml` equals the workflow rendered from that template. Three repositories held copies that were older than the canonical file: the Orca copy was 30010 bytes, and the VacuaInterval and automations copies were 29630 bytes, against 29691 bytes for the canonical file. The difference was only in comments, except that Orca's copy and workflow still had an extra `push:` trigger and the matching `if:` condition. A copy of the canonical file alone would not have passed the render check either, because the committed `self-check.yml` files came from the older template. The nightly workflow checker therefore failed on main with three P22 findings.

Evidence: run 49691754159 (workflow `workflow checker`, job `check`, step `Check every repository`), commit 02cf1b17. The step reported stale copies of the template in `KingVacua/Orca/.github/self-check/self_check.py`, `KingVacua/VacuaInterval/.github/self-check/self_check.py` and `KingVacua/automations/.github/self-check/self_check.py`. Both the canonical file and the three copies define `workflow_text(cron, keepalive_cron)` and `NotFound`, so the canonical file did not change shape in a way that an old copy could never match; a byte diff showed the real differences in comments and (in Orca) the extra trigger. The known causes K-1 to K-10 do not fit this break: this was not a missing secret, a push race, or another workflow failure, and no repo-name line was in the diff, so ignoring a line would have weakened P22.

Fix: in each of the three repositories, the canonical `scripts/self_check.py` was copied verbatim over `.github/self-check/self_check.py`, and `.github/workflows/self-check.yml` was re-rendered from the canonical template with the two cron lines that repository already used (Orca: `9-54/15 * * * *` and `7 4 1 * *`; VacuaInterval and automations: `9,24,39,54 * * * *` and `8 4 1 * *`). The canonical file was not changed. One PR per repository (Orca #27, VacuaInterval #73, automations #19) was opened, passed every check, and was merged. With the copies in line, P22 reported 0 findings and the next workflow checker run on main passed.

Rule (K-11): when the canonical `scripts/self_check.py` changes, copy it to every repository's `.github/self-check/self_check.py` and re-render every `.github/workflows/self-check.yml` from the new canonical template in the same change, keeping each repository's own cron lines. Never edit the canonical file to match an old copy, and never weaken the comparison to hide a stale copy.

## 2026-12-19 - workflow checker crashed or passed on bad input (K-13) - StepOne

Cause (K-13): `scripts/check_workflows.py` opened workflow files as UTF-8 without handling decode or OS errors, so a non-UTF-8 or unreadable file raised a Python traceback and printed a local path. It followed symlinked workflow files and `.github/workflows` directories outside the repository, read files without a size bound, and silently overwrote duplicate YAML keys and duplicate step ids. Wrong-type `on`, `jobs`, `steps`, `with` and `defaults` fields, empty files, missing `jobs`, script paths outside the repository, untracked shell scripts and a failing `git` command could pass or skip P4 silently. Hostile file names and action text containing newlines could split or inject output lines.

Evidence: adversarial tests in `tests/test_hardening.py` against commit 8061329. Before the fix, non-UTF-8 input raised a traceback, duplicate keys and duplicate step ids returned `0 findings`, `../outside.sh` and untracked `helper.sh` returned `0 findings`, and a missing `git` made P4 skip. The shared hook and installer had the same three gaps found in the earlier audits: unknown arguments were not refused, a symlinked audit log was followed, JSON failure text was not escaped, and the installer followed symlinks and echoed local paths.

Fix: `scripts/check_workflows.py` now bounds reads to 1 MiB, refuses symlinks in workflow paths, decodes UTF-8 strictly, validates document structure and duplicate keys, reports duplicate step ids, flags outside or untracked scripts, fails plainly on `git` tool errors with a timeout, sanitizes labels and messages, sorts all findings deterministically, and prints one `Error:` line for bad input or tool failure. `hooks/pre-push-audit.sh` and `install.sh` got the same fixes as in the earlier repositories. Added `tests/test_hardening.py` (29 tests) and `docs/audits/stepone-hardening.md`.

Rule (K-13): when a checker reads repository files, bound every read, refuse symlinks and paths outside the repository, handle decode and tool failures with one plain `Error:` line and exit 1, reject duplicate keys and wrong-type fields, and keep every finding on one sanitized line with deterministic ordering. Add adversarial fixtures for empty, corrupt, non-UTF-8, oversized, symlinked, duplicate-key and outside-path input to the repository's tests.

## 2026-12-19 - workflow never ran on the files it checks (K-14) - StepOne

Cause (K-14): `.github/workflows/workflow-check.yml` triggered only on `.github/workflows/**` changes. A change to `scripts/check_workflows.py`, `hooks/pre-push-audit.sh`, `install.sh` or `tests/` started no CI job at all. PR #14 changed the checker, hook, installer and tests and had zero check runs; the merge to `main` at `2d79786` also started no run. The newest main run stayed at run `49734698899` from 2026-12-16. The workflow also ran only the checker, not the test suite.

Evidence: check runs for pull request head `170d49b` returned `total_count: 0`; workflow runs for merge commit `2d797860e80c94d9f1d898b0bdd94db39445610f` returned `total_count: 0`. The old trigger listed only `.github/workflows/**`.

Fix: widen both `pull_request.paths` and `push.paths` to include `.github/workflows/**`, `.github/workflows/workflow-check.yml`, `scripts/**`, `hooks/**`, `tests/**`, `install.sh` and `requirements*.txt`. Add `workflow_dispatch`. Keep the job name `check`, set `timeout-minutes: 10`, keep `permissions: contents: read` and the existing concurrency group, and pin `actions/checkout` to its full commit SHA. Add one step for `python3 scripts/check_workflows.py .` and one for `python3 -m unittest discover -s tests -p 'test_*.py'`. Add `tests/test_workflow_check.py` to read the workflow and fail when the trigger paths, checker step or test step disappear. A PR touching `scripts/` ran the job green, a deliberate unpinned-action workflow made it red, and the revert made it green again.

Rule (K-14): a workflow that checks code must also trigger on the files it checks and on its own file, on both pull requests and pushes to main, and it must run the tests that guard it. Add a test that reads the workflow and fails when the trigger paths or guarded steps go missing.

## 2026-12-25 - concurrency group keyed on the commit id cancelled nothing (K-104) - StepOne

Cause (K-104): `.github/workflows/workflow-check.yml` set `group: ${{ github.workflow }}-${{ github.ref }}-${{ github.sha }}` with `cancel-in-progress: true`. A new commit makes a new group, so an old pull request run was never cancelled and kept burning minutes after a new push. P74 requires the commit id in a ref-keyed group when `cancel-in-progress` is true, so the shape passed every rule and looked like cancellation was on.

Evidence: the P95 survey (`KingVacua/pre-push-audit` `docs/repo-process-audit.md`) listed 24 workflows across 15 repositories with this group, including this workflow; the yaml on main on 2026-12-25 showed the sha group with `cancel-in-progress: true`; the job only has `permissions: contents: read`.

Fix: use `group: ${{ github.workflow }}-${{ github.ref }}` with `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`. A new pull request push cancels the stale run on the same ref; a push to `main` or `workflow_dispatch` never cancels a run, so every main commit keeps its result. The job, its trigger paths, its steps and its checker all stay unchanged. Add `AGENTS.md` with the process rules and the local commands.

Rule (K-104): cancel stale runs with a workflow-and-ref group and `cancel-in-progress: ${{ github.event_name == 'pull_request' }}` on a read-only job; never put `github.sha` in the group together with `cancel-in-progress: true`, and never cancel a required check on `main`.
