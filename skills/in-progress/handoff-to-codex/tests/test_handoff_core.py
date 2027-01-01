from __future__ import annotations

import ast
import asyncio
import hashlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Sequence
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "scripts/handoff_workflow.py"
LAUNCHER = WORKFLOW.with_suffix(".ipy")
SPEC = importlib.util.spec_from_file_location("handoff_core", ROOT / "scripts/handoff_core.py")
assert SPEC is not None and SPEC.loader is not None
core: Any = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(core)
SCHEMA: dict[str, Any] = json.loads((ROOT / "resources/codex_output.schema.json").read_bytes())
SESSION = str(uuid.uuid4())
USAGE: dict[str, int] = dict(
    input_tokens=199990,
    cached_input_tokens=190000,
    cache_write_input_tokens=2000,
    output_tokens=10,
    reasoning_output_tokens=5,
)
RESPONSE: dict[str, Any] = dict(
    status="completed",
    summary="Done",
    blocking_questions=[],
    sandbox_denials=[],
    assumptions=[],
    affected_files=["new"],
)
STREAM = "\n".join(
    map(
        json.dumps,
        [
            dict(type="thread.started", thread_id=SESSION),
            dict(
                type="item.completed",
                item=dict(
                    type="command_execution",
                    command="test",
                    status="completed",
                    exit_code=0,
                    aggregated_output="\n".join(map(str, range(100))),
                ),
            ),
            dict(type="item.completed", item=dict(type="file_change", changes=[{"path": "new"}])),
            dict(type="turn.completed", usage=USAGE),
        ],
    )
)


class Fixture(unittest.IsolatedAsyncioTestCase):
    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.repo: Path
        self.artifact: Path
        self.config: Path
        self.plan: Path

    def setUp(self) -> None:
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name) / "workspace"
        self.artifact = Path(folder.name) / "artifacts"
        self.artifact.mkdir()
        self.config = self.repo / ".agents/handoff-to-codex.json"
        self.config.parent.mkdir(parents=True)
        self.config.write_text('{"verify_commands":["true"]}')
        self.plan = self.artifact / "approved.md"
        self.plan.write_text("Make a change.")

    def load(self, **values: Any) -> Any:
        self.config.write_text(json.dumps(values))
        return core.load_and_merge_config(ROOT, self.repo)[0]


class ConfigTests(Fixture):
    def test_fixture_uses_system_temp(self):
        self.assertEqual(self.repo.parent.parent, Path(tempfile.gettempdir()))

    def test_merge_and_freeze(self):
        self.load(verify_commands=["true"], codex={"model": "gpt-6.1-sol"}, verification={"command_timeout_seconds": 10})
        raw = self.config.read_bytes()
        config, digest = core.load_and_merge_config(ROOT, self.repo, "gpt-6.2-sol")
        self.config.write_text("{}")
        self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
        self.assertEqual(config["verify_commands"], ("true",))
        self.assertEqual(config["verification"]["command_timeout_seconds"], 10)
        self.assertEqual(config["codex"]["turn_timeout_seconds"], 900)
        self.assertEqual(config["codex"]["model"], "gpt-6.2-sol")
        codex_view: Any = config["codex"]
        with self.assertRaises(TypeError):
            codex_view["model"] = "x"
        commands_view: Any = config["verify_commands"]
        with self.assertRaises(TypeError):
            commands_view[0] = "x"

    def test_models(self):
        config = self.load(verification={"browser_checks": ["load home"]})
        limits = config["codex"]["warn_tokens_by_model"]
        self.assertEqual(config["codex"]["model"], "gpt-6.3-astra")
        for slug, limit in limits.items():
            self.assertEqual(core.validate_model_slug(slug, limits), slug)
            self.assertEqual(limit, 400000 if slug.endswith("-sol") else 200000)
        with self.assertRaisesRegex(ValueError, '"gpt-5.6-luna": 200000'):
            self.load(verify_commands=["true"], codex={"model": "gpt-5.6-luna"})
        config = self.load(verify_commands=["true"], codex={"model": "extra", "warn_tokens_by_model": {"extra": 42}})
        self.assertEqual(len(config["codex"]["warn_tokens_by_model"]), len(limits) + 1)
        self.assertEqual(config["codex"]["warn_tokens_by_model"]["extra"], 42)
        for slug in ("-flag", "abc\n", "Astra", "a b", "x/y"):
            with self.assertRaises(ValueError):
                core.validate_model_slug(slug, {slug: 1})

    def test_invalid_config(self):
        for key in (
            "sandbox",
            "sandbox_mode",
            "approval_policy",
            "ignore_user_config",
            "ignore_rules",
            "no_subagents",
            "approve_for_me",
            "extra_args",
            "flags",
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load(verify_commands=["true"], codex={key: False})
        for values in (
            {},
            {"verify_commands": [" "]},
            {"verify_commands": "echo"},
            {"verification": {"browser_checks": [1]}},
            {"verify_commands": ["true"], "max_fix_rounds": -1},
            {"verify_commands": ["true"], "codex": {"min_version": "0.178.0"}},
        ):
            with self.assertRaises(ValueError):
                self.load(**values)

    def test_paths(self):
        self.assertEqual(core.validate_skill_dir(ROOT), ROOT)
        with self.assertRaises(ValueError):
            core.validate_skill_dir(self.repo)
        self.assertEqual(core.validate_plan_path(self.plan, self.repo, self.artifact), self.plan)
        outside = self.repo.parent / "outside.md"
        outside.write_text("x")
        (self.repo / "link.md").symlink_to(outside)
        (self.repo / "big.md").write_bytes(b"x" * (512 * 1024 + 1))
        for path in ("../outside.md", "link.md", "missing.md", self.config, "big.md"):
            with self.assertRaises(ValueError):
                core.validate_plan_path(path, self.repo, self.artifact)

    def test_argv(self):
        codex = self.load(verify_commands=["true"])["codex"]
        for sid in (None, SESSION):
            expected = ["codex", "exec", "--approve-for-me"]
            if sid is None:
                expected.append("--no-subagents")
            expected.extend(["-C", str(self.repo)])
            if sid:
                expected.extend(["resume", sid])
            expected.extend([
                "--ignore-user-config",
                "--ignore-rules",
                "-m",
                "gpt-6.3-astra",
                "--json",
                "--output-schema",
                "schema",
                "-o",
                "result",
                "-",
            ])
            argv = core.build_codex_argv(self.repo, codex, "schema", "result", sid)
            self.assertEqual(argv, expected)
            if sid is None:
                self.assertIn("--no-subagents", argv)
            else:
                self.assertNotIn("--no-subagents", argv)
            argv.clear()
        for sid in ("", "--dangerously-bypass-approvals-and-sandbox", "bad", 3):
            with self.assertRaises(ValueError):
                core.build_codex_argv(self.repo, codex, "schema", "result", sid)
        with self.assertRaises(ValueError):
            core.build_codex_argv(self.repo, dict(codex, model="-x"), "schema", "result")

    def test_control_paths(self):
        dangerous = [".agents/config", ".codex/config.toml", "AGENTS.md", "sub/AGENTS.md", ".git/hooks/pre-commit"]
        self.assertEqual(core.find_tampered_control_paths(dangerous + ["AGENTS.md.bak", "src/x"]), sorted(dangerous))

    def test_cli_preflight(self):
        core.check_codex_version("codex-cli 0.179.0\n", "0.179.0")
        for v in ("0.178.99", "0.179.0-beta", "x"):
            with self.assertRaises(ValueError):
                core.check_codex_version(v, "0.179.0")
        failure = dict(status="fail", summary="unreachable")
        self.assertTrue(core.parse_doctor_json(json.dumps({"checks": {"network.http": failure}}), 1))
        for key in ("auth.credentials", "config.load"):
            with self.assertRaises(ValueError):
                core.parse_doctor_json(json.dumps({"checks": {key: failure}}))
        self.assertEqual(core.build_sandbox_probe_argv()[0][:2], ["codex", "sandbox"])

    def test_jsonl_and_schema(self):
        events = core.parse_codex_jsonl(STREAM)
        self.assertEqual(events["thread_id"], SESSION)
        self.assertEqual(events["usage"], USAGE)
        self.assertEqual(events["file_changes"], [{"path": "new"}])
        self.assertEqual(events["commands"][0]["tail"].splitlines(), list(map(str, range(80, 100))))
        self.assertNotIn("aggregated_output", events["commands"][0])
        self.assertEqual(core.validate_codex_output(0, events, json.dumps(RESPONSE), SCHEMA), RESPONSE)
        for bad in (
            {},
            dict(RESPONSE, status="error"),
            dict(RESPONSE, affected_files=[1]),
            dict(RESPONSE, extra=True),
            dict(RESPONSE, summary=3),
        ):
            with self.assertRaises(ValueError):
                core.validate_codex_output(0, events, json.dumps(bad), SCHEMA)
        for code, stream in (
            (1, STREAM),
            (0, ""),
            (0, STREAM + '\n{"type":"turn.failed"}'),
            (0, STREAM + '\n{"type":"error","message":"fail"}'),
        ):
            with self.assertRaises(ValueError):
                core.validate_codex_output(code, core.parse_codex_jsonl(stream), json.dumps(RESPONSE), SCHEMA)

    def test_malformed_jsonl_preserves_events_but_fails_validation(self):
        events = core.parse_codex_jsonl("stray stdout\n" + STREAM)
        self.assertEqual(events["thread_id"], SESSION)
        self.assertEqual(events["usage"], USAGE)
        self.assertEqual(events["commands"][0]["command"], "test")
        self.assertTrue(events["turn_completed"])
        self.assertTrue(events["errors"])
        self.assertNotIn("stray stdout", str(events["errors"]))
        with self.assertRaisesRegex(ValueError, "Invalid JSON"):
            core.validate_codex_output(0, events, json.dumps(RESPONSE), SCHEMA)

    def test_incomplete_jsonl_events(self):
        incomplete = [
            {},
            {"type": "item.completed"},
            {"type": "item.completed", "item": {}},
            {"type": "item.completed", "item": {"type": "file_change"}},
        ]
        events = core.parse_codex_jsonl("\n".join(map(json.dumps, incomplete)) + "\n" + STREAM)
        self.assertEqual(events["file_changes"], [{"path": "new"}])
        self.assertEqual(events["thread_id"], SESSION)
        self.assertEqual(events["usage"], USAGE)

    def test_null_trajectory_text(self):
        report = dict(codex_warnings=[], verification=[], file_discrepancy={}, codex=RESPONSE, assumptions=[])
        steps = [dict(type="USER_INPUT", text=None), dict(type="PLANNER_RESPONSE", text="ok")]
        prompt = core.build_verifier_prompt(self.artifact, "plan", "patch", [], report, steps)
        self.assertIn("USER_INPUT: \nPLANNER_RESPONSE: ok", prompt)

    def test_warnings_and_prompts(self):
        # Cumulative turn totals alone must not falsely warn when rollout telemetry is unavailable.
        high_cumulative = dict(USAGE, input_tokens=1_500_000, output_tokens=25_000)
        unavailable = dict(source="unavailable", peak_context_tokens=None, compacted_count=0)
        self.assertEqual(core.evaluate_codex_warnings(high_cumulative, 200000, ""), [])
        self.assertEqual(core.evaluate_codex_warnings(high_cumulative, 200000, "", unavailable), [])
        for limit in (200000, 400000):
            below = dict(
                source="rollout_jsonl",
                peak_context_tokens=limit - 1,
                last_context_tokens=limit - 1,
                model_context_window=limit + 58400,
                compacted_count=0,
            )
            self.assertEqual(core.evaluate_codex_warnings(high_cumulative, limit, "", below), [])
            at_limit = dict(below, peak_context_tokens=limit)
            warnings = core.evaluate_codex_warnings(high_cumulative, limit, "", at_limit)
            self.assertEqual(len(warnings), 1)
            self.assertIn("peak context occupancy", warnings[0])
            self.assertIn("rollout_jsonl", warnings[0])
            # Forward-compatible usage.last takes precedence when present.
            native_last = dict(
                high_cumulative,
                last=dict(total_tokens=limit + 5, reasoning_output_tokens=5, input_tokens=limit),
            )
            native_warnings = core.evaluate_codex_warnings(native_last, limit, "", unavailable)
            self.assertEqual(len(native_warnings), 1)
            self.assertIn("usage_last", native_warnings[0])
        compacted_warnings = core.evaluate_codex_warnings(
            {}, 200000, "", dict(source="rollout_jsonl", peak_context_tokens=50000, compacted_count=2)
        )
        self.assertEqual(len(compacted_warnings), 1)
        self.assertIn("2 context compaction(s)", compacted_warnings[0])
        self.assertTrue(core.evaluate_codex_warnings({}, 200000, "context compacted", unavailable))
        for prompt in (core.build_resume_codex_prompt("fix"), core.build_initial_codex_prompt("go")):
            for term in ("Never weaken", "tests", "blocked_ambiguity", "blocked_sandbox"):
                self.assertIn(term, prompt)

    def test_rollout_jsonl_metrics_and_offsets(self):
        codex_home = self.repo.parent / "codex_home"
        day_dir = codex_home / "sessions" / datetime.now(timezone.utc).strftime("%Y/%m/%d")
        day_dir.mkdir(parents=True)
        # Missing rollout file returns unavailable.
        missing = core.read_rollout_context_metrics(SESSION, codex_home=codex_home)
        self.assertEqual(missing["source"], "unavailable")
        self.assertIsNone(missing["peak_context_tokens"])
        self.assertEqual(missing["next_offset"], 0)

        rollout = day_dir / f"rollout-2026-12-27T15-00-00-{SESSION}.jsonl"
        turn1_lines = [
            "not valid json",
            json.dumps({"type": "event_msg", "payload": None}),
            json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": None}}),
            json.dumps({
                "type": "event_msg",
                "payload": {
                    "type": "token_count",
                    "info": {
                        "model_context_window": 258400,
                        "last_token_usage": {
                            "input_tokens": 120000,
                            "cached_input_tokens": 90000,
                            "output_tokens": 5000,
                            "reasoning_output_tokens": 1000,
                            "total_tokens": 125000,
                        },
                    },
                },
            }),
            json.dumps({
                "type": "event_msg",
                "payload": {
                    "type": "token_count",
                    "info": {
                        "model_context_window": 258400,
                        "last_token_usage": {
                            "input_tokens": 110000,
                            "output_tokens": 4000,
                            "reasoning_output_tokens": 500,
                            "total_tokens": 114000,
                        },
                    },
                },
            }),
        ]
        rollout.write_text("\n".join(turn1_lines) + "\n", encoding="utf-8")
        m1 = core.read_rollout_context_metrics(SESSION, start_offset=0, codex_home=codex_home)
        self.assertEqual(m1["source"], "rollout_jsonl")
        self.assertEqual(m1["peak_context_tokens"], 124000)
        self.assertEqual(m1["last_context_tokens"], 113500)
        self.assertEqual(m1["peak_input_tokens"], 120000)
        self.assertEqual(m1["model_context_window"], 258400)
        self.assertEqual(m1["compacted_count"], 0)
        self.assertEqual(m1["next_offset"], rollout.stat().st_size)

        # Reading again from next_offset with no new lines reports unavailable without re-reading turn 1.
        empty = core.read_rollout_context_metrics(SESSION, start_offset=m1["next_offset"], codex_home=codex_home)
        self.assertEqual(empty["source"], "unavailable")
        self.assertEqual(empty["next_offset"], m1["next_offset"])

        # Append turn 2 with both compaction event shapes and higher occupancy.
        turn2_lines = [
            json.dumps({"type": "compacted", "payload": {}}),
            json.dumps({"type": "event_msg", "payload": {"type": "context_compacted"}}),
            json.dumps({
                "type": "event_msg",
                "payload": {
                    "type": "token_count",
                    "info": {
                        "model_context_window": 258400,
                        "last_token_usage": {
                            "input_tokens": 205000,
                            "output_tokens": 2000,
                            "reasoning_output_tokens": 1000,
                        },
                    },
                },
            }),
        ]
        with rollout.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(turn2_lines) + "\n")
        m2 = core.read_rollout_context_metrics(SESSION, start_offset=m1["next_offset"], codex_home=codex_home)
        self.assertEqual(m2["source"], "rollout_jsonl")
        self.assertEqual(m2["peak_context_tokens"], 206000)
        self.assertEqual(m2["last_context_tokens"], 206000)
        self.assertEqual(m2["compacted_count"], 2)
        self.assertEqual(m2["next_offset"], rollout.stat().st_size)

        # Fallback scan discovers archived_sessions rollouts.
        archived_sid = str(uuid.uuid4())
        archived_dir = codex_home / "archived_sessions"
        archived_dir.mkdir()
        archived = archived_dir / f"rollout-2026-01-01T00-00-00-{archived_sid}.jsonl"
        archived.write_text(
            json.dumps({"type": "event_msg", "payload": {"type": "context_compacted"}}) + "\n",
            encoding="utf-8",
        )
        m_arch = core.read_rollout_context_metrics(archived_sid, codex_home=codex_home)
        self.assertEqual(m_arch["source"], "rollout_jsonl")
        self.assertEqual(m_arch["compacted_count"], 1)
        self.assertIsNone(m_arch["peak_context_tokens"])

    def test_format_report_markdown(self):
        report = dict(
            outcome="aligned",
            codex_model="gpt-6.3-astra",
            threshold=200000,
            session_id=SESSION,
            verifier_model="inherit",
            antigravity_tokens={"total_tokens": 450, "input_tokens": 300, "output_tokens": 50, "cache_read_tokens": 100},
            tier_a_leaks="Tier A leak notice.",
            codex_warnings=["WARNING: peak context occupancy 210000 tokens reached threshold 200000."],
            telemetry_notes=[],
            preflight={"version": "0.179.0", "warnings": ["network.http: offline"]},
            usage=[USAGE],
            context_metrics=[
                dict(
                    source="rollout_jsonl",
                    peak_context_tokens=210000,
                    last_context_tokens=195000,
                    model_context_window=258400,
                    compacted_count=1,
                )
            ],
            affected_files=["src/app.py"],
            file_discrepancy={"unreported": ["extra.py"], "absent": []},
            verification=[
                {"command": "pytest", "passed": True, "exit_code": 0},
                {"command": "browser_checks", "passed": False, "summary": "header missing"},
            ],
            command_count=3,
            failed_commands=["pytest -k old"],
            assumptions=["Assumed UTF-8 input."],
            codex={"status": "completed", "summary": "Implemented feature."},
            audit={
                "verdict": "aligned",
                "summary": "Matches plan.",
                "flagged_codex_commands": [{"command": "rm -rf build", "reason": "destructive cleanup"}],
                "assumptions_audit": ["UTF-8 matches repo default."],
            },
        )
        md = core.format_report_markdown(report)
        self.assertTrue(md.startswith("> **WARNINGS (review carefully for dropped spec requirements):**"))
        for expected in (
            "WARNING: peak context occupancy 210000",
            "`gpt-6.3-astra`",
            "200000 tokens",
            "peak=210000, last=195000, window=258400, compacted=1 (source: rollout_jsonl)",
            "input=199990, cached=190000, output=10, reasoning=5",
            "`inherit`",
            "total_tokens=450",
            "Tier A leak notice.",
            "network.http: offline",
            "`src/app.py`",
            "unreported: `extra.py`",
            "PASS: `pytest` (exit 0)",
            "FAIL: `browser_checks` (header missing)",
            "Notable: `rm -rf build` - destructive cleanup",
            "Failed: `pytest -k old`",
            "Assumed UTF-8 input.",
            "Implemented feature.",
            SESSION,
        ):
            self.assertIn(expected, md)
        self.assertNotIn("\u2014", md)

    def test_workflow_source(self):
        source = WORKFLOW.read_text()
        for flag in core.FORBIDDEN_FLAGS | {
            "danger-full-access",
            "sandbox_mode",
            "approval_policy",
            "--add-dir",
            "--sandbox",
            "-sdanger-full-access",
        }:
            self.assertNotIn(flag, source)
        self.assertEqual(source.count("with_budget("), 1)
        for path in (ROOT / "resources").glob("*.json"):
            json.loads(path.read_bytes())
        for key in ("minLength", "maxLength"):
            self.assertNotIn(key, json.dumps(SCHEMA))


class ProcessTests(Fixture):
    async def exercise_group(self, cancel):
        marker = self.repo / "ready"
        child = (
            "import os, signal, time\n"
            "def stopped(*args):\n"
            "    open('stopped', 'w').close()\n"
            "    os._exit(0)\n"
            "signal.signal(signal.SIGTERM, stopped)\n"
            "open('ready', 'w').close()\n"
            "time.sleep(30)\n"
        )
        parent = f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', {child!r}])\ntime.sleep(30)"
        task = asyncio.create_task(
            core.run_subprocess_managed([sys.executable, "-c", parent], self.repo, 10 if cancel else 1)
        )
        if cancel:
            for _ in range(200):
                if marker.exists():
                    break
                await asyncio.sleep(0.01)
            task.cancel()
        started = asyncio.get_running_loop().time()
        with self.assertRaises(asyncio.CancelledError if cancel else asyncio.TimeoutError):
            await task
        self.assertLess(asyncio.get_running_loop().time() - started, 2.5)
        self.assertTrue(marker.exists())
        self.assertTrue((self.repo / "stopped").exists())

    async def test_timeout(self):
        await self.exercise_group(False)

    async def test_cancel(self):
        await self.exercise_group(True)

    async def test_nested_cancel_still_kills_and_drains(self):
        started = asyncio.Event()
        terminating = asyncio.Event()
        killed = asyncio.Event()
        drained = asyncio.Event()

        async def communicate(stdin):
            started.set()
            await killed.wait()
            drained.set()
            return b"", b""

        def signal_group(pid, sig):
            self.assertEqual(pid, 123)
            if sig == signal.SIGTERM:
                terminating.set()
            elif sig == signal.SIGKILL:
                killed.set()

        proc = Mock(pid=123, returncode=None, communicate=communicate)
        with (
            patch.object(asyncio, "create_subprocess_exec", return_value=proc),
            patch.object(os, "killpg", side_effect=signal_group),
        ):
            task = asyncio.create_task(core.run_subprocess_managed(["test"], self.repo, 10))
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            await asyncio.wait_for(terminating.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(killed.is_set())
            self.assertTrue(drained.is_set())

    async def test_stdin_and_shell(self):
        proc = await core.run_subprocess_managed(["cat"], self.repo, 3, stdin=b"closed")
        self.assertEqual(proc.stdout, "closed")
        proc = await core.run_subprocess_managed("printf ok && exit 7", self.repo, 3, shell=True)
        self.assertEqual((proc.stdout, proc.returncode), ("ok", 7))


class RepositoryTests(Fixture):
    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.launch: AsyncMock
        self.agent: AsyncMock
        self.prompts: list[tuple[list[str], str]]

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        (self.repo / "tracked").write_text("staged\n")
        self.git("add", "tracked")
        (self.repo / "tracked").write_text("dirty\n")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=self.repo)

    async def test_dirty_tree(self):
        index = self.repo / ".git/index"
        original = index.read_bytes()
        base = await core.snapshot_git_tree(self.repo)
        self.assertEqual(await core.validate_base_tree(self.repo, base), base)
        with self.assertRaises(ValueError):
            await core.validate_base_tree(self.repo, "--help")
        (self.repo / "tracked").write_text("edited\n")
        (self.repo / "new").write_text("untracked\n")
        after = await core.snapshot_git_tree(self.repo)
        diff, names = await core.diff_git_trees(self.repo, base, after)
        self.assertEqual(names, ["new", "tracked"])
        self.assertIn("-dirty\n+edited", diff)
        self.assertIn("+untracked", diff)
        self.assertNotIn("staged", diff)
        self.assertEqual(original, index.read_bytes())

    async def test_ignored_controls(self):
        (self.repo / ".gitignore").write_text(".agents/\nAGENTS.md\n")
        before = await core.control_snapshot(self.repo)
        self.config.write_text("{}")
        (self.repo / "AGENTS.md").write_text("changed")
        (self.repo / ".git/hooks").mkdir(exist_ok=True)
        (self.repo / ".git/hooks/pre-commit").write_text("changed")
        after = await core.control_snapshot(self.repo)
        for path in (".agents/handoff-to-codex.json", "AGENTS.md", ".git/hooks/pre-commit"):
            self.assertNotEqual(before.get(path), after.get(path))

    async def workflow(
        self,
        verdicts: Sequence[str] = ("aligned",),
        change: Optional[Callable[[], Any]] = None,
        status: str = "completed",
        budget_error: bool = False,
        rollout_tokens: Optional[Sequence[int]] = None,
        **inputs: Any,
    ) -> dict[str, Any]:
        # Run the actual top-level await entry point with local Antigravity primitives.
        class BudgetExceeded(Exception):
            pass

        async def budget(run: Callable[[str], Any], **limits: Any) -> None:
            if budget_error:
                raise BudgetExceeded("wall clock")
            await run("scope")

        decisions = iter(verdicts)

        async def reviewer(prompt: str, **options: Any) -> dict[str, Any]:
            self.assertEqual(options["model"], "inherit")
            self.assertIn("fresh context window", prompt)
            if "Browser" in options["role"]:
                return dict(passed=True, summary="ok")
            self.assertLess(len(prompt), 20000)
            return dict(verdict=next(decisions), mechanical_fixes=["fix"])

        self.launch = AsyncMock(side_effect=budget)
        self.agent = AsyncMock(side_effect=reviewer)
        self.prompts = []
        output = Mock()
        codex_home = self.repo.parent / "codex_home"
        rollout_iter = iter(rollout_tokens or ())
        runtime: dict[str, Any] = dict(
            args=dict(skill_dir=str(ROOT), plan_path=str(self.plan), artifact_dir=str(self.artifact), **inputs),
            phase=Mock(),
            log=Mock(),
            print=output,
            with_budget=self.launch,
            tokens_used=lambda scope=None: {"total_tokens": 23},
            BudgetExceeded=BudgetExceeded,
            agent=self.agent,
            trajectory=AsyncMock(return_value=[dict(type="USER_INPUT", text="x" * 40000)]),
        )
        real = core.run_subprocess_managed

        async def simulate(argv: Any, cwd: Any, timeout: float, **options: Any) -> Any:
            if argv[0] != "codex":
                return await real(argv, cwd, timeout, **options)
            self.prompts.append((argv, options["stdin"].decode()))
            if change:
                change()
            (self.repo / "new").write_text("added")
            peak = next(rollout_iter, None)
            if peak is not None:
                day_dir = codex_home / "sessions" / datetime.now(timezone.utc).strftime("%Y/%m/%d")
                day_dir.mkdir(parents=True, exist_ok=True)
                rollout = day_dir / f"rollout-2026-12-27T15-00-00-{SESSION}.jsonl"
                with rollout.open("a", encoding="utf-8") as fh:
                    fh.write(
                        json.dumps({
                            "type": "event_msg",
                            "payload": {
                                "type": "token_count",
                                "info": {
                                    "model_context_window": 258400,
                                    "last_token_usage": {
                                        "input_tokens": peak,
                                        "output_tokens": 100,
                                        "reasoning_output_tokens": 100,
                                        "total_tokens": peak + 100,
                                    },
                                },
                            },
                        })
                        + "\n"
                    )
            response = dict(RESPONSE, status=status)
            Path(argv[argv.index("-o") + 1]).write_text(json.dumps(response))
            return subprocess.CompletedProcess(argv, 0, STREAM, "")

        # Intercept only Codex. Keep dynamic module loading, Git and shell execution real.
        loader = importlib.util.module_from_spec

        def module(spec: Any) -> Any:
            loaded = loader(spec)
            assert spec is not None and spec.loader is not None
            original = spec.loader.exec_module

            def inject(target: Any) -> None:
                original(target)
                target.preflight = AsyncMock(return_value={"version": "0.179.0"})
                target.run_subprocess_managed = simulate

            setattr(spec.loader, "exec_module", inject)
            return loaded

        code = compile(LAUNCHER.read_text(), str(LAUNCHER), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
        with (
            patch("importlib.util.module_from_spec", side_effect=module),
            patch.object(Path, "cwd", return_value=self.repo),
            patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}),
        ):
            await eval(code, runtime)
        output.assert_called_once()
        payload = output.call_args.args[0]
        self.assertNotIn("aggregated_output", payload)
        self.assertNotIn("thread.started", payload)
        report = json.loads(payload)
        self.assertNotIn("error", report, report)
        self.assertEqual(report["antigravity_tokens"]["total_tokens"], 23)
        self.assertIn("report_markdown", report)
        return report

    async def test_audit_retry_and_browser(self):
        self.load(verify_commands=["true"], verification={"browser_checks": ["home"]})
        report = await self.workflow(("mechanical_fix", "aligned"), rollout_tokens=(120000, 205000))
        self.assertEqual(report["outcome"], "aligned")
        self.assertEqual(report["session_id"], SESSION)
        self.assertEqual(report["affected_files"], ["new"])
        self.assertEqual(report["usage"], [USAGE, USAGE])
        self.assertEqual(len(report["context_metrics"]), 2)
        self.assertEqual(report["context_metrics"][0]["peak_context_tokens"], 120000)
        self.assertEqual(report["context_metrics"][1]["peak_context_tokens"], 205000)
        self.assertEqual(len(report["codex_warnings"]), 1)
        self.assertIn("205000", report["codex_warnings"][0])
        self.assertTrue(report["report_markdown"].startswith("> **WARNINGS"))
        self.assertEqual(self.launch.await_count, 1)
        self.assertEqual(self.launch.call_args.kwargs, dict(max_tokens=400000, max_seconds=1800, max_agents=6))
        self.assertEqual(self.agent.await_count, 4)
        self.assertIn("resume", self.prompts[1][0])
        self.assertIn("Never weaken", self.prompts[1][1])
        self.assertIn("+added", Path(report["audit_files"]["diff"]).read_text())
        commands = json.loads(Path(report["audit_files"]["commands"]).read_bytes())
        self.assertEqual(len(commands), 2)
        self.assertEqual(set(commands[0]), {"command", "exit_code", "status", "tail"})

    async def test_red_exhaustion(self):
        self.load(verify_commands=["echo failing && exit 1"])
        report = await self.workflow()
        self.assertEqual(report["outcome"], "exhausted")
        self.assertEqual(len(self.prompts), 3)
        self.assertEqual(report["codex_warnings"], [])
        self.assertEqual(len(report["telemetry_notes"]), 3)
        self.assertEqual(report["context_metrics"][0]["source"], "unavailable")
        self.assertIn("failing", self.prompts[1][1])
        self.assertIn("Never weaken", self.prompts[2][1])
        self.agent.assert_not_awaited()

    async def test_tamper_prevents_shell(self):
        self.load(verify_commands=["touch unexpected"])
        report = await self.workflow(change=lambda: self.config.write_text("{}"))
        self.assertEqual(report["outcome"], "escalate_human")
        self.assertIn(".agents/handoff-to-codex.json", report["tampered_paths"])
        self.assertFalse((self.repo / "unexpected").exists())
        self.agent.assert_not_awaited()

    async def test_block_and_resume(self):
        first = await self.workflow(status="blocked_sandbox", rollout_tokens=(210000,))
        self.assertEqual(first["outcome"], "blocked")
        self.assertEqual(len(first["codex_warnings"]), 1)
        self.agent.assert_not_awaited()
        # Resuming starts reading at the rollout file's end so turn 1's 210k peak does not re-warn.
        result = await self.workflow(
            ("escalate_human",),
            resume_session_id=first["session_id"],
            resume_prompt="decision",
            base_tree=first["base_tree"],
            rollout_tokens=(90000,),
        )
        self.assertEqual(result["outcome"], "escalate_human")
        self.assertEqual(result["base_tree"], first["base_tree"])
        self.assertEqual(result["context_metrics"][0]["peak_context_tokens"], 90000)
        self.assertEqual(result["codex_warnings"], [])
        self.assertIn("resume", self.prompts[0][0])
        self.assertIn("decision", self.prompts[0][1])

    async def test_budget_exhaustion(self):
        report = await self.workflow(budget_error=True)
        self.assertEqual(report["outcome"], "exhausted")
        self.assertEqual(report["budget_error"], "wall clock")

    async def test_resume_cannot_retrust_control_change(self):
        first = await self.workflow(status="blocked_ambiguity")
        self.config.write_text('{"verify_commands":["touch unexpected"]}')
        report = await self.workflow(
            resume_session_id=first["session_id"], resume_prompt="continue", base_tree=first["base_tree"]
        )
        self.assertEqual(report["outcome"], "escalate_human")
        self.assertFalse(self.prompts)
        self.assertFalse((self.repo / "unexpected").exists())
