"""Sandboxed preflight check for handoff-to-codex. Emits structured JSON on stdout."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

EXAMPLE_CONFIG_SNIPPET = """{
  "verify_commands": [
    "npm run build", "npm test"
  ]
}"""

HOST_EXEC_NOTICE = (
    "Phase 3 runs trusted verify_commands on the host, and those commands may execute "
    "Codex-edited repository code even with a frozen config."
)

WORKFLOW_DESCRIPTION = "Implement the approved plan, verify behavior, and audit rationale"

EXCLUDED_DIRS = frozenset({"scratch", "tmp", "__pycache__"})
EXCLUDED_FILENAMES = frozenset({"task.md", "walkthrough.md", "notes.md", "scratch.md"})


def load_core(skill_dir: Path) -> Any:
    core_path = (skill_dir / "scripts/handoff_core.py").resolve()
    if skill_dir not in core_path.parents or not core_path.is_file():
        raise ValueError("Missing scripts/handoff_core.py in skill directory.")
    spec = importlib.util.spec_from_file_location("handoff_core", core_path)
    if spec is None or spec.loader is None:
        raise ImportError("Unable to load scripts/handoff_core.py.")
    module: Any = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    module.validate_skill_dir(skill_dir)
    return module


def discover_plan_candidates(artifact_dir: Path) -> list[Path]:
    candidates: list[Path] = []
    for path in sorted(artifact_dir.rglob("*.md")):
        if path.is_symlink() or not path.is_file():
            continue
        rel_parts = path.relative_to(artifact_dir).parts
        if any(part.startswith(".") or part.lower() in EXCLUDED_DIRS for part in rel_parts[:-1]):
            continue
        if path.name.startswith(".") or path.name.lower() in EXCLUDED_FILENAMES:
            continue
        try:
            stat_info = path.stat()
            if stat_info.st_size == 0 or stat_info.st_size > 512 * 1024:
                continue
            if not path.read_text(encoding="utf-8").strip():
                continue
        except (OSError, UnicodeDecodeError):
            continue
        candidates.append(path.resolve())
    return candidates


def check_git_status(workspace: Path) -> tuple[bool, list[str], str | None]:
    proc = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "status", "--porcelain"],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip() or f"git status exited {proc.returncode}"
        return False, [], err
    lines = [line for line in proc.stdout.splitlines() if line]
    dirty_files = [line[3:] if len(line) > 3 else line for line in lines]
    return bool(lines), dirty_files, None


def run_preflight(
    *,
    skill_dir: Path,
    workspace: Path,
    artifact_dir: Path,
    plan: str | None = None,
    codex_model: str | None = None,
    resume_session_id: str | None = None,
    resume_prompt: str | None = None,
    base_tree: str | None = None,
) -> dict[str, Any]:
    resolved_skill = skill_dir.resolve()
    example_path = str(resolved_skill / "resources/handoff-to-codex.example.json")
    try:
        core = load_core(resolved_skill)
    except Exception as exc:
        return {"status": "config_error", "error": str(exc)}

    resolved_workspace = workspace.resolve()
    if not resolved_workspace.is_dir():
        return {"status": "config_error", "error": f"Workspace directory not found: {resolved_workspace}"}

    resolved_artifact = artifact_dir.resolve()
    if not resolved_artifact.is_dir():
        return {"status": "config_error", "error": f"Artifact directory not found: {resolved_artifact}"}

    # Step 1: Resolve and validate the approved Markdown plan.
    if plan is not None and plan.strip():
        try:
            plan_path = core.validate_plan_path(plan.strip(), resolved_workspace, resolved_artifact)
            if not plan_path.read_text(encoding="utf-8").strip():
                raise ValueError("Provide a nonempty approved Markdown plan.")
        except Exception as exc:
            return {"status": "config_error", "error": str(exc)}
    else:
        candidates = discover_plan_candidates(resolved_artifact)
        if not candidates:
            return {
                "status": "missing_plan",
                "message": "No approved Markdown plan found on disk. Save the plan and pass --plan.",
                "artifact_dir": str(resolved_artifact),
            }
        if len(candidates) > 1:
            return {
                "status": "choose_plan",
                "message": "Multiple Markdown plan files found. Ask the user which plan to implement.",
                "candidates": [str(item) for item in candidates],
            }
        plan_path = candidates[0]

    # Step 2: Validate .agents/handoff-to-codex.json before launching workflow.
    config_file = resolved_workspace / ".agents/handoff-to-codex.json"
    if not config_file.is_file():
        return {
            "status": "config_missing",
            "message": "Create .agents/handoff-to-codex.json in the workspace root before running.",
            "example_snippet": EXAMPLE_CONFIG_SNIPPET,
            "example_path": example_path,
        }

    try:
        config, digest = core.load_and_merge_config(resolved_skill, resolved_workspace, codex_model)
    except Exception as exc:
        return {
            "status": "config_error",
            "error": str(exc),
            "example_path": example_path,
        }

    # Step 3: Validate resume inputs when present.
    normalized_session: str | None = None
    normalized_prompt: str | None = None
    normalized_base_tree: str | None = None
    if resume_session_id is not None:
        try:
            normalized_session = core.validate_session_id(resume_session_id)
        except Exception as exc:
            return {"status": "config_error", "error": str(exc)}
        if not isinstance(resume_prompt, str) or not resume_prompt.strip():
            return {"status": "config_error", "error": "Supply the user's decision in --resume-prompt."}
        if not isinstance(base_tree, str) or not re.fullmatch(r"[0-9a-f]{40}", base_tree.strip()):
            return {
                "status": "config_error",
                "error": "Resume requires the original 40-character --base-tree SHA.",
            }
        normalized_prompt = resume_prompt
        normalized_base_tree = base_tree.strip()
    elif resume_prompt is not None or base_tree is not None:
        return {"status": "config_error", "error": "Resume requires --resume-session-id."}

    # Step 4: Inspect Git working tree cleanliness.
    dirty, dirty_files, git_error = check_git_status(resolved_workspace)
    if git_error is not None:
        return {"status": "config_error", "error": f"Git preflight failed: {git_error}"}

    workflow_call: dict[str, Any] = {
        "ScriptPath": str(resolved_skill / "scripts/handoff_workflow.ipy"),
        "Args": {
            "skill_dir": str(resolved_skill),
            "plan_path": str(plan_path),
            "artifact_dir": str(resolved_artifact),
            "codex_model": codex_model,
            "resume_session_id": normalized_session,
            "resume_prompt": normalized_prompt,
            "base_tree": normalized_base_tree,
        },
        "Description": WORKFLOW_DESCRIPTION,
    }
    return {
        "status": "ready",
        "plan_path": str(plan_path),
        "codex_model": config["codex"]["model"],
        "config_sha256": digest,
        "dirty": dirty,
        "dirty_files": dirty_files,
        "host_exec_notice": HOST_EXEC_NOTICE,
        "workflow_call": workflow_call,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Preflight checks for handoff-to-codex.")
    parser.add_argument("--workspace", default=".", help="Workspace root directory (default: .).")
    parser.add_argument("--artifact-dir", required=True, help="Conversation artifact directory.")
    parser.add_argument("--plan", default=None, help="Optional explicit path to an approved Markdown plan.")
    parser.add_argument("--model", default=None, help="Optional Codex model slug override.")
    parser.add_argument("--resume-session-id", default=None, help="Optional Codex session UUID to resume.")
    parser.add_argument("--resume-prompt", default=None, help="User decision prompt when resuming.")
    parser.add_argument("--base-tree", default=None, help="Original 40-character Git base_tree SHA when resuming.")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        parsed = build_parser().parse_args(argv)
        result = run_preflight(
            skill_dir=Path(__file__).resolve().parents[1],
            workspace=Path(parsed.workspace),
            artifact_dir=Path(parsed.artifact_dir),
            plan=parsed.plan,
            codex_model=parsed.model,
            resume_session_id=parsed.resume_session_id,
            resume_prompt=parsed.resume_prompt,
            base_tree=parsed.base_tree,
        )
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code == 0:
            return 0
        result = {"status": "config_error", "error": f"Invalid CLI arguments (exit {code})."}
    except Exception as exc:
        result = {"status": "config_error", "error": str(exc)}
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
