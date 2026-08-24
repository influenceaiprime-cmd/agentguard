# AgentGuard

AgentGuard is a local-first safety and review tool for AI-assisted coding. It creates recoverable Git checkpoints, inspects changed files for high-risk patterns, runs a test command, and generates a Markdown approval report.

## What it does

AgentGuard is intentionally conservative. It does not generate code, place commits without being asked, connect to an exchange, upload source code, or claim that a change is secure. It helps a developer answer four questions: what changed, whether obvious risk signals are present, whether tests passed, and whether a human has reviewed the result.

## Requirements

- Python 3.10 or newer
- Git available on the command line
- An existing Git repository

The MVP uses only Python’s standard library.

## Usage

From inside a Git repository:

```bash
python /home/ubuntu/agentguard/agentguard.py --version
python /home/ubuntu/agentguard/agentguard.py checkpoint --label before-agent-task
python /home/ubuntu/agentguard/agentguard.py audit --test "python -m unittest discover -s tests -v" --output agentguard-report.md
python /home/ubuntu/agentguard/agentguard.py audit --json
```

The checkpoint command creates a Git commit only when there are working-tree changes. The audit command returns exit code 0 when the repository is ready for review, 1 when risk findings or test failures require review, and 2 when AgentGuard itself cannot run.

## Important limitations

The risk rules are heuristics. They can miss vulnerabilities and can produce false positives. The report is not a security audit, code-quality guarantee, compliance certification, or replacement for human review and dedicated security testing. Test commands are executed with the shell, so only run commands you trust.

## Roadmap

The next improvements should be a configurable policy file, secret scanning with allowlists, structured test results, GitHub pull-request comments, provider-neutral usage logging where an API exposes it, and a web dashboard only after the command-line workflow is validated with real developers.
