import tempfile
import unittest
from pathlib import Path

import agentguard


class AgentGuardTests(unittest.TestCase):
    def test_secret_and_auth_findings(self):
        findings = agentguard.risk_findings(
            Path('/tmp/repo'),
            ['src/auth.py'],
            "api_key = '123456789abcdef'\n"
        )
        rules = {item['rule'] for item in findings}
        self.assertIn('secret', rules)
        self.assertIn('auth_change', rules)

    def test_report_contains_review_checklist(self):
        data = {
            'generated_at': '2026-01-01T00:00:00+00:00',
            'repository': '/tmp/repo',
            'status': 'ready_for_review',
            'changed_files': ['app.py'],
            'risk_findings': [],
            'tests': {'status': 'passed', 'command': 'python -m unittest', 'output': 'ok'},
        }
        report = agentguard.render_report(data)
        self.assertIn('Approval checklist', report)
        self.assertIn('app.py', report)
        self.assertIn('ready_for_review', report)

    def test_no_test_command(self):
        result = agentguard.run_tests(Path('/tmp/repo'), None)
        self.assertEqual(result['status'], 'not_run')


if __name__ == '__main__':
    unittest.main()
