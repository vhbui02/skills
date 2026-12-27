# OpenAI Codex CLI (v0.179.0+ / Dec 2026): Environment Isolation, Cross-OS Sandbox Parity, and Context/Token Governance

**Date:** 2026-12-27
**Target CLI Version:** OpenAI Codex CLI v0.179.0+ (December 2026)
**Local Verification Note:** `codex` is not installed in this environment's `PATH` (`which codex` exited with code 1), so local `codex --help` / `codex sandbox --help` / `codex features --help` commands could not be executed. All findings below are grounded in official OpenAI Codex documentation (`https://developers.openai.com/codex`), OpenAI API model documentation (`https://developers.openai.com`), and the official `https://github.com/openai/codex` repository and issue tracker. Where specific sub-version details were not individually itemized in retrieved primary sources, that gap is stated explicitly.

---

## Executive Summary

1. **Config and State Isolation (`codex exec`):** Passing `--ignore-user-config --ignore-rules` to `codex exec` skips `$CODEX_HOME/config.toml` (including personal MCP servers defined there) and user/project `.rules` execution policy files while **still reusing authentication from `$CODEX_HOME`** (`auth.json` or OS keyring via `cli_auth_credentials_store`). However, it is **not hermetic**: `$CODEX_HOME/AGENTS.md` (and `AGENTS.override.md`), personal skill roots (`~/.agents/skills`, `$CODEX_HOME/skills`), `$CODEX_HOME/hooks.json`, and system/managed files (`/etc/codex/config.toml`, `/etc/codex/requirements.toml`) can still apply. In addition, upstream issue `openai/codex#49333` documents a regression where `--ignore-user-config` also skips project-local `.codex/` layers (hooks/MCPs), and `--ignore-user-config` cannot be combined with `--trust` or `--worktree`.
2. **Cross-OS Sandbox Parity (`--sandbox workspace-write` and `--approve-for-me`):** Codex enforces `workspace-write` via **Seatbelt (`sandbox-exec`)** on macOS, **Bubblewrap (`bwrap`) + `seccomp-bpf`** (with Landlock fallback) on Linux and WSL2, and **MXC (`mxc`)** (default on Windows 11 24H2/25H2+) with legacy **`elevated`** (NTFS ACLs + dedicated low-privilege local user + WFP) and **`unelevated`** (restricted token + synthetic SIDs) fallbacks on native Windows. `--full-auto` was deprecated and removed in v0.147.0+; `--approve-for-me` (`approvals_reviewer = "auto_review"`) is the active automated-review preset while keeping `workspace-write` active. Network access is disabled by default (`network_access = false`).
3. **Context Windows and Token Governance:** All current GPT-6 lineup models (`gpt-6.3-astra`, `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`) and `gpt-5.6-luna` share a **1,050,000-token context window** and **128,000 max output tokens**, with a critical **272,000-token input pricing cliff** ("Short" <= 272K vs. "Long" > 272K, where exceeding 272K applies a whole-call multiplier). Codex CLI exposes `model_context_window`, `model_auto_compact_token_limit`, `model_auto_compact_token_limit_scope`, and `codex exec --json` `turn.completed.usage` telemetry, plus 12 lifecycle hooks. However, `PreModelRequest` / `PostModelRequest` hooks are **observation-only** (cannot block requests), and Codex CLI has **no native hard cumulative token cap or dollar budget flag**. Hard budget enforcement must be implemented externally by wrapping `codex exec --json` and terminating when cumulative `turn.completed.usage` crosses the threshold.

---

## 1. Machine-Global State Isolation in Codex CLI

### 1.1 Configuration Precedence and Policy Layers

Codex resolves configuration across seven layered sources, merging key-by-key with later layers overriding earlier ones, subject to non-overridable admin ceilings in `requirements.toml`:

| Precedence | Layer | Path / Mechanism | Overridable by CLI flags? | Primary Source |
| :--- | :--- | :--- | :--- | :--- |
| 0 (Ceiling) | Admin requirements | `/etc/codex/requirements.toml` (Unix), `%ProgramData%\OpenAI\Codex\requirements.toml` (Windows), macOS MDM (`requirements_toml_base64`) | **No** (hard ceiling on allowed sandboxes, MCP allowlists, `[rules]`, `allow_managed_hooks_only`) | `https://developers.openai.com/codex` (Config Reference / Enterprise Security) |
| 1 | Built-in defaults | Embedded CLI defaults | Yes | `https://developers.openai.com/codex` (Config Basics) |
| 2 | System config | `/etc/codex/config.toml` (Unix), `%ProgramData%\OpenAI\Codex\config.toml` (Windows) | Yes | `https://developers.openai.com/codex` (Config Basics) |
| 3 | Managed config | Enterprise MDM / cloud workspace config | Subject to `requirements.toml` | `https://developers.openai.com/codex` (Config Basics) |
| 4 | User config | `$CODEX_HOME/config.toml` (defaults to `~/.codex/config.toml` or `%USERPROFILE%\.codex\config.toml`) | Skipped by `--ignore-user-config` | `https://developers.openai.com/codex` (Config Basics / CLI Reference) |
| 5 | Profile config | `$CODEX_HOME/<name>.config.toml` (activated via `-p` / `--profile <name>`) | Yes | `https://developers.openai.com/codex` (Config Basics) |
| 6 | Project config | `<repo>/.codex/config.toml` (loaded only when the project is trusted) | Yes (see `#49333` caveat below) | `https://developers.openai.com/codex` (Config Basics), `https://github.com/openai/codex` |
| 7 | Session overrides | CLI flags (`-c`/`--config`, `-m`, `-a`, `-s`, `--sandbox`, etc.) | Highest non-admin precedence | `https://developers.openai.com/codex` (CLI Reference) |

### 1.2 Can Headless `codex exec` Ignore Personal Config/Skills/MCPs/Rules While Reusing Auth?

**Short answer: Partially.**

* **What `--ignore-user-config` + `--ignore-rules` successfully isolates while keeping auth:**
  * **Authentication reuse:** Authentication state is resolved from `$CODEX_HOME` (`$CODEX_HOME/auth.json` when `cli_auth_credentials_store = "file"`, or the OS native keyring when `"keyring"` / `"auto"`, plus `OPENAI_API_KEY` env var if set). Skipping `$CODEX_HOME/config.toml` via `--ignore-user-config` **retains** `$CODEX_HOME` authentication lookup (`https://developers.openai.com/codex`, `https://github.com/openai/codex`).
  * **Personal `config.toml` and personal MCP servers:** Because user-level MCP servers (`[mcp_servers.*]`), model defaults, and approval/sandbox preferences live in `$CODEX_HOME/config.toml`, `--ignore-user-config` prevents them from loading.
  * **Personal and project execution policy rules:** `--ignore-rules` skips user and project `.rules` files so personal command-blocking or routing rules do not interfere with headless automation (`https://developers.openai.com/codex`).

* **What leaks through (or breaks) even with `--ignore-user-config --ignore-rules`:**

| Surface | Behavior with `--ignore-user-config --ignore-rules` | Impact / Leak Vector | Primary Source |
| :--- | :--- | :--- | :--- |
| `$CODEX_HOME/AGENTS.md` and `$CODEX_HOME/AGENTS.override.md` | **Leaks through.** Hierarchical `AGENTS.md` discovery reads `$CODEX_HOME` first (`AGENTS.override.md` overrides `AGENTS.md` at the same level), then walks from repo root to CWD. | Teammate's personal global instructions are injected into the headless prompt unless `CODEX_HOME` is redirected. | `https://developers.openai.com/codex` (AGENTS.md Guide), `https://github.com/openai/codex` |
| Personal skills (`~/.agents/skills`, `$CODEX_HOME/skills`) | **Leaks through.** Codex scans configured skill catalogs (including user roots such as `~/.agents/skills`) for progressive-disclosure metadata injection. | Personal skills can be advertised to the model and triggered during automated runs. | `https://developers.openai.com/codex` (Skills), `https://github.com/openai/codex` |
| `$CODEX_HOME/hooks.json` and `/etc/codex/hooks.json` | **May leak through** (hooks are discovered independently from `hooks.json` paths, though non-managed local hooks require trust via `/hooks`). | User-level lifecycle hooks could execute if previously trusted. | `https://developers.openai.com/codex` (Hooks) |
| Project `.codex/` layer (hooks, `.codex/config.toml`, project MCPs) | **Known breakage / over-suppression (`openai/codex#49333`).** Depending on CLI version and trust state, `--ignore-user-config` has been reported to also skip the project-local `.codex/` layer. | Do not assume `.codex/config.toml` project defaults remain active under `--ignore-user-config`; pass required settings explicitly via `-c`. | `https://github.com/openai/codex` (Issue `#49333`) |
| `--trust` and `--worktree` flags | **Incompatible.** Official docs note `--ignore-user-config` cannot be combined with `--trust` or `--worktree`. | Attempting to combine them fails CLI validation. | `https://developers.openai.com/codex` (CLI Reference) |
| `-p` / `--profile` | Profiles resolve from `$CODEX_HOME/<name>.config.toml` (user scope). | Not portable across teammates; headless wrappers should pass explicit `-c` overrides instead of relying on personal profiles. | `https://developers.openai.com/codex` (Config Basics) |
| Windows sandbox config in user `config.toml` | Dropping user config can drop an explicit Windows sandbox selector (such as `elevated`). | Re-declare sandbox parameters explicitly via `-c` / `--sandbox` on Windows. | `https://github.com/openai/codex` |
| System `/etc/codex/config.toml` and `/etc/codex/requirements.toml` | **Always evaluated.** `requirements.toml` is an admin-enforced hard ceiling. | Expected enterprise behavior; cannot be bypassed by CLI flags. | `https://developers.openai.com/codex` (Enterprise Security) |

### 1.3 Practical Isolation Pattern for Headless `codex exec`

* **Option A (Reuse existing OAuth/keyring login with minimal friction):**
  Invoke `codex exec --ignore-user-config --ignore-rules --sandbox workspace-write --ask-for-approval never -m <model> -c ...`. This drops `~/.codex/config.toml` (personal MCPs/settings) and `.rules` while preserving both file-based and keyring-based auth, **but** accepts the leak of `~/.codex/AGENTS.md` and `~/.agents/skills`.
* **Option B (Stricter `$CODEX_HOME` isolation with auth handoff):**
  Create an ephemeral `CODEX_HOME` directory (for example via `mktemp -d`), write only the desired minimal `config.toml` inside it, and either:
  1. Authenticate via `OPENAI_API_KEY` (cleanest for CI/API-key users), or
  2. When the user's credentials are stored in file mode (`cli_auth_credentials_store = "file"`), symlink or copy only `~/.codex/auth.json` (never log or inspect its contents) into the ephemeral `CODEX_HOME`, or rely on the OS keyring when `cli_auth_credentials_store = "keyring"` / `"auto"`.
  This eliminates `$CODEX_HOME/AGENTS.md`, `$CODEX_HOME/config.toml`, `$CODEX_HOME/hooks.json`, and `$CODEX_HOME/skills` leaks. Note that user-level `~/.agents/skills` outside `$CODEX_HOME` is a separate discovery path and must be accounted for if strict skill isolation is required.

---

## 2. Cross-OS Sandbox Parity (`--sandbox workspace-write` and `--approve-for-me`)

### 2.1 Sandbox Mode vs. Approval Policy (`--approve-for-me` and `--full-auto`)

Codex separates **physical OS enforcement** (`--sandbox` / `sandbox_mode`) from **approval routing** (`--ask-for-approval` / `approvals_reviewer`):

* `--sandbox workspace-write` (default): Allows reads across the filesystem (subject to OS permissions and denied read paths) while restricting writes and command execution strictly to the workspace root, configured writable roots, and temp directories. Sensitive metadata paths (`.git`, `.codex`, `.aws`) inside writable roots are kept read-only (`https://developers.openai.com/codex`).
* `--approve-for-me`: Active CLI flag (config equivalent: `approvals_reviewer = "auto_review"`). Keeps `workspace-write` kernel boundaries intact, but routes eligible approval requests to a separate background auto-reviewer agent instead of prompting the human interactively (`https://developers.openai.com/codex`).
* `--full-auto`: **Deprecated and removed** in Codex CLI v0.147.0+ (passing it returns an `unexpected argument` error). For non-interactive `codex exec` runs, use `--sandbox workspace-write` paired with `--ask-for-approval never` (or `--approve-for-me` when auto-review is desired).

### 2.2 Platform-by-Platform Sandbox Backends, Requirements, and Breakage Modes

| OS / Environment | Native Backend | Exact Requirements | Known Breakage Modes and Mitigations | Primary Source |
| :--- | :--- | :--- | :--- | :--- |
| **macOS** | Apple **Seatbelt** (`sandbox-exec` / SBPL) | Built into macOS; zero external dependencies. Propagates down descendant process trees automatically. | 1. Setting `exclude_tmpdir_env_var = true` or `exclude_slash_tmp = true` can break compilers/test runners that write to `$TMPDIR` or `/tmp`.<br>2. Tools needing Keychain, Mach services, or Unix domain sockets outside the workspace can fail inside strict SBPL profiles.<br>3. `.git`, `.codex`, `.aws` are read-only inside `workspace-write`, so git commit/ref updates inside the sandbox fail unless approved/outside sandbox. | `https://developers.openai.com/codex` (Security / Config Reference), `https://github.com/openai/codex` |
| **Linux** | **Bubblewrap (`bwrap`)** + `seccomp-bpf` (`features.use_linux_sandbox_bwrap = true`); **Landlock** fallback | `bwrap` installed via distro package manager; unprivileged user/mount/network namespaces; `/dev/net/tun` rd/wr where network proxying is used; Linux kernel 5.13+ for Landlock fallback. | 1. **Ubuntu 24.04+ AppArmor restriction:** `kernel.apparmor_restrict_unprivileged_userns = 1` blocks `bwrap` namespace/loopback setup, throwing `bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted` or `bwrap: Failed to make / slave: Permission denied`. Mitigation: install/load the `bwrap-userns-restrict` AppArmor profile or run `sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`.<br>2. **Nested containers (Docker/CI):** Containers without unprivileged userns or required capabilities cannot spawn `bwrap` or Landlock.<br>3. **Older kernels:** Landlock fallback fails with `error running landlock: Sandbox(LandlockRestrict)`. | `https://developers.openai.com/codex` (Security), `https://github.com/openai/codex` |
| **Windows (Native)** | 1. **`mxc`** (Microsoft Execution Containers, default on Win11 24H2/25H2+)<br>2. **`elevated`** (legacy fallback)<br>3. **`unelevated`** (legacy fallback) | `mxc`: Supported Windows 11 24H2/25H2+ build (no custom local user required).<br>`elevated`: One-time admin setup to provision dedicated low-privilege local Windows user + NTFS ACLs + WFP firewall rules.<br>`unelevated`: No admin required; uses restricted token + synthetic SIDs. | 1. **Existing file NTFS ACL trap (`elevated`):** Pre-existing files/venvs (`.venv`, `.pyd`, `.dll`) created before sandbox init may not receive inherited `(OI)(CI)` ACEs, causing `Access is denied` / `PermissionError`.<br>2. **Ownership conflict (`elevated`):** Workspace owned by `BUILTIN\Administrators` without `WRITE_DAC` fails `SetNamedSecurityInfoW` (Error 5: Access Denied), causing setup crashes or fallback loops.<br>3. **`unelevated` parity gap:** Weaker network isolation and **does not support denied read paths**.<br>4. Dropping user config (`--ignore-user-config`) can strip saved Windows sandbox mode preferences unless passed via `-c`. | `https://developers.openai.com/codex` (Windows Support), `https://github.com/openai/codex` |
| **Windows (WSL2)** | Linux **`bwrap` + `seccomp-bpf`** inside WSL2 distro | Repository stored on native WSL2 ext4 filesystem; `bwrap` installed in the WSL2 Linux distro. | Bypasses Windows NTFS ACL and ownership traps completely. Subject to the same Linux `bwrap` / Ubuntu 24.04 AppArmor caveats inside the WSL2 distro. Recommended by OpenAI when Linux toolchains (`make`, `docker`) are required or enterprise policy blocks native Windows sandbox setup. | `https://developers.openai.com/codex` (Windows Support) |

### 2.3 Writable Roots (`--add-dir`) and Network Access Controls

* **Expanding writable roots:**
  * CLI flag: `--add-dir <path>` whitelists additional directories outside the current working directory.
  * Config (`config.toml`): `[sandbox_workspace_write]` supports:
    * `writable_roots = ["/path/a", "/path/b"]`
    * `exclude_tmpdir_env_var = false` (default; set `true` to block writes to `$TMPDIR`)
    * `exclude_slash_tmp = false` (default; set `true` to block writes to `/tmp`)
  * Even inside writable roots, `.git`, `.codex`, and `.aws` are protected as read-only overlays (`https://developers.openai.com/codex`).
* **Network access controls:**
  * Default: `[sandbox_workspace_write] network_access = false` (no outbound network inside the sandbox; on Linux `bwrap` uses `--unshare-net` loopback-only).
  * When enabled (`network_access = true`), Codex routes sandboxed traffic through a shared local network proxy that can enforce domain allowlists and denylists configured in `config.toml` / `requirements.toml` (`https://developers.openai.com/codex`).

---

## 3. Context Window and Token Governance

### 3.1 Official Model Specifications and the 272K Pricing Cliff

According to OpenAI developer documentation (`https://developers.openai.com`), the GPT-6 model family (Astra, Sol, Terra, Luna) and `gpt-5.6-luna` share a unified **1,050,000-token context window** and **128,000-token maximum output limit**.

| Model Family | Model IDs | Context Window | Max Output Tokens | Standard ("Short" <= 272K) API Pricing (per 1M tokens) | Notes / Recommended Role | Primary Source |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **GPT-6 Astra** | `gpt-6.3-astra`<br>(`gpt-6.2-astra`, `gpt-6-astra`) | 1,050,000 | 128,000 | `$8` input / `$40` output (`gpt-6.3-astra`; up to `$10` / `$50` on specific sub-version deployments) | Flagship reasoning and end-to-end coding (`low`..`max` reasoning). Earlier checkpoints (`gpt-6.2-astra`, `gpt-6-astra`) share the 1.05M / 128K architecture; exact historical per-checkpoint rates were not separately itemized in retrieved primary docs. | `https://developers.openai.com` (Models / Pricing) |
| **GPT-6 Sol** | `gpt-6.2-sol`<br>(`gpt-6.1-sol`, `gpt-6-sol`) | 1,050,000 | 128,000 | `$2` input / `$10` output (`gpt-6.2-sol`) | Primary balanced workhorse for everyday coding and scaling agents (`low`..`max` reasoning). `gpt-6.1-sol` and `gpt-6-sol` share the 1.05M / 128K architecture. | `https://developers.openai.com` (Models / Pricing) |
| **GPT-6 Terra** | `gpt-6.1-terra` | 1,050,000 | 128,000 | `$1` input / `$5` output | Fast visual reasoning, browser/computer use, document processing (`none`..`max` reasoning). | `https://developers.openai.com` (Models / Pricing) |
| **GPT-6 Luna** | `gpt-6-luna` | 1,050,000 | 128,000 | `$0.10` input / `$0.50` output | High-volume, cost-sensitive repeatable tasks (`none`..`max` reasoning). | `https://developers.openai.com` (Models / Pricing) |
| **GPT-5.6 Luna** | `gpt-5.6-luna` | 1,050,000 | 128,000 | `$0.20` input / `$1.20` output | Predecessor efficient tier; superseded in cost efficiency by `gpt-6-luna`. | `https://developers.openai.com` (Models / Pricing) |

#### Critical Budget Boundary: The 272,000-Token "Short" vs. "Long" Pricing Cliff

* OpenAI API pricing splits requests at **272,000 input tokens**: **"Short"** (<= 272,000 input tokens) vs. **"Long"** (> 272,000 input tokens) (`https://developers.openai.com`).
* Crossing 272,000 input tokens triggers a **whole-call pricing multiplier** (commonly 2x input / 1.5x output across the entire request, not just the overage tokens).
* Because multi-turn agent loops resend conversation history on every turn, leaving compaction at the default ~90% of 1.05M (~945K) causes long sessions to silently cross 272K and incur long-context rates on every subsequent turn.
* **Recommended compaction budget:**
  * **Cost-governed runs (stay in Short tier):** Set `model_auto_compact_token_limit = 250000` (or `270000`) to compact before crossing the 272K cliff.
  * **Deep single-context runs (Long tier explicitly budgeted):** Set `model_context_window = 1000000` and `model_auto_compact_token_limit = 900000` (leaving headroom for the 128K max output window).

### 3.2 Native Codex CLI Context and Usage Controls

1. **`model_context_window`** (`config.toml` or `-c model_context_window=<int>`):
   Sets the active context window capacity recognized by Codex for the session (`https://developers.openai.com/codex`).
2. **`model_auto_compact_token_limit`** (`config.toml` or `-c model_auto_compact_token_limit=<int>`):
   Overrides the automatic history compaction threshold (default is ~90% of the active window) (`https://developers.openai.com/codex`).
3. **`model_auto_compact_token_limit_scope`**:
   Controls what the compaction threshold measures: `"total"` (entire active context) or `"body_after_prefix"` (growth after a carried compaction prefix) (`https://developers.openai.com/codex`).
4. **Structured usage stream (`codex exec --json`):**
   In non-interactive JSONL mode, Codex emits lifecycle events (`thread.started`, `turn.started`, `item.*`, `turn.completed`, `turn.failed`). Each `turn.completed` event includes a structured `usage` object (`https://developers.openai.com/codex`):
   ```json
   {
     "type": "turn.completed",
     "usage": {
       "input_tokens": 12450,
       "cached_input_tokens": 10200,
       "output_tokens": 420,
       "reasoning_tokens": 150
     }
   }
   ```
5. **Interactive TUI inspection:** `/status` shows active model and remaining context capacity; `/compact` triggers manual compaction; `/hooks` inspects and trusts configured hooks (`https://developers.openai.com/codex`).

### 3.3 Native Lifecycle Hooks vs. Hard Token / Cost Caps

* **Native Hooks (`hooks.json` or `[hooks]` in `config.toml`):**
  Codex supports 12 lifecycle hook events across `/etc/codex/hooks.json`, `%ProgramData%\OpenAI\Codex\hooks.json`, `$CODEX_HOME/hooks.json`, and trusted `.codex/hooks.json` (`https://developers.openai.com/codex` Hooks):
  * Session/Subagent: `SessionStart`, `SessionEnd`, `SubagentStart`, `SubagentStop`
  * Prompt/Turn: `UserPromptSubmit`, `Stop`, `Interrupt`
  * Tool/Permission: `PreToolUse`, `PostToolUse`, `PermissionRequest`
  * Compaction/Model: `PreCompact` (can return `continue: false` to block compaction), `PostCompact`, `PreModelRequest`, `PostModelRequest`
* **Why native hooks cannot enforce a hard token cap:**
  `PreModelRequest` and `PostModelRequest` are **strictly observation-only** (telemetry, auditing, and logging). Their `stdout` cannot veto, modify, or abort an outgoing model request (`https://developers.openai.com/codex`).
* **No native hard token/cost cap flag in Codex CLI:**
  Codex CLI does **not** provide a built-in hard session token kill-switch or dollar cap flag (such as `--max-budget-usd`). `model_auto_compact_token_limit` only triggers summarization of context; it does not stop the agent from running indefinitely across many compacted turns.
* **Recommended hard-cap architecture for headless `codex exec`:**
  Run `codex exec --json` under an external wrapper/orchestrator that:
  1. Passes `-c model_auto_compact_token_limit=250000` (for Short-tier cost control),
  2. Parses every `turn.completed` JSONL event on stdout in real time, accumulating `input_tokens`, `cached_input_tokens`, and `output_tokens` (and computing estimated USD cost from the active model's rate card), and
  3. Sends `SIGTERM` (then `SIGKILL`) to the `codex` process group immediately if cumulative tokens, estimated spend, turn count, or wall-clock duration exceeds the configured hard cap.

---

## 4. Primary Sources

* OpenAI Codex Documentation (Config Basics, Config Reference, CLI Reference, Security, Hooks, AGENTS.md Guide, Skills, Windows Support): `https://developers.openai.com/codex`
* OpenAI Developer Platform (GPT-6 Astra, Sol, Terra, Luna, and GPT-5.6 Luna model specifications and Short/Long >272K pricing): `https://developers.openai.com`
* OpenAI Codex CLI Open-Source Repository, Releases (including v0.147.0 `--full-auto` removal and v0.179.0), and Issues (including `#49333` `--ignore-user-config` project layer interaction, Linux `bwrap`/AppArmor `kernel.apparmor_restrict_unprivileged_userns`, and Windows NTFS ACL `SetNamedSecurityInfoW` issues): `https://github.com/openai/codex`
