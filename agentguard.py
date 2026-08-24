#!/usr/bin/env python3
"""AgentGuard: local-first safety checks for AI-assisted coding workflows."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

VERSION = "0.1.0"

RISK_RULES = [
    ("secret", re.compile(r"(?i)(api[_-]?key|secret|password|token|private[_-]?key)\s*[:=]\s*['\"][^'\"]{8,}['\"]"), "Possible secret or credential in changed code"),
    ("destructive_sql", re.compile(r"(?i)\b(drop\s+table|truncate\s+table|delete\s+from)\b"), "Destructive SQL operation detected"),
    ("destructive_shell", re.compile(r"(?i)\b(rm\s+-rf|format\s+disk|mkfs\b)"), "Destructive shell command detected"),
    ("auth_change", re.compile(r"(?i)(auth|permission|role|acl|oauth|jwt|login|middleware)"), "Authentication or authorization-related file/change"),
    ("schema_change", re.compile(r"(?i)(migration|schema|alembic|prisma|drizzle|alter\s+table)"), "Database schema or migration-related change"),
    ("dependency_change", re.compile(r"(^|/)(package(-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|requirements\.txt|pyproject\.toml|poetry\.lock|go\.mod|Cargo\.toml)$"), "Dependency manifest changed"),
    ("workflow_change", re.compile(r"(^|/)\.github/workflows/|(^|/)Dockerfile|docker-compose|(^|/)Makefile$"), "Build, CI, or deployment workflow changed"),
]


def run(cmd: list[str], cwd: Path, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, check=check)


def repo_root(path: Path) -> Path:
    result = run(["git", "rev-parse", "--show-toplevel"], path)
    if result.returncode != 0:
        raise RuntimeError("Not inside a Git repository")
    return Path(result.stdout.strip())


def git(path: Path, *args: str) -> str:
    result = run(["git", *args], path)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def now_id() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def checkpoint(path: Path, label: str) -> dict[str, str]:
    root = repo_root(path)
    status = git(root, "status", "--porcelain")
    if not status.strip():
        return {"status": "unchanged", "message": "No working-tree changes to checkpoint."}
    git(root, "add", "-A")
    message = f"agentguard checkpoint: {label} ({now_id()})"
    result = run(["git", "commit", "-m", message], root)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Checkpoint commit failed")
    return {"status": "created", "message": message, "commit": git(root, "rev-parse", "HEAD").strip()}


def changed_files(root: Path) -> list[str]:
    result = run(["git", "diff", "--name-only", "HEAD"], root)
    unstaged = [x for x in result.stdout.splitlines() if x]
    staged = run(["git", "diff", "--cached", "--name-only"], root)
    names = set(unstaged + [x for x in staged.stdout.splitlines() if x])
    untracked = run(["git", "ls-files", "--others", "--exclude-standard"], root)
    names.update(x for x in untracked.stdout.splitlines() if x)
    return sorted(names)


def diff_text(root: Path) -> str:
    parts = []
    for args in (["diff"], ["diff", "--cached"]):
        result = run(["git", *args], root)
        if result.stdout:
            parts.append(result.stdout)
    for name in changed_files(root):
        file_path = root / name
        if file_path.is_file() and file_path.stat().st_size < 1_000_000:
            parts.append(f"\n+++ untracked: {name} +++\n" + file_path.read_text(errors="replace"))
    return "\n".join(parts)


def risk_findings(root: Path, names: list[str], diff: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for rule, pattern, description in RISK_RULES:
        target = diff if rule in {"secret", "destructive_sql", "destructive_shell"} else "\n".join(names) + "\n" + diff
        match = pattern.search(target)
        if match:
            findings.append({"rule": rule, "severity": "high" if rule in {"secret", "destructive_sql", "destructive_shell"} else "medium", "description": description, "evidence": match.group(0)[:120]})
    return findings


def run_tests(root: Path, command: str | None) -> dict[str, Any]:
    if not command:
        return {"status": "not_run", "command": None, "exit_code": None, "output": "No test command configured."}
    result = subprocess.run(command, cwd=root, shell=True, text=True, capture_output=True, timeout=300)
    output = (result.stdout + "\n" + result.stderr).strip()
    return {"status": "passed" if result.returncode == 0 else "failed", "command": command, "exit_code": result.returncode, "output": output[-12000:]}


def audit(root: Path, test_command: str | None) -> dict[str, Any]:
    names = changed_files(root)
    diff = diff_text(root)
    findings = risk_findings(root, names, diff)
    tests = run_tests(root, test_command)
    status = "needs_review" if findings or tests["status"] == "failed" else "ready_for_review"
    return {"version": VERSION, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(), "repository": str(root), "changed_files": names, "risk_findings": findings, "tests": tests, "status": status}


def render_report(data: dict[str, Any]) -> str:
    lines = [f"# AgentGuard Review Report", "", f"Generated: `{data['generated_at']}`", f"Repository: `{data['repository']}`", f"Decision: **{data['status']}**", ""]
    lines += ["## Changed files", ""]
    if data["changed_files"]:
        lines += [f"- `{name}`" for name in data["changed_files"]]
    else:
        lines.append("No changed files detected.")
    lines += ["", "## Risk findings", ""]
    if data["risk_findings"]:
        lines.append("| Severity | Rule | Finding | Evidence |")
        lines.append("|---|---|---|---|")
        for item in data["risk_findings"]:
            lines.append(f"| {item['severity']} | `{item['rule']}` | {item['description']} | `{item['evidence']}` |")
    else:
        lines.append("No automated risk rules triggered. This is not a security guarantee; human review is still required.")
    lines += ["", "## Tests", "", f"- Status: **{data['tests']['status']}**", f"- Command: `{data['tests']['command'] or 'not configured'}`"]
    if data["tests"]["output"]:
        lines += ["", "```text", data["tests"]["output"], "```"]
    lines += ["", "## Approval checklist", "", "- [ ] I reviewed every changed file.", "- [ ] I checked secrets, authentication, database, and deployment changes.", "- [ ] Tests passed or the failure is understood.", "- [ ] The change is safe to merge or commit."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(prog="agentguard", description="Safety and review checks for AI-assisted coding workflows")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)

    p_checkpoint = sub.add_parser("checkpoint", help="Commit current changes as a recoverable checkpoint")
    p_checkpoint.add_argument("--label", default="before-agent-task")

    p_audit = sub.add_parser("audit", help="Analyze changed files and optionally run tests")
    p_audit.add_argument("--test", dest="test_command", help="Shell command to run, e.g. 'pytest -q'")
    p_audit.add_argument("--json", action="store_true", help="Print JSON instead of Markdown")
    p_audit.add_argument("--output", type=Path, help="Write report to a file")

    p_report = sub.add_parser("report", help="Alias for audit with Markdown output")
    p_report.add_argument("--test", dest="test_command")
    p_report.add_argument("--output", type=Path)

    args = parser.parse_args()
    here = Path.cwd()
    try:
        root = repo_root(here)
        if args.command == "checkpoint":
            result = checkpoint(root, args.label)
            print(json.dumps(result, indent=2))
            return 0
        data = audit(root, args.test_command)
        output = json.dumps(data, indent=2) if getattr(args, "json", False) else render_report(data)
        if args.output:
            destination = args.output if args.output.is_absolute() else root / args.output
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(output)
            print(f"Wrote {destination}")
        else:
            print(output)
        return 1 if data["status"] == "needs_review" else 0
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"AgentGuard error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
