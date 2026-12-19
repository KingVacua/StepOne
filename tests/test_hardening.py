"""Adversarial tests for StepOne workflow checker, hook and installer."""

from __future__ import annotations

import concurrent.futures
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHECKER = REPO / 'scripts' / 'check_workflows.py'
HOOK = REPO / 'hooks' / 'pre-push-audit.sh'
INSTALL = REPO / 'install.sh'

VALID_WORKFLOW = """name: ok
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
"""


def env_for(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env['TMPDIR'] = str(root / 'tmp')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    (root / 'tmp').mkdir(parents=True, exist_ok=True)
    return env


def run_cmd(args: list[str], cwd: Path, *, env: dict[str, str] | None = None):
    return subprocess.run(args, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=30)


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        (self.repo / '.github' / 'workflows').mkdir(parents=True)
        self.env = env_for(self.root)
        self.addCleanup(self.tmp.cleanup)

    def write_workflow(self, name: str, text: str) -> Path:
        path = self.repo / '.github' / 'workflows' / name
        path.write_text(text, encoding='utf-8')
        return path

    def run_checker(self, *args: str, env: dict[str, str] | None = None):
        return run_cmd([sys.executable, str(CHECKER), str(self.repo), *args],
                       self.root, env=env or self.env)

    def test_current_repo_passes(self):
        result = run_cmd([sys.executable, str(CHECKER), str(REPO)], self.root, env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 findings', result.stdout)

    def test_valid_fixture_passes(self):
        self.write_workflow('ok.yml', VALID_WORKFLOW)
        result = self.run_checker()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 findings', result.stdout)

    def test_bad_arguments_plain_error(self):
        for args in ([], ['--bad-SECRET=1']):
            with self.subTest(args=args):
                result = run_cmd([sys.executable, str(CHECKER), *args], self.root, env=self.env)
                combined = result.stdout + result.stderr
                self.assertEqual(result.returncode, 2, combined)
                self.assertEqual(len(combined.strip().splitlines()), 1, combined)
                self.assertTrue(combined.strip().startswith('Error:'), combined)
                self.assertIn('usage:', combined)
                self.assertNotIn('SECRET', combined)
                self.assertNotIn('Traceback', combined)

    def test_missing_repo_plain_error_without_local_path(self):
        missing = self.root / 'missing-repo'
        result = run_cmd([sys.executable, str(CHECKER), str(missing)], self.root, env=self.env)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_non_utf8_workflow_plain_error(self):
        (self.repo / '.github' / 'workflows' / 'bad.yml').write_bytes(b'\xff\xfe')
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('bad.yml', combined)
        self.assertIn('UTF-8', combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_empty_workflow_plain_error(self):
        self.write_workflow('empty.yml', '')
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('empty.yml', combined)
        self.assertNotIn('Traceback', combined)

    def test_wrong_type_fields_plain_error(self):
        cases = [
            ('jobs-list.yml', 'name: x\non: [push, pull_request]\njobs: []\n'),
            ('steps-string.yml', 'name: x\non: [push, pull_request]\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps: bad\n'),
            ('job-list.yml', 'name: x\non: [push, pull_request]\njobs:\n  j: []\n'),
            ('missing-jobs.yml', 'name: x\non: [push, pull_request]\n'),
            ('bad-paths.yml', 'name: x\non:\n  push:\n    paths: nope\n  pull_request:\n    paths: [\'.github/workflows/**\']\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps: []\n'),
            ('bad-with.yml', 'name: x\non: [push, pull_request]\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262\n        with: []\n'),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                wf = self.repo / '.github' / 'workflows' / name
                wf.write_text(text, encoding='utf-8')
                result = self.run_checker()
                combined = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, combined)
                self.assertTrue(combined.strip().startswith('Error:'), combined)
                self.assertEqual(len(combined.strip().splitlines()), 1, combined)
                self.assertNotIn('Traceback', combined)
                wf.unlink()

    def test_duplicate_keys_rejected_plainly(self):
        self.write_workflow('dup.yml', 'name: a\nname: b\non: [push, pull_request]\njobs: {}\n')
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('duplicate key', combined)
        self.assertNotIn('Traceback', combined)

    def test_duplicate_step_ids_flagged(self):
        self.write_workflow('dupid.yml', """name: w
on: [push, pull_request]
jobs:
  j:
    runs-on: ubuntu-latest
    steps:
      - id: x
        run: echo 1
      - id: x
        run: echo 2
""")
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('P5', combined)
        self.assertIn('duplicate step id', combined)
        self.assertNotIn('Traceback', combined)

    def test_symlinked_workflow_file_refused(self):
        outside = self.root / 'outside'
        outside.mkdir()
        target = outside / 'evil.yml'
        target.write_text(VALID_WORKFLOW, encoding='utf-8')
        link = self.repo / '.github' / 'workflows' / 'link.yml'
        link.symlink_to(target)
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('symbolic link', combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_symlinked_workflows_directory_refused(self):
        outside = self.root / 'outside-workflows'
        outside.mkdir()
        (outside / 'evil.yml').write_text(VALID_WORKFLOW, encoding='utf-8')
        wf = self.repo / '.github' / 'workflows'
        wf.rmdir()
        wf.symlink_to(outside, target_is_directory=True)
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('symbolic link', combined)
        self.assertNotIn('Traceback', combined)

    def test_oversized_workflow_rejected_plainly(self):
        text = VALID_WORKFLOW + ('#' * (1024 * 1024 + 1))
        self.write_workflow('big.yml', text)
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('too large', combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_outside_script_path_flagged_without_local_path(self):
        (self.root / 'outside.sh').write_text('#!/bin/sh\n', encoding='utf-8')
        self.write_workflow('out.yml', """name: w
on: [push, pull_request]
jobs:
  j:
    runs-on: ubuntu-latest
    steps:
      - run: bash ../outside.sh
""")
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('P4', combined)
        self.assertIn('leaves the repository', combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_untracked_shell_script_is_flagged(self):
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, env=self.env)
        (self.repo / 'helper.sh').write_text('#!/bin/sh\n', encoding='utf-8')
        self.write_workflow('helper.yml', """name: w
on: [push, pull_request]
jobs:
  j:
    runs-on: ubuntu-latest
    steps:
      - run: bash helper.sh
""")
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('P4', combined)
        self.assertNotIn('Traceback', combined)

    def test_git_tool_failure_is_not_silent(self):
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, env=self.env)
        (self.repo / 'helper.sh').write_text('#!/bin/sh\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(self.repo), 'add', 'helper.sh'], check=True, env=self.env)
        self.write_workflow('helper.yml', """name: w
on: [push, pull_request]
jobs:
  j:
    runs-on: ubuntu-latest
    steps:
      - run: bash helper.sh
""")
        empty_bin = self.root / 'empty-bin'
        empty_bin.mkdir()
        env = dict(self.env)
        env['PATH'] = str(empty_bin)
        result = self.run_checker(env=env)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_hostile_workflow_name_not_injected_into_output(self):
        self.write_workflow('evil\nINJECTED.yml', VALID_WORKFLOW.replace('11d5960a326750d5838078e36cf38b85af677262', 'v4'))
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertNotIn('INJECTED', combined)
        self.assertNotIn('Traceback', combined)

    def test_hostile_action_text_stays_on_one_line(self):
        self.write_workflow('hostile.yml', """name: w
on: [push, pull_request]
jobs:
  j:
    runs-on: ubuntu-latest
    steps:
      - uses: "actions/checkout@v4\\nINJECTED@main"
""")
        result = self.run_checker()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        lines = combined.strip().splitlines()
        self.assertGreaterEqual(len(lines), 2)
        for line in lines[:-1]:
            self.assertTrue(line.startswith('repo/.github/workflows/hostile.yml:'), line)
        self.assertIn('findings', lines[-1])
        self.assertNotIn('Traceback', combined)

    def test_output_is_sorted_and_deterministic(self):
        self.write_workflow('b.yml', VALID_WORKFLOW.replace('11d5960a326750d5838078e36cf38b85af677262', 'v4'))
        self.write_workflow('a.yml', VALID_WORKFLOW.replace('11d5960a326750d5838078e36cf38b85af677262', 'v3'))

        def call():
            result = self.run_checker()
            return result.returncode, result.stdout, result.stderr

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            outputs = list(pool.map(lambda _: call(), range(4)))
        self.assertEqual(outputs[0][0], 1)
        self.assertTrue(all(item == outputs[0] for item in outputs), outputs)
        finding_lines = [line for line in outputs[0][1].splitlines() if line.startswith('repo/.github/workflows/')]
        self.assertEqual(finding_lines, sorted(finding_lines))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.env = env_for(self.root)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, env=self.env)
        self.addCleanup(self.tmp.cleanup)

    def run_install(self, *args: str, script: Path | None = None):
        return run_cmd(['bash', str(script or INSTALL), *args], self.repo, env=self.env)

    def test_install_and_status_in_temp_repo(self):
        result = self.run_install('install')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        hook = self.repo / '.git' / 'hooks' / 'pre-push'
        self.assertTrue(hook.is_file())
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertEqual(hook.read_bytes(), HOOK.read_bytes())
        leftovers = [p.name for p in (self.repo / '.git' / 'hooks').iterdir() if p.name.startswith('.pre-push.')]
        self.assertEqual(leftovers, [])
        status = self.run_install('status')
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn('installed:', status.stdout)

    def test_install_refuses_symlink_hook_without_touching_target(self):
        outside = self.root / 'outside'
        outside.mkdir()
        victim = outside / 'victim'
        victim.write_text('KEEP_ME\n', encoding='utf-8')
        hooks = self.repo / '.git' / 'hooks'
        hooks.mkdir(parents=True, exist_ok=True)
        hook = hooks / 'pre-push'
        if hook.exists() or hook.is_symlink():
            hook.unlink()
        hook.symlink_to(victim)
        result = self.run_install('install')
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn('symbolic link', combined)
        self.assertEqual(victim.read_text(encoding='utf-8'), 'KEEP_ME\n')
        self.assertTrue(hook.is_symlink())
        self.assertEqual(list(hooks.glob('pre-push.backup.*')), [])

    def test_install_refuses_symlink_hooks_directory(self):
        outside = self.root / 'outside-hooks'
        outside.mkdir()
        hooks = self.repo / '.git' / 'hooks'
        if hooks.is_symlink() or hooks.is_file():
            hooks.unlink()
        elif hooks.is_dir():
            for child in hooks.iterdir():
                child.unlink()
            hooks.rmdir()
        hooks.symlink_to(outside, target_is_directory=True)
        result = self.run_install('install')
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn('symbolic link', combined)
        self.assertFalse((outside / 'pre-push').exists())

    def test_install_rejects_extra_argument(self):
        result = self.run_install('install', 'extra')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, combined)
        self.assertIn('usage:', combined)
        self.assertFalse((self.repo / '.git' / 'hooks' / 'pre-push').exists())

    def test_missing_source_error_does_not_echo_local_path(self):
        tool = self.root / 'tool'
        tool.mkdir()
        copied = tool / 'install.sh'
        copied.write_text(INSTALL.read_text(encoding='utf-8'), encoding='utf-8')
        result = self.run_install('install', script=copied)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('not found', combined)
        self.assertNotIn(str(self.root), combined)
        self.assertNotIn('Traceback', combined)

    def test_uninstall_does_not_restore_symlink_backup(self):
        hooks = self.repo / '.git' / 'hooks'
        hooks.mkdir(parents=True, exist_ok=True)
        (hooks / 'pre-push').write_text('# old hook\n', encoding='utf-8')
        outside = self.root / 'outside'
        outside.mkdir()
        victim = outside / 'victim'
        victim.write_text('EVIL_BACKUP\n', encoding='utf-8')
        (hooks / 'pre-push.backup.20260101000000').symlink_to(victim)
        result = self.run_install('uninstall')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertFalse((hooks / 'pre-push').exists())
        self.assertEqual(victim.read_text(encoding='utf-8'), 'EVIL_BACKUP\n')


class HookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.env = env_for(self.root)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, env=self.env)
        subprocess.run(
            ['git', '-C', str(self.repo), '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
             'commit', '--allow-empty', '-q', '-m', 'init'],
            check=True, env=self.env,
        )
        self.addCleanup(self.tmp.cleanup)

    def run_hook(self, *args: str, env: dict[str, str] | None = None):
        return run_cmd(['bash', str(HOOK), *args], self.repo, env=env or self.env)

    def test_unknown_argument_refused_plainly(self):
        result = self.run_hook('--bogus-SECRET=1')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertIn('usage:', combined)
        self.assertNotIn('SECRET', combined)
        self.assertNotIn('audit summary', combined)

    def test_log_symlink_not_written(self):
        outside = self.root / 'outside'
        outside.mkdir()
        victim = outside / 'victim'
        victim.write_text('KEEP_LOG\n', encoding='utf-8')
        (self.repo / '.git' / 'pre-push-audit.log').symlink_to(victim)
        env = dict(self.env)
        env['PRE_PUSH_AUDIT_SKIP_TESTS'] = '1'
        env['PRE_PUSH_AUDIT_SKIP_LINT'] = '1'
        result = self.run_hook('--check', env=env)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn('symbolic link', combined)
        self.assertEqual(victim.read_text(encoding='utf-8'), 'KEEP_LOG\n')
        self.assertNotIn('Traceback', combined)

    def test_bad_tmpdir_gives_plain_error(self):
        env = dict(self.env)
        env['TMPDIR'] = str(self.root / 'missing-tmp')
        env['PRE_PUSH_AUDIT_SKIP_TESTS'] = '1'
        env['PRE_PUSH_AUDIT_SKIP_LINT'] = '1'
        result = self.run_hook('--check', env=env)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('mktemp', combined)
        self.assertNotIn('audit summary', combined)

    def test_log_json_escapes_failure_text(self):
        head = subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], check=True,
                              capture_output=True, text=True, env=self.env).stdout.strip()
        line = 'refs/heads/evil"name %s refs/heads/evil"name %s\n' % (head, '1' * 40)
        env = dict(self.env)
        env['PRE_PUSH_AUDIT_SKIP_TESTS'] = '1'
        env['PRE_PUSH_AUDIT_SKIP_LINT'] = '1'
        env['PRE_PUSH_AUDIT_SKIP_GODOT'] = '1'
        result = subprocess.run(['bash', str(HOOK)], cwd=str(self.repo), env=env, input=line,
                                capture_output=True, text=True, timeout=30)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        log = self.repo / '.git' / 'pre-push-audit.log'
        self.assertTrue(log.is_file(), combined)
        entries = [json.loads(item) for item in log.read_text(encoding='utf-8').splitlines() if item.strip()]
        self.assertEqual(len(entries), 1, entries)
        self.assertEqual(entries[0]['result'], 'blocked')
        self.assertIn('evil"name', entries[0]['fails'][0])

    def test_symlinked_config_not_sourced(self):
        outside = self.root / 'outside'
        outside.mkdir()
        victim = self.root / 'config-ran'
        script = outside / 'config.sh'
        script.write_text(f'touch "{victim}"\n', encoding='utf-8')
        script.chmod(0o644)
        (self.repo / '.pre-push-audit.conf').symlink_to(script)
        env = dict(self.env)
        env['PRE_PUSH_AUDIT_SKIP_TESTS'] = '1'
        env['PRE_PUSH_AUDIT_SKIP_LINT'] = '1'
        result = self.run_hook('--check', env=env)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertFalse(victim.exists())
        self.assertIn('world-writable', combined)


if __name__ == '__main__':
    unittest.main()
