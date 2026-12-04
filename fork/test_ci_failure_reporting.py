"""CI diagnostics must preserve passing and failing server-suite exit codes."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.name == 'nt', 'the workflow runs in Bash on Linux')
class FailureReporting(unittest.TestCase):
    def run_step(self, exit_code):
        workflow = yaml.safe_load((ROOT / '.github/workflows/terminal-minimal-server.yml').read_text())
        step = next(s for s in workflow['jobs']['fake-engine']['steps']
                    if s.get('name') == 'Run full server suite with explicit legacy-fixture opt-out')
        with tempfile.TemporaryDirectory(prefix='ci diagnostic ') as temp:
            python = Path(temp) / 'strata-runtime-venv/bin/python'
            python.parent.mkdir(parents=True)
            python.write_text('#!/bin/sh\necho "synthetic server test output"\nexit ' + str(exit_code) + '\n')
            python.chmod(0o700)
            return subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', step['run']],
                                  env={**os.environ, 'RUNNER_TEMP': temp,
                                       'PATH': str(Path(sys.executable).parent) + os.pathsep + os.environ.get('PATH', '')}, capture_output=True, text=True)

    def test_runner_is_installed_after_the_minimal_runtime_smoke(self):
        workflow = yaml.safe_load((ROOT / '.github/workflows/terminal-minimal-server.yml').read_text())
        steps = workflow['jobs']['fake-engine']['steps']
        names = [s.get('name') for s in steps]
        smoke = names.index('Check fake-engine serving without terminal packages')
        install = names.index('Install test-only runner after minimal-runtime checks')
        full = names.index('Run full server suite with explicit legacy-fixture opt-out')
        self.assertLess(smoke, install)
        self.assertLess(install, full)
        self.assertIn('pytest==9.2.0', steps[install]['run'])
        self.assertIn('-m pytest terminal/serve', steps[full]['run'])

    def test_failure_retains_exit_code_and_emits_annotation(self):
        result = self.run_step(7)
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn('::error title=Server regression failure::synthetic server test output', result.stdout)

    def test_success_emits_no_error_annotation(self):
        result = self.run_step(0)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('::error', result.stdout)


if __name__ == '__main__':
    unittest.main()
