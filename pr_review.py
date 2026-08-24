#!/usr/bin/env python3
"""GitHub Actions entry point for AgentGuard pull-request reviews."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import agentguard


def sh(args: list[str], cwd: Path) -> str:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=True)
    return result.stdout


def github_comment(repository: str, pull_number: str, token: str, body: str) -> None:
    url = f"https://api.github.com/repos/{repository}/issues/{pull_number}/comments"
    payload = json.dumps({"body": body}).encode()
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "AgentGuard/0.1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status not in (200, 201):
            raise RuntimeError(f"GitHub comment failed with HTTP {response.status}")


def main() -> int:
    root = agentguard.repo_root(Path.cwd())
    base = os.environ["AG_BASE_SHA"]
    head = os.environ["AG_HEAD_SHA"]
    names = [x for x in sh(["git", "diff", "--name-only", f"{base}...{head}"], root).splitlines() if x]
    diff = sh(["git", "diff", f"{base}...{head}"], root)
    findings = agentguard.risk_findings(root, names, diff)
    data = {
        "version": agentguard.VERSION,
        "generated_at": agentguard.dt.datetime.now(agentguard.dt.timezone.utc).isoformat(),
        "repository": str(root),
        "changed_files": names,
        "risk_findings": findings,
        "tests": {"status": "not_run", "command": None, "exit_code": None, "output": "Tests are intentionally not run on untrusted pull-request code by this default workflow."},
        "status": "needs_review" if findings else "ready_for_review",
    }
    report = agentguard.render_report(data)
    Path("agentguard-pr-review.md").write_text(report)
    token = os.environ.get("GITHUB_TOKEN")
    repository = os.environ.get("GITHUB_REPOSITORY")
    pull_number = os.environ.get("AG_PULL_NUMBER")
    if token and repository and pull_number:
        try:
            github_comment(repository, pull_number, token, report)
        except urllib.error.HTTPError as exc:
            print(f"Could not post PR comment: HTTP {exc.code} {exc.reason}", file=sys.stderr)
            return 2
    print(report)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
