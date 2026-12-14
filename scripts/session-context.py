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
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def visible_lines(text):
    """Yield Markdown lines outside fenced code blocks."""
    fence = None
    for line in text.splitlines():
        match = FENCE_RE.match(line)
        if match:
            marker = match.group(1)[0]
            if fence is None:
                fence = marker
            elif marker == fence:
                fence = None
            continue
        if fence is None:
            yield line


def table_cells(line):
    """Split a Markdown table row while honoring escaped pipes."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells = []
    cell = []
    index = 1
    while index < len(stripped):
        char = stripped[index]
        if char == "|":
            cells.append("".join(cell).strip())
            cell = []
        elif char == "\\" and index + 1 < len(stripped) and stripped[index + 1] == "|":
            cell.append("|")
            index += 1
        else:
            cell.append(char)
        index += 1
    cells.append("".join(cell).strip())
    return cells


def read_text(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def section_map(text):
    """Return visible level-two dashboard sections without interpreting prose."""
    lines = list(visible_lines(text))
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


def changelog_entries(text, limit, include_refs=False):
    lines = list(visible_lines(text))
    entries = []
    starts = [index for index, line in enumerate(lines) if CHANGELOG_RE.match(line)]
    for position, start in enumerate(starts[:limit]):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        match = CHANGELOG_RE.match(lines[start])
        body = [line.strip() for line in lines[start + 1:end] if line.strip()]
        entry = {
            "date": match.group(1),
            "title": match.group(2).strip(),
            "summary": " ".join(body[:2]),
        }
        if include_refs:
            entry["decision_refs"] = list(dict.fromkeys(DECISION_RE.findall(
                match.group(2) + " " + " ".join(body))))
        entries.append(entry)
    return entries


def decision_refs(entries, decisions_text):
    references = []
    for entry in entries:
        references.extend(entry.get("decision_refs", []))
    references = list(dict.fromkeys(references))
    headings = set()
    for line in visible_lines(decisions_text):
        match = HEADING_RE.match(line)
        if match:
            headings.update(DECISION_RE.findall(match.group(2)))
    return [{"id": reference, "present": reference in headings}
            for reference in references]


def ledger_rows(text):
    rows = []
    for line in visible_lines(text):
        cells = table_cells(line)
        if len(cells) < 5 or not re.fullmatch(r"(?:[A-Z][A-Z0-9]*-)*LG-\d+", cells[0]):
            continue
        rows.append({
            "id": cells[0],
            "priority": cells[1],
            "status": cells[2],
            "date": cells[3],
            "title": cells[4],
        })
    return rows


def registry_rows(text):
    rows = []
    for line in visible_lines(text):
        cells = table_cells(line)
        if not cells or "---" in line:
            continue
        if len(cells) == 12 and cells[0] not in {"Name", "---"}:
            rows.append({"name": cells[0].strip("`"), "lifecycle": cells[2], "stages": cells[3],
                         "location": cells[8].strip("`"), "version": cells[9]})
    return rows


def git_paths(output):
    """Return paths from NUL-delimited porcelain status output."""
    paths = []
    records = output.split("\0")
    index = 0
    while index < len(records):
        record = records[index]
        if not record:
            index += 1
            continue
        if len(record) >= 3:
            paths.append(record[3:])
            status = record[:2]
            if (status[0] in "RC" or status[1] in "RC") and index + 1 < len(records):
                paths.append(records[index + 1])
                index += 1
        index += 1
    return paths


def git_context(root):
    def run(*args):
        try:
            return subprocess.run(["git", *args], cwd=root, text=True,
                                  capture_output=True, check=False, errors="replace",
                                  env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
        except OSError:
            return None

    head = run("rev-parse", "--short", "HEAD")
    branch = run("branch", "--show-current")
    status = run("status", "--porcelain=v1", "-z")
    if not head or head.returncode != 0:
        return {"available": False}
    if not branch or branch.returncode != 0:
        return {"available": False, "reason": "git branch state unavailable"}
    if not status or status.returncode != 0:
        return {"available": False, "reason": "git working-tree state unavailable"}
    return {
        "available": True,
        "revision": head.stdout.strip(),
        "branch": branch.stdout.strip(),
        "dirty": bool(status.stdout.strip()),
        "changed_paths": git_paths(status.stdout),
    }


def build_context(root, register_dir, changelog_limit):
    status = read_text(register_dir / "STATUS.md")
    changelog = read_text(register_dir / "CHANGELOG.md")
    decisions = read_text(register_dir / "DECISIONS.md")
    ledger_path = register_dir / "LEDGER.md"
    registry_path = register_dir / "SKILL-REGISTRY.md"
    entries = changelog_entries(changelog, changelog_limit)
    reference_entries = changelog_entries(changelog, changelog_limit, include_refs=True)
    context = {
        "tool": "session-context",
        "schema": JSON_SCHEMA,
        "version": VERSION,
        "root": str(root),
        "register_dir": str(register_dir),
        "generated_on": date.date.today().isoformat(),
        "status": section_map(status),
        "recent_changes": entries,
        "decision_refs": decision_refs(reference_entries, decisions),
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
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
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
        if register_dir.resolve() == root.resolve() and root.name == "docs" and not any((root / name).is_file()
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
