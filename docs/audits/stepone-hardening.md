# StepOne hardening audit

Date: 2026-12-19

Scope: first adversarial audit of `KingVacua/StepOne` (branch `main`, commit `8061329`). The repository is a workflow checker. `scripts/check_workflows.py` checks every `.github/workflows/*.yml` file against rules P1 to P9; it exits 0 when clean and 1 when it finds a problem. `hooks/pre-push-audit.sh` is the shared pre-push audit gate, `install.sh` installs it, and `.github/workflows/workflow-check.yml` runs the checker when a workflow file changes.

No check was weakened. Existing rule messages and thresholds are unchanged. The new 1 MiB workflow size limit and 300-character output text limit are safety bounds, listed below for Jermont.

| Risk | File | Fix | Test name | Result |
| --- | --- | --- | --- | --- |
| Bad or missing arguments show multi-line argparse text and unknown flags are parsed by argparse | `scripts/check_workflows.py` | Custom argument parser prints one `Error: usage: ...` line and exits 2 without echoing the bad flag | `test_bad_arguments_plain_error` | Pass |
| Missing repository path error echoed the full local absolute path and exited 2 | `scripts/check_workflows.py` | Print `Error: repository path is not a directory` only; exit 1 | `test_missing_repo_plain_error_without_local_path` | Pass |
| Non-UTF-8 workflow raised a Python traceback | `scripts/check_workflows.py` | Bounded binary read, strict UTF-8 decode, plain `Error: <label>: is not valid UTF-8`, exit 1 | `test_non_utf8_workflow_plain_error` | Pass |
| Empty workflow file and wrong-type `on`, `jobs`, `steps`, `with`, `defaults` fields passed or failed without a plain error | `scripts/check_workflows.py` | Structural validation rejects empty files and wrong-type fields with one `Error:` line, exit 1 | `test_empty_workflow_plain_error`, `test_wrong_type_fields_plain_error` | Pass |
| Duplicate YAML keys were overwritten silently | `scripts/check_workflows.py` | Custom YAML reader rejects duplicate keys with a plain error that does not echo the key value | `test_duplicate_keys_rejected_plainly` | Pass |
| Duplicate step `id` values were overwritten silently | `scripts/check_workflows.py` | P5 reports a duplicate step id finding | `test_duplicate_step_ids_flagged` | Pass |
| Symlinked workflow file was read from outside the repository | `scripts/check_workflows.py` | `lstat` check refuses symbolic-link workflow files with a plain error | `test_symlinked_workflow_file_refused` | Pass |
| Symlinked `.github` or `.github/workflows` directory was followed outside the repository | `scripts/check_workflows.py` | Check path parts for symbolic links before listing workflows | `test_symlinked_workflows_directory_refused` | Pass |
| Workflow files were read without a size bound | `scripts/check_workflows.py` | Reject files over 1 MiB before reading; read at most limit + 1 byte | `test_oversized_workflow_rejected_plainly` | Pass |
| Shell script path `../outside.sh` left the repository and passed silently | `scripts/check_workflows.py` | P4 finding for absolute or `..` script paths and paths resolving outside the repository | `test_outside_script_path_flagged_without_local_path` | Pass |
| Untracked shell script was skipped silently by P4 | `scripts/check_workflows.py` | P4 finding when a script exists but is not tracked in git | `test_untracked_shell_script_is_flagged` | Pass |
| Missing or failing `git` made P4 skip its check silently | `scripts/check_workflows.py` | `git_mode` uses a 15-second timeout and raises a plain error on tool failure; no local path echoed | `test_git_tool_failure_is_not_silent` | Pass |
| Hostile workflow file name with newline and injected text was echoed in finding labels | `scripts/check_workflows.py` | Safe label replaces unsafe path parts with `<unsafe name>` | `test_hostile_workflow_name_not_injected_into_output` | Pass |
| Hostile action text with a newline split one finding across lines | `scripts/check_workflows.py` | All finding messages and labels pass through `safe_text`, which escapes CR, LF and tab and bounds length | `test_hostile_action_text_stays_on_one_line` | Pass |
| Output ordering was not defined by all finding fields | `scripts/check_workflows.py` | Findings sort by label, line, rule and message; repeated concurrent runs are identical | `test_output_is_sorted_and_deterministic` | Pass |
| Shared hook accepted unknown arguments | `hooks/pre-push-audit.sh` | Unknown arguments print one `Error: usage: hooks/pre-push-audit.sh [--check]` line and exit 2 | `test_unknown_argument_refused_plainly` | Pass |
| Shared hook followed a symlinked audit log and wrote outside the repository | `hooks/pre-push-audit.sh` | Skip log write with a plain warning when the log path is a symbolic link | `test_log_symlink_not_written` | Pass |
| Shared hook used an invalid `TMPDIR` and failed with a raw `mktemp` error | `hooks/pre-push-audit.sh` | Print one `Error: cannot create temporary directory` line and exit 1 | `test_bad_tmpdir_gives_plain_error` | Pass |
| Shared hook wrote failure text into JSON log without escaping quotes, backslashes or newlines | `hooks/pre-push-audit.sh` | Escape backslash, double quote, newline, carriage return and tab in JSON failure text | `test_log_json_escapes_failure_text` | Pass |
| Shared installer overwrote symlinked hook and hooks directory targets | `install.sh` | Refuse symlinked hook, hooks directory and backup paths without touching targets | `test_install_refuses_symlink_hook_without_touching_target`, `test_install_refuses_symlink_hooks_directory` | Pass |
| Shared installer accepted extra arguments | `install.sh` | Reject extra arguments with usage and exit 2 | `test_install_rejects_extra_argument` | Pass |
| Shared installer echoed the full local source path when the hook was missing | `install.sh` | Print `error: hooks/pre-push-audit.sh not found` without a local path | `test_missing_source_error_does_not_echo_local_path` | Pass |
| Shared installer restored a symlinked backup during uninstall | `install.sh` | Only regular backup files are restored; install uses temp file then rename | `test_uninstall_does_not_restore_symlink_backup`, `test_install_and_status_in_temp_repo` | Pass |

Test command:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

Existing check command:

```bash
python3 scripts/check_workflows.py .
```

Both pass after the fixes: 29 tests OK and `0 findings`.

## For Jermont

- New safety bounds: workflow files over 1 MiB are refused, and finding text is truncated at 300 characters. Confirm or adjust these caps.
- No threshold, timeout or gate in the shared hook was changed.
- `.github/workflows/workflow-check.yml` still triggers only on `.github/workflows/**` changes and runs only `scripts/check_workflows.py .`. A change to `scripts/check_workflows.py`, `hooks/pre-push-audit.sh`, `install.sh` or `tests/test_hardening.py` starts no CI job. Decide whether to widen the path filters and add the tests to that workflow.
- Finding a duplicate step id is now a P5 finding and wrong-type or empty workflow input is a plain `Error:` exit 1. This does not change P1-P9 thresholds.
- Finding 3 from the `db-hygiene-audit` chat (syncing shared hook copies across repositories) belongs to the `pre-push-audit` chat, not this repository.
