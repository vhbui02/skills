import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "scripts/hooks/block_codex_dangerous_flags.py"
WORKFLOW = ROOT / "scripts/handoff_workflow.ipy"


class HookTests(unittest.TestCase):
    def invoke(self, payload):
        proc = subprocess.run([sys.executable, str(HOOK)], text=True, input=payload, capture_output=True, timeout=5)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        result = json.loads(proc.stdout)
        self.assertEqual(set(result), {"decision", "reason"})
        return result

    def check(self, expected, **args):
        name = "run_command" if "CommandLine" in args else "run_workflow"
        payload = {"toolCall": {"name": name, "args": args}, "cwd": str(ROOT)}
        self.assertEqual(self.invoke(json.dumps(payload))["decision"], expected, args)

    def test_denied_in_commands_and_workflows(self):
        for flag in (
            "--dangerously-bypass-approvals-and-sandbox",
            "--yolo",
            '--dangerously-bypass-""approvals-and-sandbox',
            "--dangerously-bypass-hook-trust",
            "-s danger-full-access",
            "-sdanger-full-access",
            "-s=danger-full-access",
            "--sandbox=danger-full-access",
            '--sandbox "danger-full-access"',
            "-c sandbox_mode=danger-full-access",
            "-c approval_policy=never",
            "--config='approval_policy=\"never\"'",
            '-c"sandbox_mode=read-only"',
            "--config 'sandbox_mode = \"danger-full-access\"'",
            "-p custom",
            "-pcustom",
            "--profile custom",
            "--profile=custom",
            "--add-dir /",
            "--add-dir=/",
        ):
            with self.subTest(flag=flag):
                command = "env FOO=1 codex exec " + flag
                self.check("deny", CommandLine=command)
                self.check("deny", Script=command)

    def test_shell_segments(self):
        for line in (
            "true; codex --yolo",
            "echo x && codex --yolo",
            "false || codex --yolo",
            "echo x | codex --yolo",
            "echo $(codex --yolo)",
            'echo "$(codex --yolo)"',
            "true\ncodex --yolo",
            "echo " + chr(96) + "codex --yolo" + chr(96),
            "X=x command nohup exec /usr/bin/codex --yolo",
            "env FOO=1 codex --yolo",
            "env -u HOME codex --yolo",
        ):
            self.check("deny", CommandLine=line)

    def test_safe(self):
        for line in (
            "codex exec --approve-for-me --no-subagents --ignore-user-config --ignore-rules -m gpt-6.3-astra",
            "codex exec -s workspace-write --no-subagents -m gpt-6.3-astra",
            "codex -c model=example",
            "codex --add-dir /tmp",
        ):
            self.check("allow", CommandLine=line)
            self.check("allow", Script=line)
        self.check("allow", CommandLine="grep -- --yolo skills/in-progress/handoff-to-codex/SKILL.md")
        self.check("allow", CommandLine="echo 'x; codex --yolo'")
        self.check("allow", CommandLine="echo codex --yolo | grep codex")
        self.check("allow", ScriptPath=str(WORKFLOW), Args={"skill_dir": str(ROOT)})

    def test_workflow_prose_and_unrelated_commands(self):
        self.check("allow", Script='subprocess.run(["mkdir", "-p", "/tmp/x"])')
        self.check("allow", Script='subprocess.run(["pytest", "-p", "plugin"])', Args={"description": "Codex test run"})
        self.check(
            "allow", ScriptPath=str(WORKFLOW), Args={"skill_dir": str(ROOT), "resume_prompt": "Fix the -p flag parser"}
        )
        self.check("allow", ScriptPath=str(WORKFLOW), Args={"argv": ["git", "diff", "-p"]})

    def test_workflow_codex_flags(self):
        self.check("deny", Script='subprocess.run(["codex", "-p", "custom"])')
        self.check("deny", Script="pass", Args={"argv": ["codex", "-p", "custom"]})
        self.check("deny", Script="pass", Args={"command": "codex --profile custom"})
        for literal in (
            "--dangerously-bypass-approvals-and-sandbox",
            "--yolo",
            "--dangerously-bypass-hook-trust",
            "danger-full-access",
            "sandbox_mode",
            "approval_policy",
        ):
            with self.subTest(literal=literal):
                self.check("deny", Script="run(CODEX)", Args={"options": {"flags": [literal]}})

    def test_hook_examples(self):
        hooks = json.loads((ROOT / "resources/hooks.example.json").read_bytes())
        plugin = hooks["block-codex-dangerous-flags"]
        pilot = hooks["block-codex-dangerous-flags-pilot"]
        self.assertTrue(plugin.get("enabled", True))
        self.assertIs(pilot["enabled"], False)
        for entry, prefix in ((plugin, "./skills/handoff-to-codex"), (pilot, "/ABS/PATH/TO/handoff-to-codex")):
            (group,) = entry["PreToolUse"]
            self.assertEqual(group["matcher"], "run_command|run_workflow")
            command = f"python3 {prefix}/scripts/hooks/block_codex_dangerous_flags.py"
            self.assertEqual(group["hooks"], [dict(type="command", command=command, timeout=5)])

    def test_script_and_args(self):
        self.check("deny", Script='flag="--yolo"\nsubprocess.run(["codex", flag])')
        self.check("deny", Script='subprocess.run(["codex", "--sandbox", "danger-full-access"])')
        self.check("deny", ScriptPath=str(WORKFLOW), Args={"argv": ["codex", "--yolo"]})
        self.check("deny", Script="pass", Args={"command": "codex --config approval_policy=never"})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "handoff_workflow.py"
            path.write_text('subprocess.run(["codex", "--yolo"])')
            self.check("deny", ScriptPath=str(path))

    def test_launcher_checks_workflow_source(self):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / "scripts"
            scripts.mkdir()
            launcher = scripts / WORKFLOW.name
            launcher.write_text(WORKFLOW.read_text())
            launcher.with_suffix(".py").write_text('subprocess.run(["codex", "--yolo"])')
            self.check("deny", ScriptPath=str(launcher), Args={"skill_dir": folder})
            self.check("ask", ScriptPath=str(launcher), Args={"skill_dir": str(ROOT)})

    def test_bad_input(self):
        for payload in ("not json", "{}", "null"):
            self.assertEqual(
                self.invoke(payload), dict(decision="ask", reason="Hook parse error; review tool call manually.")
            )
        self.check("ask", CommandLine="codex 'unterminated")
        self.check("ask", ScriptPath="missing.py")
