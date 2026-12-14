"""Tests for the derived, read-only session context packet."""

import json
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "session-context.py"


def load_context_module():
    spec = importlib.util.spec_from_file_location("session_context", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SessionContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="session-context-")
        self.project = Path(self.temp.name)
        self.docs = self.project / "docs"
        self.docs.mkdir()
        (self.project / "AGENTS.md").write_text("Project docs protocol\n", encoding="utf-8")
        (self.docs / "README.md").write_text("Installed via the project-docs-protocol skill.\n", encoding="utf-8")
        (self.docs / "STATUS.md").write_text(
            "# STATUS\n\nLast updated: 2026-12-14\n\n"
            "## Current phase\n\nImplement continuity.\n\n"
            "## Next\n\n1. Review the context command.\n", encoding="utf-8")
        (self.docs / "CHANGELOG.md").write_text(
            "# CHANGELOG\n\n## 2026-12-14 — added context\n\n"
            "Implemented D-0001 and the next action.\n"
            "The first detail.\n"
            "The second detail.\n"
            "See D-0002 for the supporting choice.\n\n"
            "## 2026-12-13 — earlier work\n\nOlder entry.\n", encoding="utf-8")
        (self.docs / "DECISIONS.md").write_text(
            "# DECISIONS\n\n## D-0001 — 2026-12-14 — Context packet\n\nChosen.\n\n"
            "## D-0002 — 2026-12-14 — Supporting choice\n\nChosen.\n", encoding="utf-8")
        (self.docs / "LEDGER.md").write_text(
            "# LEDGER\n\n| ID | P | Status | Date | Title | Tags | Closes-when | Blocked-on | Touches | Evidence |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| LG-0001 | P2 | OPEN | 2026-12-14 | Context \\| command | | tests pass | | scripts | origin |\n",
            encoding="utf-8")
        (self.docs / "SKILL-REGISTRY.md").write_text(
            "| Name | Trigger | Lifecycle | Workflow stages | Inputs | Outputs/evidence | Reviewer gate | Required | Location | Version | Content identity | Missing-capability fallback |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| `research-protocol` | research | staged | Bootstrap | records | evidence | review | optional | `staging/research-protocol` | 0.2.2 | sha256v2:x | manual |\n",
            encoding="utf-8")
        self.addCleanup(self.temp.cleanup)

    def run_context(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.project), *args],
                              capture_output=True, text=True, check=False)

    def test_json_contains_derived_state_and_does_not_write(self):
        before = {path.relative_to(self.project): path.read_bytes()
                  for path in self.project.rglob("*") if path.is_file()}
        result = self.run_context("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        packet = json.loads(result.stdout)
        self.assertEqual(packet["tool"], "session-context")
        self.assertEqual(packet["status"]["current phase"], "Implement continuity.")
        self.assertEqual(packet["recent_changes"][0]["title"], "added context")
        self.assertNotIn("decision_refs", packet["recent_changes"][0])
        self.assertEqual(packet["decision_refs"], [
            {"id": "D-0001", "present": True},
            {"id": "D-0002", "present": True},
        ])
        self.assertEqual(packet["ledger"][0]["id"], "LG-0001")
        self.assertEqual(packet["ledger"][0]["title"], "Context | command")
        self.assertEqual(packet["skills"][0]["name"], "research-protocol")
        self.assertEqual(packet["skills"][0]["location"], "staging/research-protocol")
        after = {path.relative_to(self.project): path.read_bytes()
                 for path in self.project.rglob("*") if path.is_file()}
        self.assertEqual(before, after)

    def test_markdown_is_compact_and_limits_recent_entries(self):
        result = self.run_context("--changelog-count", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("# Session context", result.stdout)
        self.assertIn("added context", result.stdout)
        self.assertNotIn("earlier work", result.stdout)
        self.assertIn("LG-0001", result.stdout)

    def test_register_directory_argument_reports_project_root(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.docs), "--json"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        packet = json.loads(result.stdout)
        self.assertEqual(packet["root"], str(self.project))
        self.assertEqual(packet["register_dir"], str(self.docs.resolve()))

    def test_partial_git_state_is_unavailable(self):
        module = load_context_module()
        real_run = module.subprocess.run

        def fake_run(command, **kwargs):
            if command[1:3] == ["rev-parse", "--short"]:
                return subprocess.CompletedProcess(command, 0, "abc123\n", "")
            if command[1:3] == ["branch", "--show-current"]:
                return subprocess.CompletedProcess(command, 0, "main\n", "")
            return subprocess.CompletedProcess(command, 1, "", "unavailable")

        module.subprocess.run = fake_run
        try:
            context = module.git_context(self.project)
        finally:
            module.subprocess.run = real_run
        self.assertEqual(context, {"available": False, "reason": "git working-tree state unavailable"})

    def test_git_paths_handles_rename_records(self):
        module = load_context_module()
        self.assertEqual(module.git_paths("R  old name\0new name\0 M current\0"),
                         ["old name", "new name", "current"])

    def test_ascii_stdout_does_not_crash_markdown_mode(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.project)],
                                env={**os.environ, "PYTHONIOENCODING": "ascii"},
                                capture_output=True, text=False, check=False)
        self.assertEqual(result.returncode, 0, result.stderr.decode("ascii", "replace"))


if __name__ == "__main__":
    unittest.main()
