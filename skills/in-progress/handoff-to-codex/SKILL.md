---
name: handoff-to-codex
description: Hand an approved plan to Codex for implementation, host verification, and rationale review in Google Antigravity.
argument-hint: "[plan-path] [--model <slug>]"
disable-model-invocation: true
---

# Handoff to Codex

Honor explicit invocation at any task size. Keep all user decisions in the main thread.

## 1. Preflight

Resolve `skill_dir` from this `SKILL.md` and run the sandboxed preflight script (pass any plan path named in `/grill-me` chat via `--plan`):

`python3 <skill_dir>/scripts/preflight_check.py --workspace <workspace> --artifact-dir <artifact_dir> [--plan <path>] [--model <slug>]`

- `missing_plan`, `config_missing`, or `config_error`: show the returned remediation and example, then stop.
- `choose_plan`: call `ask_question` with the returned `candidates`, then re-run preflight with `--plan`.
- `ready` with `dirty: true`: show `host_exec_notice` and call `ask_question` (recommend stopping to commit or stash, or proceed with a snapshot excluding existing edits). Never stash or discard work yourself.

## 2. Run workflow

Start every workflow agent with a fresh context window; only Codex retries resume the original Codex session. Invoke `run_workflow` with the exact PascalCase tool parameters (`ScriptPath`, `Args`, `Description`) from `workflow_call` (all keys inside `Args` are `snake_case`, with `null` for unused optionals).

## 3. Report and decide

Print `report_markdown` from the workflow JSON (it leads with any context or compaction warnings; remind the user to review for dropped requirements and never paste raw JSONL or command logs).

- `aligned`: stop without calling `ask_question`.
- `blocked`, `escalate_human`, or `exhausted`: call `ask_question` with exact blocking questions, sandbox denials, conflicting diff hunks, tampered paths, or options (accept as-is, resume with targeted instructions, or abort for user-directed revert).
- Resume: resolve tampered control paths first, re-run preflight with `--resume-session-id`, `--resume-prompt`, and the original 40-character `--base-tree` (preserving plan and model, never inventing a session ID), then invoke `run_workflow`.
- `preflight_failed` or `config_error`: show the exact remediation and stop.
