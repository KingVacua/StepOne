# AGENTS.md - KingVacua/StepOne

## Process rules

- Work on a branch; never commit to `main`.
- Open a pull request; merge only when every job passed (green). Never merge red.
- Never weaken, skip or remove a check, a rule or a gate count.
- Leave deploy workflows, other workflows and branch protection alone unless the task names them.
- Add every CI cause or new rule to `plans/knowledge/ci-causes.md` in the same format as the existing entries (Cause, Evidence, Fix, Rule).
- No bypass, no token in argv, no force-push, no `--no-verify` in CI.

## Local checks before push

- Workflow rules P1-P9: `python3 scripts/check_workflows.py .`
- Tests: `python3 -m unittest discover -s tests -p 'test_*.py'`
- Audit: `bash hooks/pre-push-audit.sh --check`

## When a job fails

- Read the failing job log and the matching K entry in `plans/knowledge/ci-causes.md`; `docs/audits/stepone-hardening.md` shows the commands.
- Reproduce locally with the commands above, fix the cause, never silence the job, then push and wait for every job to pass.

## Required checks on main

- `check` (`.github/workflows/workflow-check.yml`).
