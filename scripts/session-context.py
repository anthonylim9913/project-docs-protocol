#!/usr/bin/env python3
"""Print a compact, deterministic context packet for a new project session.

The command reads the existing registers and emits a derived view. It never
writes project files and does not create a second dashboard.
"""

import argparse
import datetime as date
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    import register_paths
except ModuleNotFoundError:
    from scripts import register_paths


VERSION = "1.0.0"
JSON_SCHEMA = 1
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*$")
CHANGELOG_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s+[—–:-]\s*(.+)$")
DECISION_RE = re.compile(r"\b(?:[A-Z][A-Z0-9]*-)*(?:D|ADR|DEC)-(?:[A-Z]+-)?\d+\b")
LEDGER_RE = re.compile(r"^\|\s*((?:[A-Z][A-Z0-9]*-)*LG-\d+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|")


def read_text(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def section_map(text):
    """Return visible level-two dashboard sections without interpreting prose."""
    lines = text.splitlines()
    sections = {}
    current = None
    for line in lines:
        match = HEADING_RE.match(line)
        if match and len(match.group(1)) <= 2:
            if len(match.group(1)) == 2:
                current = match.group(2).strip().lower()
                sections[current] = []
            else:
                current = None
            continue
        if current is not None:
            sections[current].append(line)
    return {key: "\n".join(value).strip() for key, value in sections.items()}


def changelog_entries(text, limit):
    lines = text.splitlines()
    entries = []
    starts = [index for index, line in enumerate(lines) if CHANGELOG_RE.match(line)]
    for position, start in enumerate(starts[:limit]):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        match = CHANGELOG_RE.match(lines[start])
        body = [line.strip() for line in lines[start + 1:end] if line.strip()]
        entries.append({
            "date": match.group(1),
            "title": match.group(2).strip(),
            "summary": " ".join(body[:2]),
        })
    return entries


def decision_refs(entries, decisions_text):
    references = []
    for entry in entries:
        references.extend(DECISION_RE.findall(entry["title"] + " " + entry["summary"]))
    references = list(dict.fromkeys(references))
    headings = set(DECISION_RE.findall(decisions_text))
    return [{"id": reference, "present": reference in headings}
            for reference in references]


def ledger_rows(text):
    rows = []
    for line in text.splitlines():
        match = LEDGER_RE.match(line)
        if not match:
            continue
        rows.append({
            "id": match.group(1).strip(),
            "priority": match.group(2).strip(),
            "status": match.group(3).strip(),
            "date": match.group(4).strip(),
            "title": match.group(5).strip(),
        })
    return rows


def registry_rows(text):
    rows = []
    for line in text.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 12 and cells[0] not in {"Name", "---"}:
            rows.append({"name": cells[0].strip("`"), "lifecycle": cells[2], "stages": cells[3],
                         "location": cells[8].strip("`"), "version": cells[9]})
    return rows


def git_context(root):
    def run(*args):
        try:
            return subprocess.run(["git", *args], cwd=root, text=True,
                                  capture_output=True, check=False,
                                  env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
        except OSError:
            return None

    head = run("rev-parse", "--short", "HEAD")
    branch = run("branch", "--show-current")
    status = run("status", "--short")
    if not head or head.returncode != 0:
        return {"available": False}
    return {
        "available": True,
        "revision": head.stdout.strip(),
        "branch": branch.stdout.strip() if branch and branch.returncode == 0 else "",
        "dirty": bool(status and status.stdout.strip()),
        "changed_paths": [line[3:] for line in status.stdout.splitlines() if len(line) >= 4]
                        if status and status.returncode == 0 else [],
    }


def build_context(root, register_dir, changelog_limit):
    status = read_text(register_dir / "STATUS.md")
    changelog = read_text(register_dir / "CHANGELOG.md")
    decisions = read_text(register_dir / "DECISIONS.md")
    ledger_path = register_dir / "LEDGER.md"
    registry_path = register_dir / "SKILL-REGISTRY.md"
    entries = changelog_entries(changelog, changelog_limit)
    context = {
        "tool": "session-context",
        "schema": JSON_SCHEMA,
        "version": VERSION,
        "root": str(root),
        "register_dir": str(register_dir),
        "generated_on": date.date.today().isoformat(),
        "status": section_map(status),
        "recent_changes": entries,
        "decision_refs": decision_refs(entries, decisions),
        "ledger": ledger_rows(read_text(ledger_path)) if ledger_path.is_file() else [],
        "skills": registry_rows(read_text(registry_path)) if registry_path.is_file() else [],
        "git": git_context(root),
    }
    return context


def markdown(context):
    status = context["status"]
    lines = ["# Session context", "", "Generated from the project registers. This is a derived read-only view.", ""]
    lines.append("- **Root:** `%s`" % context["root"])
    lines.append("- **Register:** `%s`" % context["register_dir"])
    git = context["git"]
    if git.get("available"):
        state = "dirty" if git["dirty"] else "clean"
        lines.append("- **Git:** `%s` on `%s` (%s)" % (git["revision"], git["branch"] or "detached", state))
    else:
        lines.append("- **Git:** unavailable")
    for name in ("current phase", "in flight", "blocked", "deferred", "next", "open questions (owner)"):
        if status.get(name):
            lines.extend(["", "## %s" % name.title(), status[name]])
    lines.extend(["", "## Recent changes"])
    for entry in context["recent_changes"]:
        lines.append("- **%s** — %s" % (entry["date"], entry["title"]))
        if entry["summary"]:
            lines.append("  %s" % entry["summary"])
    lines.extend(["", "## Decision references"])
    lines.extend("- `%s` (%s)" % (item["id"], "present" if item["present"] else "missing")
                 for item in context["decision_refs"])
    if not context["decision_refs"]:
        lines.append("- None in the recent entries.")
    if context["ledger"]:
        lines.extend(["", "## Live ledger"])
        lines.extend("- `%s` %s %s — %s" % (row["id"], row["priority"], row["status"], row["title"])
                     for row in context["ledger"])
    if context["skills"]:
        lines.extend(["", "## Project skills"])
        lines.extend("- `%s` (%s, %s)" % (row["name"], row["lifecycle"], row["version"])
                     for row in context["skills"])
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", help="project root or its register directory")
    parser.add_argument("--register-dir", help="explicit register directory")
    parser.add_argument("--changelog-count", type=int, default=3)
    parser.add_argument("--json", action="store_true", help="emit one JSON context object")
    args = parser.parse_args(argv)
    if args.changelog_count < 1:
        parser.error("--changelog-count must be positive")
    try:
        root = Path(args.root).absolute()
        register_dir = register_paths.select_register(root, args.register_dir)
        if register_dir == root and root.name == "docs" and not any((root.parent / name).is_file()
                                                                      for name in ("AGENTS.md", "CLAUDE.md")):
            root = root.parent
        context = build_context(root, register_dir, args.changelog_count)
    except (OSError, ValueError) as exc:
        print("session-context: %s" % exc, file=sys.stderr)
        return 3
    if args.json:
        print(json.dumps(context, ensure_ascii=True))
    else:
        sys.stdout.write(markdown(context))
    return 0


if __name__ == "__main__":
    sys.exit(main())
