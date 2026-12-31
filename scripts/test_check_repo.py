"""Unit tests for scripts/check-repo.py."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CHECK_REPO_PATH = Path(__file__).resolve().with_name("check-repo.py")


def _load_module():
    spec = importlib.util.spec_from_file_location("check_repo_mod", CHECK_REPO_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CheckRepoTests(unittest.TestCase):
    def make_repo(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        repo = Path(folder.name)
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
        subprocess.check_call(
            ["git", "-c", "core.hooksPath=/dev/null", "init", "-q"],
            cwd=repo,
            env=env,
        )
        (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n.tmp/\n", encoding="utf-8")
        (repo / ".claude-plugin").mkdir()
        (repo / "docs/engineering").mkdir(parents=True)
        (repo / "skills/engineering/demo/agents").mkdir(parents=True)
        (repo / "skills/in-progress/beta/agents").mkdir(parents=True)

        (repo / "package.json").write_text(json.dumps({"version": "1.0.0"}), encoding="utf-8")
        (repo / ".claude-plugin/plugin.json").write_text(
            json.dumps({"version": "1.0.0", "skills": ["./skills/engineering/demo"]}),
            encoding="utf-8",
        )
        (repo / "README.md").write_text(
            "- **[demo](./skills/engineering/demo/SKILL.md)**: Demo.\n",
            encoding="utf-8",
        )
        (repo / "CHANGELOG.md").write_text("Legacy \u2014 changelog.\n", encoding="utf-8")
        (repo / "docs/engineering/demo.md").write_text("# Demo\n", encoding="utf-8")
        (repo / "skills/engineering/README.md").write_text(
            "- **[demo](./demo/SKILL.md)**: Demo.\n",
            encoding="utf-8",
        )
        (repo / "skills/in-progress/README.md").write_text(
            "- **[beta](./beta/SKILL.md)**: Beta.\n",
            encoding="utf-8",
        )
        (repo / "skills/engineering/demo/SKILL.md").write_text(
            "---\nname: demo\ndescription: Demo skill.\ndisable-model-invocation: true\n---\n\nBody.\n",
            encoding="utf-8",
        )
        (repo / "skills/engineering/demo/agents/openai.yaml").write_text(
            "interface:\n  display_name: Demo\npolicy:\n  allow_implicit_invocation: false\n",
            encoding="utf-8",
        )
        (repo / "skills/in-progress/beta/SKILL.md").write_text(
            "---\nname: beta\ndescription: >-\n  Multi-line description.\n---\n\nBody.\n",
            encoding="utf-8",
        )
        (repo / "skills/in-progress/beta/agents/openai.yaml").write_text(
            "interface:\n  display_name: Beta\n",
            encoding="utf-8",
        )
        return repo

    def test_clean_repo_passes_without_config_file(self) -> None:
        mod = _load_module()
        repo = self.make_repo()
        results = mod.run_checks(repo, staged_only=False, skip_validators=True)
        for name, passed, detail in results:
            self.assertTrue(passed, f"{name} failed: {detail}")

    def test_catches_unquoted_colon_em_dash_mismatch_and_bytecode(self) -> None:
        mod = _load_module()
        repo = self.make_repo()
        (repo / "skills/in-progress/beta/SKILL.md").write_text(
            "---\nname: beta\ndescription: Bad: colon\n---\n\nHas \u2014 dash.\n",
            encoding="utf-8",
        )
        (repo / "skills/engineering/demo/agents/openai.yaml").write_text(
            "interface:\n  display_name: Demo\n",
            encoding="utf-8",
        )
        cache = repo / "skills/in-progress/beta/__pycache__"
        cache.mkdir()
        (cache / "bad.cpython-312.pyc").write_bytes(b"pyc")

        by_name = {name: (passed, detail) for name, passed, detail in mod.run_checks(repo, skip_validators=True)}
        self.assertFalse(by_name["skill_frontmatter"][0])
        self.assertFalse(by_name["invocation_parity"][0])
        self.assertFalse(by_name["em_dash_and_ascii_comments"][0])
        self.assertFalse(by_name["no_ignored_tracked_or_bytecode"][0])


if __name__ == "__main__":
    unittest.main()
