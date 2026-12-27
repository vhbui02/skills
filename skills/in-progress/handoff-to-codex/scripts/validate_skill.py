"""Single-command deterministic validation gate for handoff-to-codex."""

from __future__ import annotations

import argparse
import ast
import importlib.util
import io
import json
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = frozenset({".md", ".py", ".json", ".yaml", ".yml", ".sh", ".txt"})
EM_DASH = "\u2014"
EXTRA_WORKFLOW_FORBIDDEN = frozenset({
    "danger-full-access",
    "sandbox_mode",
    "approval_policy",
    "--add-dir",
    "--sandbox",
    "-sdanger-full-access",
})


def _iter_files(root: Path, suffixes: frozenset[str] | None = None) -> list[Path]:
    found: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if "__pycache__" in path.parts or ".git" in path.parts:
            continue
        if suffixes is not None and path.suffix.lower() not in suffixes:
            continue
        found.append(path)
    return found


def check_unit_tests(skill_dir: Path) -> tuple[bool, str]:
    tests_dir = skill_dir / "tests"
    if not tests_dir.is_dir():
        return False, f"Missing tests directory: {tests_dir}"
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(tests_dir), "-v"],
        cwd=skill_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return True, "All unit tests passed."
    tail = (proc.stdout + "\n" + proc.stderr).strip()[-1000:]
    return False, f"Unit tests failed (exit {proc.returncode}): {tail}"


def check_python_compile(skill_dir: Path) -> tuple[bool, str]:
    py_files = _iter_files(skill_dir, frozenset({".py"}))
    if not py_files:
        return False, "No Python files found."
    workflow_path = (skill_dir / "scripts/handoff_workflow.py").resolve()
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        for index, path in enumerate(py_files):
            resolved = path.resolve()
            if resolved == workflow_path:
                try:
                    source = resolved.read_text(encoding="utf-8")
                    compile(source, str(resolved), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
                except SyntaxError as exc:
                    errors.append(f"{path.relative_to(skill_dir)}: {exc}")
            else:
                try:
                    cfile = str(Path(tmp) / f"compiled_{index}.pyc")
                    py_compile.compile(str(resolved), cfile=cfile, doraise=True)
                except py_compile.PyCompileError as exc:
                    errors.append(f"{path.relative_to(skill_dir)}: {exc}")
    if errors:
        return False, "; ".join(errors)
    return True, f"Compiled {len(py_files)} Python file(s) cleanly."


def check_resources_json(skill_dir: Path) -> tuple[bool, str]:
    resources_dir = skill_dir / "resources"
    json_files = sorted(resources_dir.glob("*.json")) if resources_dir.is_dir() else []
    if not json_files:
        return False, "No JSON files found under resources/."
    errors: list[str] = []
    for path in json_files:
        try:
            data = json.loads(path.read_bytes())
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if path.name == "codex_output.schema.json":
            serialized = json.dumps(data)
            for forbidden_key in ("minLength", "maxLength"):
                if forbidden_key in serialized:
                    errors.append(f"{path.name} contains unsupported schema key: {forbidden_key}")
    if not (resources_dir / "codex_output.schema.json").is_file():
        errors.append("Missing resources/codex_output.schema.json")
    if errors:
        return False, "; ".join(errors)
    return True, f"Validated {len(json_files)} resource JSON file(s)."


def check_invocation_and_fresh_context(skill_dir: Path) -> tuple[bool, str]:
    skill_md = skill_dir / "SKILL.md"
    openai_yaml = skill_dir / "agents/openai.yaml"
    errors: list[str] = []
    if not skill_md.is_file():
        return False, "Missing SKILL.md"
    skill_text = skill_md.read_text(encoding="utf-8")
    frontmatter_match = re.match(r"\A---\n(.*?)\n---\n", skill_text, re.DOTALL)
    if not frontmatter_match:
        errors.append("SKILL.md missing YAML frontmatter")
    elif not re.search(r"(?m)^disable-model-invocation:\s*true\s*$", frontmatter_match.group(1)):
        errors.append("SKILL.md frontmatter must set disable-model-invocation: true")
    if "fresh context window" not in skill_text.lower():
        errors.append("SKILL.md must explicitly require a fresh context window for workflow agents")

    if not openai_yaml.is_file():
        errors.append("Missing agents/openai.yaml")
    else:
        yaml_text = openai_yaml.read_text(encoding="utf-8")
        if not re.search(r"(?m)^policy:\s*$", yaml_text) or not re.search(
            r"(?m)^\s+allow_implicit_invocation:\s*false\s*$", yaml_text
        ):
            errors.append("agents/openai.yaml must set policy.allow_implicit_invocation: false")
    if errors:
        return False, "; ".join(errors)
    return True, "Invocation metadata and fresh-context-window wording verified."


def check_em_dash_and_ascii_comments(skill_dir: Path) -> tuple[bool, str]:
    errors: list[str] = []
    for path in _iter_files(skill_dir, TEXT_SUFFIXES):
        text = path.read_text(encoding="utf-8")
        if EM_DASH in text:
            errors.append(f"Em-dash found in {path.relative_to(skill_dir)}")
        if path.suffix.lower() == ".py":
            try:
                for token in tokenize.generate_tokens(io.StringIO(text).readline):
                    if token.type == tokenize.COMMENT and any(ord(ch) >= 128 for ch in token.string):
                        errors.append(
                            f"Non-ASCII comment in {path.relative_to(skill_dir)} line {token.start[0]}"
                        )
            except tokenize.TokenError as exc:
                errors.append(f"Tokenize error in {path.relative_to(skill_dir)}: {exc}")
    if errors:
        return False, "; ".join(errors)
    return True, "Zero em-dashes and strictly ASCII Python comments verified."


def check_workflow_forbidden_literals(skill_dir: Path) -> tuple[bool, str]:
    workflow_path = skill_dir / "scripts/handoff_workflow.py"
    core_path = skill_dir / "scripts/handoff_core.py"
    if not workflow_path.is_file():
        return False, "Missing scripts/handoff_workflow.py"
    forbidden = set(EXTRA_WORKFLOW_FORBIDDEN)
    if core_path.is_file():
        spec = importlib.util.spec_from_file_location("_validate_core", core_path)
        if spec is not None and spec.loader is not None:
            module: Any = importlib.util.module_from_spec(spec)
            sys.dont_write_bytecode = True
            spec.loader.exec_module(module)
            forbidden.update(getattr(module, "FORBIDDEN_FLAGS", ()))
    source = workflow_path.read_text(encoding="utf-8")
    hits = sorted(literal for literal in forbidden if literal in source)
    if hits:
        return False, "Forbidden Codex literals found in handoff_workflow.py: " + ", ".join(hits)
    return True, "Zero forbidden Codex flag literals in handoff_workflow.py."


def check_plugin_dir(plugin_dir: Path) -> tuple[bool, str]:
    resolved = plugin_dir.resolve()
    if not resolved.is_dir():
        return False, f"Plugin directory not found: {resolved}"
    errors: list[str] = []

    manifest_path = resolved / "plugin.json"
    if not manifest_path.is_file():
        errors.append("Missing plugin.json")
    else:
        try:
            manifest = json.loads(manifest_path.read_bytes())
            if not isinstance(manifest, dict) or not manifest.get("name"):
                errors.append("plugin.json must be a JSON object with a non-empty name")
        except Exception as exc:
            errors.append(f"Invalid plugin.json: {exc}")

    hooks_path = resolved / "hooks.json"
    if not hooks_path.is_file():
        errors.append("Missing root hooks.json")
    else:
        try:
            hooks = json.loads(hooks_path.read_bytes())
            if not isinstance(hooks, dict) or not hooks:
                errors.append("hooks.json must be a non-empty JSON object")
        except Exception as exc:
            errors.append(f"Invalid hooks.json: {exc}")

    rules_path = resolved / "rules/AGENTS.md"
    if not rules_path.is_file():
        errors.append("Missing rules/AGENTS.md")
    else:
        rules_text = rules_path.read_text(encoding="utf-8")
        if rules_text.startswith("---"):
            errors.append("rules/AGENTS.md must not include YAML frontmatter")

    for path in _iter_files(resolved, TEXT_SUFFIXES):
        if EM_DASH in path.read_text(encoding="utf-8"):
            errors.append(f"Em-dash found in plugin file {path.relative_to(resolved)}")

    agy_bin = shutil.which("agy")
    if agy_bin and not errors:
        proc = subprocess.run(
            [agy_bin, "plugin", "validate", "--strict", "--json", str(resolved)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stdout + "\n" + proc.stderr).strip()[-600:]
            errors.append(f"agy plugin validate --strict failed: {detail}")

    if errors:
        return False, "; ".join(errors)
    suffix = " (including agy plugin validate --strict)" if agy_bin else " (agy CLI not on PATH; skipped CLI check)"
    return True, f"Plugin directory verified{suffix}."


def run_validations(skill_dir: Path, plugin_dir: Path | None = None) -> list[tuple[str, bool, str]]:
    resolved_skill = skill_dir.resolve()
    results: list[tuple[str, bool, str]] = [
        ("unit_tests", *check_unit_tests(resolved_skill)),
        ("python_compile", *check_python_compile(resolved_skill)),
        ("resources_json", *check_resources_json(resolved_skill)),
        ("invocation_and_fresh_context", *check_invocation_and_fresh_context(resolved_skill)),
        ("em_dash_and_ascii_comments", *check_em_dash_and_ascii_comments(resolved_skill)),
        ("workflow_forbidden_literals", *check_workflow_forbidden_literals(resolved_skill)),
    ]
    if plugin_dir is not None:
        results.append(("plugin_bundle", *check_plugin_dir(plugin_dir)))
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate the handoff-to-codex skill and optional plugin bundle.")
    parser.add_argument(
        "--skill-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="Skill root directory (default: parent of scripts/).",
    )
    parser.add_argument(
        "--plugin-dir",
        default=None,
        help="Optional packaged Antigravity plugin directory to validate.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parsed = build_parser().parse_args(argv)
    skill_dir = Path(parsed.skill_dir)
    plugin_dir = Path(parsed.plugin_dir) if parsed.plugin_dir else None
    results = run_validations(skill_dir, plugin_dir)
    all_passed = True
    for name, passed, detail in results:
        label = "PASS" if passed else "FAIL"
        print(f"[{label}] {name}: {detail}")
        if not passed:
            all_passed = False
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
