"""Guard the workflow-check triggers and commands."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHECKER = REPO / 'scripts' / 'check_workflows.py'
WORKFLOW = REPO / '.github' / 'workflows' / 'workflow-check.yml'
REQUIRED_PATHS = {
    '.github/workflows/**',
    '.github/workflows/workflow-check.yml',
    'scripts/**',
    'hooks/**',
    'tests/**',
    'install.sh',
    'requirements*.txt',
}
CHECKER_COMMAND = 'python3 scripts/check_workflows.py .'
TEST_COMMAND = "python3 -m unittest discover -s tests -p 'test_*.py'"


def load_checker():
    spec = importlib.util.spec_from_file_location('check_workflows_for_test', CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WorkflowCheckConfigTests(unittest.TestCase):
    def setUp(self):
        checker = load_checker()
        self.data = checker.load_yaml(WORKFLOW.read_text(encoding='utf-8')).data

    def test_triggers_cover_the_files_that_are_checked(self):
        on = self.data.get('on')
        self.assertIsInstance(on, dict)
        self.assertIn('workflow_dispatch', on)
        for event in ('pull_request', 'push'):
            self.assertIn(event, on)
            if event == 'pull_request':
                node = on[event]
                self.assertFalse(
                    isinstance(node, dict) and ('paths' in node or 'paths-ignore' in node),
                    'pull_request must run on every pull request so the required check reports',
                )
                continue
            paths = on[event].get('paths')
            self.assertIsInstance(paths, list)
            missing = REQUIRED_PATHS - set(paths)
            self.assertFalse(missing, 'missing trigger paths for %s: %s' % (event, sorted(missing)))
        self.assertIn('main', on['push'].get('branches', []))

    def test_check_job_runs_checker_and_tests(self):
        jobs = self.data.get('jobs')
        self.assertIsInstance(jobs, dict)
        self.assertIn('check', jobs)
        job = jobs['check']
        self.assertEqual(job.get('timeout-minutes'), '10')
        self.assertEqual(self.data.get('permissions'), {'contents': 'read'})
        steps = job.get('steps')
        self.assertIsInstance(steps, list)
        runs = [step.get('run') for step in steps if isinstance(step, dict)]
        self.assertIn(CHECKER_COMMAND, runs)
        self.assertIn(TEST_COMMAND, runs)
        for step in steps:
            if isinstance(step, dict) and 'uses' in step:
                uses = step['uses']
                self.assertIsInstance(uses, str)
                self.assertRegex(uses, r'@[0-9a-f]{40}$')


if __name__ == '__main__':
    unittest.main()
