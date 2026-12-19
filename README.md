# StepOne

This repository keeps GitHub workflow files correct.

- `scripts/check_workflows.py` checks every file in `.github/workflows/` against nine rules (P1 to P9). It prints one line for each problem, then a count. It exits 1 when it finds a problem, and 0 when the files are clean.
- `plans/knowledge/ci-causes.md` keeps one entry for each live CI break: the cause, the evidence, and the rule that stops it coming back.
- `.github/workflows/workflow-check.yml` runs the checker and the test suite on a pull request and on a push to `main` when a workflow, script, hook, test, installer or requirements file changes. It also runs on manual dispatch.

## The nine rules

The checker looks for these mistakes:

- **P1** A check must match a marker, not exact content text.
- **P2** Every `uses:` action must be pinned to a full 40-character commit SHA.
- **P3** Every pip requirement must be pinned with `==`.
- **P4** Every shell script a workflow runs must be mode 100755 in git.
- **P5** A later step that needs an earlier step must check that it ran.
- **P6** A test job must run where its package is importable.
- **P7** A `paths:` filter must include the test files it gates.
- **P8** A step that needs a token must fail when the token is empty.
- **P9** A change that touches only `.github/workflows/**` must start a job on a pull request and on a direct push to `main`.

## Run it

The checker needs Python 3 only. It uses no other package.

```bash
python3 scripts/check_workflows.py .
```

License: MIT. See [LICENSE](LICENSE).
