# StepOne

This repository keeps GitHub workflow files correct.

- `scripts/check_workflows.py` checks every file in `.github/workflows/` against eight rules (P1 to P8). It prints one line for each problem, then a count. It exits 1 when it finds a problem, and 0 when the files are clean.
- `plans/knowledge/ci-causes.md` keeps one entry for each live CI break: the cause, the evidence, and the rule that stops it coming back.
- `.github/workflows/workflow-check.yml` runs the checker on a pull request and on a push to `main` when a workflow file changes.

The checker needs Python 3 only. It uses no other package.

```bash
python3 scripts/check_workflows.py .
```

License: MIT. See [LICENSE](LICENSE).
