# Blocking Dangerous Codex CLI Flags in Google Antigravity (CLI and VS Code Extension)

**Date:** 2026-12-27
**Scope:** Devise the most reliable first-party pattern(s) to block `codex` invocations that pass `--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `--sandbox danger-full-access`, `-s danger-full-access`, or `-c`/`--config` `sandbox_mode=danger-full-access` across the Antigravity CLI (`agy`) and the Antigravity VS Code IDE extension, with no global side effects (repo-scoped or portable across teammates who install a skill without cloning a central repo).

## Executive Summary

There is **no fail-closed, unbypassable, repo-scoped or skill-only control** in either Google Antigravity or OpenAI Codex CLI that can unconditionally block dangerous `codex` flags without global/admin controls (Antigravity organization-required hooks or OpenAI's `/etc/codex/requirements.toml`).

Within the constraint of **no global side effects**, the most reliable first-party Antigravity pattern is a **defense-in-depth bundle**:

1. **Primary enforcement (workspace or portable plugin): `PreToolUse` hook in `hooks.json`** matching `run_command|run_workflow` (and optionally `write_file|edit_file` to protect the hook itself and workflow scripts). Because user/workspace `PreToolUse` hooks **fail open** on any script error, timeout, or invalid JSON, the hook must be a fast, self-contained, crash-resistant script that always exits `0` and emits strict protojson `{"decision": "deny", "reason": "..."}` on any detected dangerous flag or flag-bypass pattern.
2. **Distribution mechanism:**
   - **For a single repository (strictly zero global side effects):** commit `.agents/hooks.json` plus its helper script directly in the repo, or place a repo-local plugin in `.agents/plugins/<plugin-name>/` (with `hooks.json` at the plugin root).
   - **For teammates installing a skill without cloning a central repo:** package the skill as an **Antigravity Plugin** (`plugin.json` + `skills/<skill>/SKILL.md` + root `hooks.json` + `rules/AGENTS.md`). A standalone `SKILL.md` cannot register hooks; only a plugin bundles skills and `hooks.json` together. (Note: `agy plugin install` installs globally into `~/.gemini/config/plugins/`, so to avoid global side effects on other repos, either scope the hook script via stdin `workspacePaths`/`cwd` or install the plugin under `<repo>/.agents/plugins/`.)
3. **Workflow hardening (critical gap):** `run_command` hooks and permission deny rules **do not intercept Python `subprocess` calls** made inside a `run_workflow` script (such as `handoff_workflow.py`). You must both (a) match `run_workflow` in `PreToolUse` to inspect `Script`, `ScriptPath`, and `Args` before launch, and (b) enforce an explicit flag allowlist / strip forbidden flags inside any first-party workflow script that spawns `codex`.
4. **Soft guardrails (advisory only):** Repo `.codex/config.toml` defaults (`sandbox_mode = "workspace-write"`) and plugin/repo `AGENTS.md` rules reduce accidental misuse, but neither can block explicit CLI flags.

---

## Target Flag Surface to Block

Any detection rule must cover all first-party OpenAI Codex CLI flags and config overrides that disable approvals or the OS sandbox:

| Form | Effect | Primary Source |
| :--- | :--- | :--- |
| `--dangerously-bypass-approvals-and-sandbox` | Disables both approval prompts and OS sandbox restrictions. | OpenAI Codex CLI docs (`developers.openai.com/codex`) |
| `--yolo` | Built-in shorthand alias for `--dangerously-bypass-approvals-and-sandbox`. | OpenAI Codex CLI docs (`developers.openai.com/codex`) |
| `--sandbox danger-full-access` / `--sandbox=danger-full-access` | Sets sandbox mode to unrestricted full host access. | OpenAI Codex CLI docs (`developers.openai.com/codex`) |
| `-s danger-full-access` / `-s=danger-full-access` | Short flag equivalent of `--sandbox danger-full-access`. | OpenAI Codex CLI docs (`developers.openai.com/codex`) |
| `-c sandbox_mode=danger-full-access` / `--config sandbox_mode=danger-full-access` (including quoted forms like `sandbox_mode="danger-full-access"`) | Inline config override that sets `sandbox_mode` above `config.toml`. | OpenAI Codex CLI docs (`developers.openai.com/codex`) |

---

## Mechanism-by-Mechanism Evaluation

### 1. Antigravity Permissions and Deny Rules (`permissions.deny`)

**Primary sources:**
- `https://antigravity.google/docs/permissions.md` (via live `antigravity.google` search)
- `https://antigravity.google/docs/sandbox.md` (via live `antigravity.google` search)
- `https://antigravity.google/docs/ide/extensions.md` (via live `antigravity.google` search)
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/antigravity_guide/references/cli.md` (Section 3, Configuration)
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/plugin/SKILL.md` (Step 0 and Constraints)

**How it works:**
- Antigravity evaluates tool permissions using strict precedence: **`Deny > Ask > Allow`**. Explicit `deny` rules override presets (`Request Review`, `Auto`, `Accept Edits`, `Turbo`) and `allow` rules, and a `PreToolUse` hook returning `"allow"` cannot override a native `deny` rule.
- Terminal command rules use `command(...)` syntax, supporting verbatim prefix matching, glob wildcards (`*`), and regex matching via `command(regex:pattern)` (evaluated anchored as `^(?:pattern)$`).
- The official VS Code extension uses the same Shared Agent Harness, permissions engine, and `.agents/` workspace discovery as Antigravity CLI.

**Why it fails Constraint 1 (no global side effects / portability):**
- Official Antigravity documentation stores permission rules in machine-local user directories under `~/.gemini/`:
  - **CLI Global scope:** `~/.gemini/antigravity-cli/settings.json` (`permissions.deny`)
  - **Shared / App scope:** `~/.gemini/config/config.json` (`globalPermissionGrants`)
  - **Project scope:** `~/.gemini/config/projects/<project-id>.json`
- Official `antigravity.google` documentation and the local `agy-customizations` docs (`SKILL.md`, `json_configs.md`, `hooks.md`, `plugins.md`) **do not** document a repo-committed `.agents/permissions.json` file. (While third-party blog posts occasionally mention `.agents/permissions.json`, that path is not backed by official Antigravity primary docs.)
- Consequently, native `permissions.deny` rules cannot be committed into a repo or bundled inside a portable skill/plugin. Each teammate would have to configure them locally via `/permissions` or local `~/.gemini/` files, and Antigravity explicitly restricts agents from editing `~/.gemini/config/config.json` (`plugin/SKILL.md`, Constraints & Tips).

**Bypass vectors and failure modes (even if configured locally):**
- **Shell wrappers and indirection:** Prefix rules such as `command(codex --yolo*)` do not match wrapped invocations like `sh -c "codex --yolo ..."`, `env codex --yolo`, `eval`, variable expansion (`F="--yolo"; codex $F`), or executing a helper script (`./run.sh`).
- **Overbroad regex hazards:** Writing `command(regex:.*danger-full-access.*)` is brittle against quoting/splitting (`--dangerously-bypass-""approvals-and-sandbox`), and overly broad `.*` patterns in allow rules can match chained commands (`;`, `&&`, `|`).
- **Terminal sandbox interaction (`docs/sandbox.md`):** Antigravity's OS-native terminal sandbox (Linux kernel namespaces, macOS `sandbox-exec`, Windows AppContainer) blocks outbound network access by default. Because `codex` requires outbound network access to OpenAI APIs, invoking `codex` normally requires `BypassSandbox: true` (or `Auto`/`Turbo` mode), which runs `codex` directly on the host. Once `codex` runs outside Antigravity's sandbox, Codex's own `--dangerously-bypass-approvals-and-sandbox` removes the last OS isolation layer.
- **No `run_workflow` `subprocess` interception:** `command(...)` rules govern `run_command` tool calls (and `call_tool("run_command", ...)`), not raw Python `subprocess` calls inside a `run_workflow` script.

---

### 2. Repo-Scoped `.agents/hooks.json` `PreToolUse` Hooks

**Primary sources:**
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/hooks.md` (File Format, The Matcher, Input/Output Contract, `PreToolUse` Contract, Error Handling, Current Limitations)
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/SKILL.md` (Customization Discovery and Locations)
- `https://antigravity.google/docs/hooks.md` (via live `antigravity.google` search)
- `https://antigravity.google/docs/ide/extensions.md` (via live `antigravity.google` search)

**How it works:**
- Placed at `<repo>/.agents/hooks.json`, discovered automatically by walking up from CWD to the repo root across Antigravity CLI, Desktop App, standalone IDE, and the VS Code extension (subject to VS Code Workspace Trust).
- `PreToolUse` groups handlers by a `matcher` regex over lowercased tool names (e.g., `"matcher": "run_command|run_workflow"`).
- Each handler runs synchronously via `sh -c` (Unix) or `cmd /c` (Windows) with CWD set to the directory containing `hooks.json` and a default timeout of `30` seconds.
- Stdin receives camelCase protojson (`toolCall.name`, `toolCall.args`, `cwd`, `workspacePaths`, etc.). To hard-block a tool call, the hook **must exit `0`** and write strict protojson to stdout:
  ```json
  {"decision": "deny", "reason": "Blocked: codex must not be invoked with --dangerously-bypass-approvals-and-sandbox, --yolo, or danger-full-access."}
  ```
- A `PreToolUse` `"deny"` decision hard-blocks execution immediately and takes precedence even in `Turbo` mode.

**Failure modes and bypass vectors:**
1. **Fail-open on execution errors (CRITICAL):** Per `agy-customizations/docs/hooks.md` (Input/Output Contract and Error Handling) and `antigravity.google/docs/hooks.md`, **user and workspace `PreToolUse` hooks fail open**. A non-zero exit code (such as `sys.exit(1)`), missing binary, timeout, malformed JSON, or unrecognized top-level JSON key is logged and **allows the tool call to proceed**. Only **organization-required** `PreToolUse` hooks, sandbox host-execution refusals, and MCP/SDK policy hooks are **fail-closed**.
   - *Mitigation:* Never rely on non-zero exit codes to deny. Wrap the entire hook script in a top-level exception handler that exits `0` and emits valid `{"decision": "deny", ...}` (or `{"decision": "ask", ...}`) on parse errors, and avoid external dependencies outside POSIX `sh` or stdlib `python3`.
2. **Shell quoting, variable expansion, and indirection:** Inspecting `toolCall.args.CommandLine` with regex or `shlex` catches direct flags, quoted flags, and simple wrappers (`bash -c`, `env`), but cannot statically decide arbitrary shell execution:
   - String concatenation/splitting: `codex --dangerously-bypass-""approvals-and-sandbox`
   - Env/variable expansion: `F="--yolo"; codex $F`
   - Encoded execution: `echo ... | base64 -d | sh`
   - Indirect script execution: writing a `.sh`/`.py` file via `write_file` and running it via `run_command`
   - Inline interpreters: `python3 -c "import subprocess; subprocess.run(['codex', '--yolo', ...])"`
3. **Agent or user tampering:**
   - A user can set `"enabled": false` in `.agents/hooks.json`, edit the hook script, or decline Workspace Trust (in Restricted Mode, workspace hooks are blocked along with other workspace execution).
   - An autonomous agent with `write_file`/`edit_file` access could modify `.agents/hooks.json` or its helper script unless `PreToolUse` also matches `write_file|edit_file` and denies edits to `.agents/hooks.json` and the hook script path.
4. **Synchronous latency:** Per `agy-customizations/docs/hooks.md` (Current Limitations), hooks run synchronously and block the agent loop on every matched tool call. Using a narrow matcher (`run_command|run_workflow` instead of `*`) and a lightweight script keeps overhead low (typically 5 to 30 ms per call).
5. **Portability limitation:** `.agents/hooks.json` only travels with a Git repo. It does not travel with a standalone skill installed without cloning the repo.

---

### 3. `run_workflow` Python `subprocess` Interception (Critical Gap)

**Primary sources:**
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/run-workflow/SKILL.md` (Steps, Script rules, Calling tools from the script)
- `https://antigravity.google/docs/permissions.md` and `https://antigravity.google/docs/sandbox.md` (via live `antigravity.google` search)

**Key finding: `run_command` hooks and permission deny rules DO NOT intercept Python `subprocess` calls inside `run_workflow`.**

- Per `run-workflow/SKILL.md` ("Script rules"), a workflow script executes in its own `python3` process on `PATH`.
- When a workflow script invokes Antigravity tools via `call_tool(name, **args)`, Antigravity runs pre-tool hooks and permission checks (raising `ToolError` with `.denied == True` if rejected).
- **However**, if a workflow script (such as `handoff_workflow.py`) spawns `codex` directly via Python's `subprocess.run`, `subprocess.Popen`, `os.system`, or `asyncio.create_subprocess_exec`, that call happens purely inside the Python interpreter process. Antigravity's `run_command` tool is never invoked, so neither `run_command` `PreToolUse` hooks nor `command(...)` permission deny rules fire.

**What CAN intercept `run_workflow`:**
1. **`PreToolUse` hook matching `run_workflow`:** Because `run_workflow` is itself a tool call, a `PreToolUse` hook with `"matcher": "run_command|run_workflow"` fires *before* the `python3` workflow process starts. Its `toolCall.args` contains:
   - `Script` (inline Python source, if provided)
   - `ScriptPath` (absolute path to the Python file on disk, which the hook can open and scan)
   - `Args` (JSON object passed into the script's `args` dict, which could carry dangerous flags dynamically)
   The hook can deny any `run_workflow` call whose `Script`, `ScriptPath` file contents, or `Args` contain forbidden Codex flags (or force user confirmation via `"decision": "force_ask"` whenever a workflow script invokes `codex` via `subprocess`).
2. **In-script enforcement for first-party workflows:** For your own workflow scripts (such as `handoff_workflow.py`), enforce a strict argument builder that hard-codes safe Codex flags (e.g., `--sandbox workspace-write`), rejects or strips any forbidden flag from dynamic inputs, and refuses to execute if `CODEX_HOME` or config overrides request `danger-full-access`. Pair this with a `PreToolUse` guard on `edit_file|write_file` if you want to prevent the agent from editing the workflow script to remove the guardrail.

**Residual bypass vector:** Static scanning of arbitrary Python in `Script`/`ScriptPath` cannot reliably catch obfuscated Python (e.g., `"".join(["--yo", "lo"])`) unless the hook also uses `"decision": "force_ask"` on any `run_workflow` script that references `codex` or `subprocess`.

---

### 4. OpenAI Codex CLI First-Party Repo-Scoped Controls

**Primary sources:**
- OpenAI Codex CLI Security, Configuration, and Rules docs (`https://developers.openai.com/codex/security`, `https://developers.openai.com/codex/rules`, and `github.com/openai/codex`, via live search)

**Evaluation of every Codex-side control:**

| Codex Mechanism | Scope | Can it block `--dangerously-bypass-approvals-and-sandbox` or `-s danger-full-access`? | Why / Trade-off |
| :--- | :--- | :--- | :--- |
| `requirements.toml` (`allowed_sandbox_modes = ["read-only", "workspace-write"]`) | **System / Admin only** (`/etc/codex/requirements.toml` on Linux/macOS, `%ProgramData%\OpenAI\Codex\requirements.toml` on Windows, or macOS MDM `com.openai.codex`) | **Yes (hard ceiling)** | Cannot be repo-scoped. Violates Constraint 1 (requires global/admin installation on each machine). |
| `.codex/config.toml` (`sandbox_mode = "workspace-write"`, `approval_policy = "on-request"`) | **Repo-scoped** (active only when repo is trusted) | **No** | CLI flags (`--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `-s danger-full-access`, `-c sandbox_mode=danger-full-access`) strictly take precedence over `config.toml`. |
| `.codex/rules/*.rules` (`execpolicy` / `prefix_rule(..., decision="forbidden")`) | **Repo-scoped** or user (`~/.codex/rules/`) | **No** | `prefix_rule` governs shell commands *executed by Codex* inside a session, not the startup flags passed when launching `codex`. Moreover, `--dangerously-bypass-approvals-and-sandbox` / `--yolo` disables approval gates and sandbox enforcement. |

**Verdict:** OpenAI Codex CLI offers **no repo-scoped mechanism** to prevent a caller from passing dangerous flags. Repo `.codex/config.toml` is useful only as a safe default when no dangerous flags are passed.

---

### 5. Antigravity Plugin-Packaged `hooks.json` vs. Workspace `.agents/hooks.json`

**Primary sources:**
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/plugins.md` (Directory Structure, How Plugins Work, Turning Plugins On and Off)
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/hooks.md` (Hook Handler Fields: `PLUGIN_ROOT`, `PLUGIN_DATA`)
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/json_configs.md` (Configuration Schema, Team Sharing via VCS)
- `/home/silverbullet069/.gemini/antigravity/builtin/skills/plugin/SKILL.md` (Authoring, Lifecycle, Global vs Workspace)
- `https://antigravity.google/docs/plugins.md` (via live `antigravity.google` search)

| Dimension | Workspace `.agents/hooks.json` | Plugin-Packaged `<plugin-root>/hooks.json` |
| :--- | :--- | :--- |
| **Portability without cloning a central repo** | No (tied to the repo where it is committed). | **Yes.** Teammates install one bundle (`plugin.json` + `skills/` + `rules/AGENTS.md` + `hooks.json`) via `agy plugin install <path-or-url>` or Marketplace, or drop it into `<repo>/.agents/plugins/<name>/`. |
| **Global side effects** | **None.** Strictly scoped to that repo. | **Depends on install location:** `.agents/plugins/<name>/` (or `.agents/plugins.json`) has **zero** global side effects. Global install (`agy plugin install` -> `~/.gemini/config/plugins/<name>/`) runs across all repos unless the hook script checks `cwd`/`workspacePaths` before acting. |
| **Required file layout** | `.agents/hooks.json` | **Must** place `hooks.json` directly at `<plugin-root>/hooks.json` for native plugins (containing `plugin.json`, `.antigravity-plugin/plugin.json`, or `.gemini-plugin/plugin.json`). `hooks/hooks.json` is only staged when importing a pure Claude Code or Gemini CLI extension (`docs/plugins.md`). |
| **Bundled helper script paths** | Relative to `.agents/` (hook CWD is the directory containing `hooks.json`). | Relative to `<plugin-root>/` (hook CWD is plugin root; `PLUGIN_ROOT` and `PLUGIN_DATA` env vars are also injected). |
| **Fail-open vs. fail-closed** | **Fail-open** (workspace hook). | **Fail-open** (user/workspace plugin hook). |
| **User override** | User can edit `.agents/hooks.json` or set `"enabled": false`. | User can toggle plugin off in UI / `agy plugin disable <dir>` (`config.json` wins over `plugin.json`). |

**Key architectural takeaway:** A standalone skill (`SKILL.md`) has **no hook registration mechanism**. If teammates must get both the skill and the enforcement hook without cloning a central repo, **packaging the skill as an Antigravity Plugin** is the only first-party mechanism that delivers both together.

---

## Recommended Defense-in-Depth Pattern (Ranked by Reliability)

### Tier 1 (Highest Reliability Without Global/Admin Controls): `PreToolUse` Hook on `run_command|run_workflow` (plus Tamper Guard)

Deploy via:
- **Repo-scoped (zero global side effects):** `<repo>/.agents/hooks.json` (or `<repo>/.agents/plugins/<name>/hooks.json`).
- **Portable across teammates without cloning a central repo:** Antigravity Plugin (`<plugin-root>/plugin.json`, `<plugin-root>/hooks.json`, `<plugin-root>/skills/<skill>/SKILL.md`, `<plugin-root>/rules/AGENTS.md`). If installed globally via `agy plugin install`, either keep the narrow block on dangerous `codex` flags (low blast radius) or check `workspacePaths` in the hook if strict per-repo scoping is required.

**Example `hooks.json` (at `.agents/hooks.json` or `<plugin-root>/hooks.json`):**

```json
{
  "block-codex-dangerous-flags": {
    "PreToolUse": [
      {
        "matcher": "run_command|run_workflow",
        "hooks": [
          {
            "type": "command",
            "command": "python3 ./scripts/block_codex_dangerous_flags.py",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

**Design requirements for `block_codex_dangerous_flags.py` (to counter fail-open and common bypasses):**
1. **Never crash or exit non-zero:** Wrap `main()` in `try ... except Exception`, always exit `0`, and on unexpected parse errors emit `{"decision": "ask", "reason": "Hook parse error; review command manually."}` instead of crashing (which would fail open).
2. **Emit strict protojson only:** Only top-level keys `decision` and `reason` (unknown keys invalidate the payload and fail open).
3. **Normalize before matching:**
   - For `run_command`: inspect `toolCall.args.CommandLine`. Strip simple shell quote pairs (`"`, `'`) and check both raw and normalized strings for:
     - `codex` combined with `--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `(-s|--sandbox)[=\s]+danger-full-access`, or `(-c|--config)[=\s]+[^\s]*sandbox_mode\s*=\s*["']?danger-full-access`
   - For `run_workflow`: inspect `toolCall.args.Script`, the file at `toolCall.args.ScriptPath` (if present and readable), and serialized `toolCall.args.Args` for the same forbidden tokens. Optionally return `{"decision": "force_ask", ...}` if a workflow script invokes `codex` via `subprocess`/`os.system` without passing through a vetted wrapper.
4. **Optional tamper guard:** Add a matcher for `write_file|edit_file` that denies edits to `.agents/hooks.json`, the hook script, and vetted workflow scripts (such as `handoff_workflow.py`) so an agent cannot disable its own guardrail mid-session.

### Tier 2: Hard-Coded Flag Allowlist Inside First-Party Workflow Scripts

For any repo-owned or plugin-bundled workflow script (e.g., `handoff_workflow.py`) that spawns `codex` via Python `subprocess`:
- Construct the `codex` argv list explicitly with safe defaults (`--sandbox`, `workspace-write`) and **reject or strip** `--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `danger-full-access`, and `-c`/`--config` overrides touching `sandbox_mode` or `approval_policy` before calling `subprocess.run(..., shell=False)`.
- This directly closes the `run_workflow` `subprocess` blind spot for your own workflows even if a `PreToolUse` hook fails open or is bypassed.

### Tier 3 (Advisory / Hygiene): Safe Repo Defaults and Rules

- Commit `.codex/config.toml` with `sandbox_mode = "workspace-write"` and `approval_policy = "on-request"` so bare `codex` invocations without flags default safely.
- Include an explicit rule in `AGENTS.md` (or `<plugin-root>/rules/AGENTS.md`) forbidding `--dangerously-bypass-approvals-and-sandbox`, `--yolo`, and `danger-full-access`. This prevents accidental model generation of those flags, reducing hook triggers, though it is not a security boundary.

---

## What IS and IS NOT Enforceable Without Global or Org-Level Controls

### Enforceable (Repo-Scoped or Portable Plugin)
- **Blocking direct and lightly wrapped `run_command` invocations** of `codex` with `--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `-s`/`--sandbox danger-full-access`, or `-c`/`--config sandbox_mode=danger-full-access`, across both Antigravity CLI and the VS Code extension (even in `Turbo` mode, since `PreToolUse` `"deny"` wins).
- **Blocking `run_workflow` calls** whose inline `Script`, `ScriptPath` file contents, or `Args` contain those forbidden flags, or forcing human approval (`force_ask`) when a workflow script spawns `codex`.
- **Preventing agent self-tampering** with `.agents/hooks.json` and vetted workflow scripts during a session (via a `PreToolUse` `write_file|edit_file` guard).
- **Enforcing safe flags inside first-party workflow scripts** (like `handoff_workflow.py`) via explicit argv allowlisting before `subprocess.run`.

### NOT Enforceable Without Global or Org-Level Controls
- **Fail-closed hook guarantees:** User and workspace `PreToolUse` hooks always **fail open** on timeout, missing interpreter (`python3`), or crash. True fail-closed enforcement requires **Antigravity organization-required `PreToolUse` hooks**.
- **Preventing a human user from disabling the guard:** A user can disable a plugin, edit `.agents/hooks.json`, or run `codex --yolo` manually in their own terminal.
- **Blocking adversarial/obfuscated shell or Python payloads:** Static inspection of `CommandLine` or Python `Script` cannot reliably defeat deliberate obfuscation (variable expansion, `base64 | sh`, dynamic string construction in Python, or compiling/running a helper binary).
- **Hard OS-level / Codex-binary enforcement of sandbox ceilings:** Only OpenAI's system-wide `/etc/codex/requirements.toml` (`allowed_sandbox_modes = ["read-only", "workspace-write"]`, or MDM on macOS) makes the `codex` binary itself refuse `--dangerously-bypass-approvals-and-sandbox` and `danger-full-access` regardless of how it was spawned (including from `run_workflow` `subprocess`, arbitrary scripts, or obfuscated shell commands).
- **Zero-config repo-committed `permissions.deny`:** Antigravity's native `permissions.deny` rules live under `~/.gemini/` (machine-local), not inside the repo.
