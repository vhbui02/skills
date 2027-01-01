"""Antigravity PreToolUse. Inspect literal calls without running any submitted code."""

import json
import re
import runpy
import shlex
import sys
from pathlib import Path


def segments(command):
    # Keep quoted data intact, but inspect command substitutions in double quotes.
    quote = None
    escaped = False
    start = 0
    index = 0
    while index < len(command):
        char = command[index]
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif char in "\"'" and quote in (None, char):
            quote = None if quote else char
        elif quote != "'" and (char == chr(96) or command.startswith("$(", index)):
            offset = 1 if char == chr(96) else 2
            end = command.find(char if offset == 1 else ")", index + offset)
            if end < 0:
                raise ValueError("Unclosed command substitution")
            yield from segments(command[index + offset : end])
            index = end
        elif not quote and char in ";&|\n()":
            yield shlex.split(command[start:index])
            start = index + 1
        index += 1
    yield shlex.split(command[start:])


def codex_arguments(argv):
    wrapper = None
    skip = False
    for i, arg in enumerate(argv):
        if skip:
            skip = False
            continue
        if re.match(r"^[a-zA-Z_][a-zA-Z_0-9]*=", arg):
            continue
        if wrapper and arg.startswith("-"):
            skip = (wrapper == "env" and arg in ("-u", "--unset", "-C", "--chdir")) or (
                wrapper == "exec" and arg == "-a"
            )
            continue
        base = Path(arg).name
        if base in ("env", "command", "nohup", "exec"):
            wrapper = base
            continue
        if base == "codex":
            return argv[i + 1 :]
        break
    return []


def workflow_args_forbidden(value, policy):
    forbidden = policy["dangerous_codex_flags"]
    if isinstance(value, dict):
        return any(workflow_args_forbidden(v, policy) for v in value.values())
    if isinstance(value, list):
        if all(isinstance(v, str) for v in value) and forbidden(codex_arguments(value)):
            return True
        return any(workflow_args_forbidden(v, policy) for v in value)
    if not isinstance(value, str):
        return False
    normalized = re.sub(r"""[\\'"]""", "", value).lower()
    if any(literal in normalized for literal in policy["WORKFLOW_ARG_LITERALS"]):
        return True
    # Ambiguous options in prose only matter inside a Codex command.
    if "codex" in normalized and "-" in normalized:
        return any(forbidden(codex_arguments(argv)) for argv in segments(value))
    return False


def inspect_call(payload):
    call = payload["toolCall"]
    args = call["args"]
    scripts = Path(__file__).resolve().parents[1]
    # A plugin puts the hook at its root and the skill under skills/.
    core = scripts / "handoff_core.py"
    if not core.is_file():
        core = scripts.parent / "skills/handoff-to-codex/scripts/handoff_core.py"
    policy = runpy.run_path(str(core))
    forbidden = policy["dangerous_codex_flags"]
    if call["name"] == "run_command":
        return any(forbidden(codex_arguments(argv)) for argv in segments(args["CommandLine"]))
    if call["name"] != "run_workflow":
        raise ValueError("Unexpected hook matcher")
    values = args.get("Args", {})
    parts = [args.get("Script", "")]
    if args.get("ScriptPath"):
        path = Path(args["ScriptPath"]).expanduser()
        if not path.is_absolute():
            path = Path(payload["cwd"]) / path
        if not path.is_file():
            raise ValueError("Unreadable workflow")
        parts.append(path.read_text(encoding="utf-8"))
        if path.name == "handoff_workflow.ipy" and values.get("skill_dir"):
            workflow = Path(values["skill_dir"]) / "scripts/handoff_workflow.py"
            if workflow.resolve() != path.with_suffix(".py").resolve():
                raise ValueError("Workflow and launcher must share a skill directory")
            parts.append(workflow.read_text(encoding="utf-8"))
    if not args.get("Script") and not args.get("ScriptPath"):
        raise ValueError("Missing workflow")
    source = "\n".join(parts)
    if "codex" in source.lower():
        normalized = re.sub(r"""[\\'"]""", "", source)
        tokens = re.split(r"[\s,;:()\[\]{}|&]+|=(?=-)", normalized)
        if forbidden(tokens):
            return True
    elif "codex" not in json.dumps(values).lower():
        return False
    return workflow_args_forbidden(values, policy)


if __name__ == "__main__":
    try:
        if inspect_call(json.load(sys.stdin)):
            result = dict(decision="deny", reason="Blocked unsafe Codex flags.")
        else:
            result = dict(decision="allow", reason="No forbidden Codex flags detected.")
    except Exception:
        result = dict(decision="ask", reason="Hook parse error; review tool call manually.")
    print(json.dumps(result))
