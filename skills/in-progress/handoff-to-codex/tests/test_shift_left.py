"""Tests for shift-left preflight_check.py and validate_skill.py."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "scripts/preflight_check.py"
VALIDATE = ROOT / "scripts/validate_skill.py"


class PreflightCheckTests(unittest.TestCase):
    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.base: Path
        self.repo: Path
        self.artifact: Path

    def setUp(self) -> None:
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.repo = self.base / "workspace"
        self.artifact = self.base / "artifacts"
        self.repo.mkdir()
        self.artifact.mkdir()
        self.git("init", "-q")
        (self.repo / "README.md").write_text("hello\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            "init",
        )

    def git(self, *args: str) -> str:
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
            cwd=self.repo,
            env=env,
            text=True,
        )

    def write_config(self, payload: dict[str, object] | str | None = None) -> Path:
        path = self.repo / ".agents/handoff-to-codex.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if payload is None:
            text = json.dumps({"verify_commands": ["true"]})
        elif isinstance(payload, str):
            text = payload
        else:
            text = json.dumps(payload)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *extra: str) -> dict[str, object]:
        proc = subprocess.run(
            [
                sys.executable,
                str(PREFLIGHT),
                "--workspace",
                str(self.repo),
                "--artifact-dir",
                str(self.artifact),
                *extra,
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_missing_plan_ignores_scratch_and_non_plan_files(self) -> None:
        scratch = self.artifact / "scratch"
        scratch.mkdir()
        (scratch / "draft.md").write_text("scratch\n", encoding="utf-8")
        (self.artifact / "task.md").write_text("checklist\n", encoding="utf-8")
        (self.artifact / "walkthrough.md").write_text("summary\n", encoding="utf-8")
        result = self.run_cli()
        self.assertEqual(result["status"], "missing_plan")

    def test_choose_plan_returns_sorted_candidates(self) -> None:
        plan_a = self.artifact / "plan_a.md"
        plan_b = self.artifact / "plan_b.md"
        plan_a.write_text("# Plan A\n", encoding="utf-8")
        plan_b.write_text("# Plan B\n", encoding="utf-8")
        result = self.run_cli()
        self.assertEqual(result["status"], "choose_plan")
        self.assertEqual(result["candidates"], [str(plan_a.resolve()), str(plan_b.resolve())])

    def test_config_missing_emits_five_line_snippet(self) -> None:
        (self.artifact / "implementation_plan.md").write_text("# Plan\n", encoding="utf-8")
        result = self.run_cli()
        self.assertEqual(result["status"], "config_missing")
        snippet = result["example_snippet"]
        self.assertIsInstance(snippet, str)
        self.assertEqual(len(str(snippet).splitlines()), 5)
        self.assertIn("verify_commands", str(snippet))
        self.assertTrue(str(result["example_path"]).endswith("resources/handoff-to-codex.example.json"))

    def test_config_error_for_invalid_json_or_unmapped_model(self) -> None:
        (self.artifact / "implementation_plan.md").write_text("# Plan\n", encoding="utf-8")
        self.write_config("{bad json")
        bad = self.run_cli()
        self.assertEqual(bad["status"], "config_error")

        self.write_config({"verify_commands": ["true"]})
        unmapped = self.run_cli("--model", "gpt-unknown-1")
        self.assertEqual(unmapped["status"], "config_error")
        self.assertIn("warn_tokens_by_model", str(unmapped["error"]))

    def test_dirty_tree_and_clean_tree_ready_payload(self) -> None:
        plan = self.artifact / "implementation_plan.md"
        plan.write_text("# Plan\n", encoding="utf-8")
        self.write_config({"verify_commands": ["true"]})

        # Commit the config file first to test a completely clean tree.
        self.git("add", ".agents/handoff-to-codex.json")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            "add config",
        )
        clean = self.run_cli()
        self.assertEqual(clean["status"], "ready")
        self.assertFalse(clean["dirty"])
        self.assertEqual(clean["dirty_files"], [])
        self.assertIn("Phase 3", str(clean["host_exec_notice"]))

        workflow_call = clean["workflow_call"]
        self.assertIsInstance(workflow_call, dict)
        assert isinstance(workflow_call, dict)
        self.assertEqual(set(workflow_call), {"ScriptPath", "Args", "Description"})
        self.assertEqual(workflow_call["ScriptPath"], str((ROOT / "scripts/handoff_workflow.ipy").resolve()))
        args = workflow_call["Args"]
        self.assertEqual(
            args,
            {
                "skill_dir": str(ROOT.resolve()),
                "plan_path": str(plan.resolve()),
                "artifact_dir": str(self.artifact.resolve()),
                "codex_model": None,
                "resume_session_id": None,
                "resume_prompt": None,
                "base_tree": None,
            },
        )

        # Introduce an untracked file and verify dirty detection.
        (self.repo / "wip.txt").write_text("dirty\n", encoding="utf-8")
        dirty = self.run_cli("--model", "gpt-6.2-sol")
        self.assertEqual(dirty["status"], "ready")
        self.assertTrue(dirty["dirty"])
        dirty_files = dirty["dirty_files"]
        assert isinstance(dirty_files, list)
        self.assertIn("wip.txt", dirty_files)
        self.assertEqual(dirty["codex_model"], "gpt-6.2-sol")
        assert isinstance(dirty["workflow_call"], dict)
        self.assertEqual(dirty["workflow_call"]["Args"]["codex_model"], "gpt-6.2-sol")

    def test_resume_args_validation(self) -> None:
        plan = self.artifact / "plan.md"
        plan.write_text("# Plan\n", encoding="utf-8")
        self.write_config({"verify_commands": ["true"]})
        session = str(uuid.uuid4())
        tree = "a" * 40

        ok = self.run_cli(
            "--plan",
            str(plan),
            "--resume-session-id",
            session,
            "--resume-prompt",
            "Proceed with option 1",
            "--base-tree",
            tree,
        )
        self.assertEqual(ok["status"], "ready")
        assert isinstance(ok["workflow_call"], dict)
        self.assertEqual(ok["workflow_call"]["Args"]["resume_session_id"], session)
        self.assertEqual(ok["workflow_call"]["Args"]["resume_prompt"], "Proceed with option 1")
        self.assertEqual(ok["workflow_call"]["Args"]["base_tree"], tree)

        missing_session = self.run_cli("--plan", str(plan), "--base-tree", tree)
        self.assertEqual(missing_session["status"], "config_error")

        bad_tree = self.run_cli(
            "--plan",
            str(plan),
            "--resume-session-id",
            session,
            "--resume-prompt",
            "go",
            "--base-tree",
            "not-a-sha",
        )
        self.assertEqual(bad_tree["status"], "config_error")

    def test_help_flag_exits_cleanly_without_error_json(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(PREFLIGHT), "--help"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("usage:", proc.stdout)
        self.assertNotIn("config_error", proc.stdout)


class ValidateSkillTests(unittest.TestCase):
    def make_fixture_skill(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        skill = Path(folder.name) / "handoff-to-codex"
        (skill / "agents").mkdir(parents=True)
        (skill / "resources").mkdir()
        (skill / "scripts").mkdir()
        (skill / "tests").mkdir()

        (skill / "SKILL.md").write_text(
            "---\n"
            "name: handoff-to-codex\n"
            "description: Test skill.\n"
            "disable-model-invocation: true\n"
            "---\n\n"
            "Start every workflow agent with a fresh context window.\n",
            encoding="utf-8",
        )
        (skill / "agents/openai.yaml").write_text(
            "interface:\n  display_name: Test\npolicy:\n  allow_implicit_invocation: false\n",
            encoding="utf-8",
        )
        (skill / "resources/codex_output.schema.json").write_text(
            json.dumps({"type": "object", "required": ["status"], "properties": {"status": {"type": "string"}}}),
            encoding="utf-8",
        )
        (skill / "scripts/handoff_core.py").write_text(
            'FORBIDDEN_FLAGS = frozenset(("--yolo",))\n',
            encoding="utf-8",
        )
        (skill / "scripts/handoff_workflow.py").write_text(
            "async def main():\n    return 1\n",
            encoding="utf-8",
        )
        (skill / "scripts/handoff_workflow.ipy").write_text(
            "print(await main())\n",
            encoding="utf-8",
        )
        (skill / "tests/test_smoke.py").write_text(
            "import unittest\n\nclass Smoke(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        return skill

    def run_validator(self, skill_dir: Path, plugin_dir: Path | None = None) -> subprocess.CompletedProcess[str]:
        argv = [sys.executable, str(VALIDATE), "--skill-dir", str(skill_dir)]
        if plugin_dir is not None:
            argv.extend(["--plugin-dir", str(plugin_dir)])
        return subprocess.run(argv, capture_output=True, text=True, timeout=20, check=False)

    def test_clean_fixture_passes(self) -> None:
        skill = self.make_fixture_skill()
        proc = self.run_validator(skill)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("[PASS] unit_tests", proc.stdout)
        self.assertIn("[PASS] python_compile", proc.stdout)
        self.assertIn("[PASS] resources_json", proc.stdout)
        self.assertIn("[PASS] invocation_and_fresh_context", proc.stdout)
        self.assertIn("[PASS] em_dash_and_ascii_comments", proc.stdout)
        self.assertIn("[PASS] workflow_forbidden_literals", proc.stdout)

    def test_only_launcher_allows_top_level_await(self) -> None:
        skill = self.make_fixture_skill()
        (skill / "scripts/handoff_workflow.py").write_text("await main()\n", encoding="utf-8")
        (skill / "scripts/handoff_workflow.ipy").write_text("await (\n", encoding="utf-8")
        proc = self.run_validator(skill)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("[FAIL] python_compile", proc.stdout)
        self.assertIn("scripts/handoff_workflow.py:", proc.stdout)
        self.assertIn("scripts/handoff_workflow.ipy:", proc.stdout)

    def test_catches_bad_json_and_em_dash_and_non_ascii_comment(self) -> None:
        skill = self.make_fixture_skill()
        (skill / "resources/bad.json").write_text("{broken", encoding="utf-8")
        (skill / "SKILL.md").write_text(
            (skill / "SKILL.md").read_text(encoding="utf-8") + "Bad \u2014 dash.\n",
            encoding="utf-8",
        )
        (skill / "scripts/extra.py").write_text("# caf\u00e9 comment\nx = 1\n", encoding="utf-8")
        proc = self.run_validator(skill)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("[FAIL] resources_json", proc.stdout)
        self.assertIn("[FAIL] em_dash_and_ascii_comments", proc.stdout)
        self.assertIn("Em-dash found in SKILL.md", proc.stdout)
        self.assertIn("Non-ASCII comment in scripts/extra.py", proc.stdout)

    def test_catches_forbidden_workflow_literal_and_invocation_mismatch(self) -> None:
        skill = self.make_fixture_skill()
        (skill / "scripts/handoff_workflow.py").write_text(
            'FLAG = "--yolo"\n',
            encoding="utf-8",
        )
        (skill / "agents/openai.yaml").write_text(
            "policy:\n  allow_implicit_invocation: true\n",
            encoding="utf-8",
        )
        proc = self.run_validator(skill)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("[FAIL] workflow_forbidden_literals", proc.stdout)
        self.assertIn("[FAIL] invocation_and_fresh_context", proc.stdout)

    def test_plugin_dir_validation(self) -> None:
        skill = self.make_fixture_skill()
        plugin = skill.parent / "plugin-bundle"
        (plugin / "rules").mkdir(parents=True)
        (plugin / "plugin.json").write_text(json.dumps({"name": "handoff-to-codex"}), encoding="utf-8")
        (plugin / "hooks.json").write_text(json.dumps({"guard": {"PreToolUse": []}}), encoding="utf-8")
        (plugin / "rules/AGENTS.md").write_text("# Rules\n\nNo frontmatter.\n", encoding="utf-8")

        # Validate directly via module function with agy mocked absent so CLI absence/presence is deterministic.
        spec = importlib.util.spec_from_file_location("validate_skill_mod", VALIDATE)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with patch.object(shutil, "which", return_value=None):
            passed, detail = mod.check_plugin_dir(plugin)
        self.assertTrue(passed, detail)

        # Em-dash inside plugin file must fail.
        (plugin / "rules/AGENTS.md").write_text("Bad \u2014 dash.\n", encoding="utf-8")
        with patch.object(shutil, "which", return_value=None):
            passed, detail = mod.check_plugin_dir(plugin)
        self.assertFalse(passed)
        self.assertIn("Em-dash", detail)


if __name__ == "__main__":
    unittest.main()
