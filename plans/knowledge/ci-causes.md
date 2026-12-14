# CI causes

One entry per live break. Each entry names the cause, the evidence, and the rule that stops it coming back.

## 2026-12-14 - no workflow at all, so a workflow-only change started no job (K-7 / P9) - StepOne

Cause (K-7): the repository had no file in `.github/workflows/`. No workflow can start on a change, so a change that touches only `.github/workflows/**` started no job on a pull request and no job on a push to `main`. That is the P9 gap.

Evidence: `git ls-files` at `1bbcc85` ("docs: add the MIT license") listed `LICENSE` only. The repository had 0 workflow files and 0 workflow runs.

Fix: add `.github/workflows/workflow-check.yml`. It runs on `pull_request` when `.github/workflows/**` changes, and on a push to `main` with the same path filter. It runs `scripts/check_workflows.py`, the same checker that pre-push-audit uses (rules P1-P8), over every file in `.github/workflows/`. The job is read-only (`permissions: contents: read`), has a 5 minute timeout, pins its action to a full commit SHA, and keys concurrency on `github.ref`, so a push run on `refs/heads/main` does not cancel a pull request run on `refs/pull/<number>/merge`.

Rule (P9): every repository needs one check that runs on a workflow-file change, on both the pull request and the main push. When you add a workflow or change its paths, confirm that a pull request touching only `.github/workflows/**` starts a job, and that the merge to `main` starts one too.
