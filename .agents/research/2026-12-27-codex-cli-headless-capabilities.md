# OpenAI Codex CLI (v0.179.0+) Headless Execution, Resume, and JSONL Protocol Capabilities

**Date:** 2026-12-27
**Target Version:** `codex-cli 0.179.0` (released 2026-12-17; verified locally via `codex --version` and cross-checked against `github.com/openai/codex` and `developers.openai.com/codex`)
**Scope:** Primary-source inventory of `codex exec` subcommands, experimental/utility surfaces, exact `--json` JSONL event schema, flag interactions and `resume` inheritance rules, and known headless failure modes for Antigravity orchestration.

---

## Executive Summary

1. **Best orchestration surface for Antigravity:** Keep **`codex exec` + `codex exec resume` (with `--json` and `-o`)** as the primary orchestration pattern for bounded, per-turn Antigravity subagent or workflow handoffs. None of the newer surfaces (`codex exec-server`, `codex app-server`, `codex agents`, `codex queue`, `codex sandbox`, `codex doctor`) are strictly better for stateless or turn-bounded orchestration:
   - `codex app-server` (bidirectional JSON-RPC over stdio/Unix socket/WebSocket) is only strictly better if Antigravity needs a **long-lived daemon** with live mid-turn interrupts, real-time token/compaction notifications, or interactive approval callbacks. It adds daemon lifecycle, handshake (`initialize`/`initialized`), and socket/JSON-RPC client complexity.
   - `codex exec-server` is a lower-level **command execution/sandbox runtime service** (not a model-turn orchestrator).
   - `codex queue` only enqueues messages onto an existing session (fire-and-forget, no JSONL output stream or structured return).
   - `codex doctor --json` is strictly useful as a **pre-flight health check**, not an execution engine.
2. **Breaking chronological change in v0.179.0:** `--full-auto` has been **removed** (`codex exec --full-auto --help` returns `error: unexpected argument '--full-auto' found`). Use `-s workspace-write` or `--approve-for-me` instead. Also, `-c/--config <key=value>` is marked **Deprecated** in `codex-cli 0.179.0` help output in favor of dedicated flags or `config.toml`.
3. **Critical `codex exec resume` flag-placement rule:** Flags like `-s/--sandbox`, `-p/--profile`, `--approve-for-me`, `--subagents`, `--no-subagents`, `-C/--cd`, and `--add-dir` are **rejected after `resume`** (`codex exec resume -s ...` fails in `clap`), but **accepted before `resume`** (`codex exec -s workspace-write resume <id> ...`). Even when accepted, known 2026 bugs (`openai/codex` #69701, #40702) mean orchestrators must explicitly verify or re-pass sandbox/cwd expectations rather than assuming silent persistence.
4. **JSONL protocol limits:** `codex exec --json` emits a fixed 8-variant `ThreadEvent` stream (`thread.started`, `turn.started`, `turn.completed`, `turn.failed`, `item.started`, `item.updated`, `item.completed`, `error`). It does **not** emit dedicated mid-turn token usage, context compaction, or approval-request events; token usage is aggregated onto `turn.completed` (and historically omitted on `turn.failed`).
5. **Process exit codes are not reliable alone:** Documented bugs (#46246, #64358) show `codex exec` exiting `0` on silent Linux sandbox setup failures or internal bootstrap failures. Orchestrators must parse the `--json` stream for `turn.completed` and validate `-o` / `agent_message` payload presence and schema compliance.

---

## 1. Subcommand and Surface Inventory (`codex-cli 0.179.0`)

All CLI signatures below are verified directly against local `codex <subcmd> --help` on `codex-cli 0.179.0` and cross-checked with `developers.openai.com/codex` and `github.com/openai/codex`.

### 1.1 `codex exec` Subcommands

| Subcommand | Usage (`codex-cli 0.179.0`) | Purpose & Key Capabilities | Primary Source |
| :--- | :--- | :--- | :--- |
| `codex exec` (alias `e`) | `codex exec [OPTIONS] [PROMPT]` | Non-interactive execution. Streams progress to `stderr` and final agent message (or JSONL with `--json`) to `stdout`. Supports `--output-schema`, `-o`, `--json`, `--worktree`, `--approve-for-me`, `--subagents`/`--no-subagents`, `--ephemeral`, `--remote`, `--cloud`. | `codex exec --help`; `developers.openai.com/codex/noninteractive` |
| `codex exec resume` | `codex exec resume [OPTIONS] [SESSION_ID] [PROMPT]` | Resumes a recorded session by UUID or thread name (UUID takes precedence if it parses), or `--last` for newest session (`--all` disables cwd filtering). Accepts `--json`, `--output-schema`, `-o`, `-m`, `-i`, `--worktree`, `--ephemeral`, `--remote`, `--cloud`. | `codex exec resume --help` |
| `codex exec fork` | `codex exec fork [OPTIONS] <SESSION_ID> [PROMPT]` | Forks an existing session (UUID or thread name) into a new session with a fresh ID, preserving the original transcript. Accepts an optional follow-up `[PROMPT]` (required when using `--cyber-access-program`), `-i`, `--json`, `--output-schema`, `-o`, `-m`, `--worktree`. | `codex exec fork --help` |
| `codex exec review` | `codex exec review [OPTIONS] [PROMPT]` | Non-interactive code review against the current repo. Supports `--uncommitted`, `--base <BRANCH>`, `--commit <SHA>`, `--title <TITLE>`, `--json`, `-o`, `-m`, `--worktree`. Explicitly notes `--output-schema` and `--cyber-access-program` are **not supported with review**. (Top-level `codex review` is a thinner wrapper without `--json`, `-o`, `-m`, or `--worktree`.) | `codex exec review --help`; `codex review --help` |

### 1.2 Experimental and Utility Surfaces

| Command | Stability & Role (`codex-cli 0.179.0`) | Better than `codex exec` + `resume` for Antigravity? | Primary Source |
| :--- | :--- | :--- | :--- |
| `codex app-server` | `[experimental]` Bidirectional JSON-RPC server over `stdio://` (default), `unix://[PATH]`, `ws://IP:PORT`, or `off`. Includes `daemon` (`start`/`stop`/`restart`/`bootstrap`/`version`), `proxy`, `generate-ts`, and `generate-json-schema`. Requires `initialize` -> `initialized` handshake. | **Only for stateful/interactive supervision, not strictly better for bounded handoffs.** Better if Antigravity needs mid-turn interrupts, live token/compaction notifications, or interactive approval callbacks. Worse for simple workflow handoffs because it adds daemon lifecycle management, stateful socket/JSON-RPC framing, and experimental protocol churn. | `codex app-server --help`; `codex app-server daemon --help`; `developers.openai.com/codex` |
| `codex exec-server` | `[EXPERIMENTAL]` Standalone command-execution and sandbox backend service (`ws://`, `stdio`, `stdio-mux`, `forward`, Linux PID namespace isolation, SOCKS/CONNECT proxy, remote Noise/Direct registration). | **No (wrong layer).** `exec-server` executes sandboxed shell commands on behalf of a Codex runtime/remote environment; it is not an LLM agent turn orchestrator. | `codex exec-server --help`; `github.com/openai/codex` |
| `codex agents` | Interactive TUI "agent command center to browse and switch sessions" (`--no-daemon`, `--remote`, `--cloud`, `--no-alt-screen`). | **No.** Human-facing interactive TUI, not a headless automation interface. | `codex agents --help` |
| `codex queue` | Enqueues a message onto an existing session (`--thread <UUID\|name> --message <TEXT>`, optional `--resume` to poke the local daemon or `--remote` server). | **No.** Fire-and-forget message enqueueing with no `--json` event stream, no `-o` capture, and no synchronous completion contract (`--resume` explicitly warns and still exits 0 if resume fails). Useful only if poking a daemon-managed thread. | `codex queue --help` |
| `codex sandbox` | Runs an arbitrary shell command directly inside Codex's OS sandbox (`codex sandbox [OPTIONS] [COMMAND]...`, supports `-P/--permission-profile`, `-p/--profile`, `-C`, `--sandbox-state-json`). | **No (complementary tool only).** Executes raw commands without an LLM agent. | `codex sandbox --help` |
| `codex doctor` | Diagnoses local installation, config, auth, and runtime health. Supports `--json` ("Emit a redacted machine-readable report"), `--network-only`, `--summary`. | **Complementary (pre-flight only).** Strictly better than running a dummy `codex exec` turn to verify auth, config, and network health before launching a workflow. | `codex doctor --help` |

---

## 2. Exact `--json` JSONL Event Schema

Source of truth: `codex-rs/exec/src/exec_events.rs` and `codex-rs/exec/src/event_processor_with_jsonl_output.rs` in `github.com/openai/codex`.

When `--json` is passed to `codex exec` (or `resume`, `fork`, `review`), Codex prints newline-delimited JSON objects to `stdout`, each serialized from `ThreadEvent` (`#[serde(tag = "type")]`).

### 2.1 Top-Level `ThreadEvent` Variants

| `type` value | Rust Variant | Purpose & Key Fields | Primary Source |
| :--- | :--- | :--- | :--- |
| `thread.started` | `ThreadStarted(ThreadStartedEvent)` | First event emitted when a thread initializes. Exposes `thread_id` (UUID needed for `codex exec resume <thread_id>`). | `codex-rs/exec/src/exec_events.rs` |
| `turn.started` | `TurnStarted(TurnStartedEvent)` | Emitted when a new turn begins after submitting a prompt. | `codex-rs/exec/src/exec_events.rs` |
| `turn.completed` | `TurnCompleted(TurnCompletedEvent)` | Emitted when a turn finishes successfully. Carries aggregated `usage: Usage`. | `codex-rs/exec/src/exec_events.rs` |
| `turn.failed` | `TurnFailed(TurnFailedEvent)` | Emitted when a turn terminates with a fatal error. Carries error details (`error: ThreadErrorEvent`). | `codex-rs/exec/src/exec_events.rs` |
| `item.started` | `ItemStarted(ItemStartedEvent)` | Emitted when a new `ThreadItem` enters the thread (typically `in_progress`). Carries `item: ThreadItem`. | `codex-rs/exec/src/exec_events.rs` |
| `item.updated` | `ItemUpdated(ItemUpdatedEvent)` | Emitted for incremental updates to an active `ThreadItem`. Carries `item: ThreadItem`. | `codex-rs/exec/src/exec_events.rs` |
| `item.completed` | `ItemCompleted(ItemCompletedEvent)` | Emitted when a `ThreadItem` reaches a terminal state (success, failure, or declined). Carries `item: ThreadItem`. | `codex-rs/exec/src/exec_events.rs` |
| `error` | `Error(ThreadErrorEvent)` | Unrecoverable top-level stream error outside a specific item. | `codex-rs/exec/src/exec_events.rs` |

#### `Usage` Struct (attached to `turn.completed`)

Verified from `codex-rs/exec/src/exec_events.rs`:

```rust
pub struct Usage {
    pub input_tokens: i64,
    pub cached_input_tokens: i64,
    #[serde(default)]
    pub cache_write_input_tokens: i64,
    pub output_tokens: i64,
    pub reasoning_output_tokens: i64,
}
```

### 2.2 `ThreadItem` and `ThreadItemDetails` Variants

Each `item.*` event wraps a `ThreadItem` containing an `id` and flattened `ThreadItemDetails` (`#[serde(tag = "type", rename_all = "snake_case")]`).

| `item.type` | Rust Struct | Documented Fields & Statuses | Primary Source |
| :--- | :--- | :--- | :--- |
| `agent_message` | `AgentMessageItem` | Natural-language response text or structured JSON string (when `--output-schema` is active). | `codex-rs/exec/src/exec_events.rs` |
| `reasoning` | `ReasoningItem` | Agent's internal reasoning summary text. | `codex-rs/exec/src/exec_events.rs` |
| `command_execution` | `CommandExecutionItem` | `command: String`, `aggregated_output: String`, `exit_code: Option<i32>`, `status: CommandExecutionStatus` (`in_progress`, `completed`, `failed`, `declined`). | `codex-rs/exec/src/exec_events.rs` |
| `file_change` | `FileChangeItem` | `changes: Vec<FileUpdateChange>` (path/URI + `PatchChangeKind`: `add`, `delete`, `update`), `status: PatchApplyStatus` (`in_progress`, `completed`, `failed`). | `codex-rs/exec/src/exec_events.rs` |
| `mcp_tool_call` | `McpToolCallItem` | Tracks MCP server name, tool name, arguments, progress, `McpToolCallItemResult` / `McpToolCallItemError`, and `McpToolCallStatus`. | `codex-rs/exec/src/exec_events.rs` |
| `web_search` | `WebSearchItem` | Tracks web search queries/actions initiated by the agent. | `codex-rs/exec/src/exec_events.rs` |
| `todo_list` | `TodoListItem` | `items: Vec<TodoItem>` tracking agent plan/checklist state. | `codex-rs/exec/src/exec_events.rs` |
| `collab_tool_call` | `CollabToolCallItem` | Multi-agent/subagent collaboration tool invocations (spawn, send input, wait). | `codex-rs/exec/src/exec_events.rs` |
| `error` | `ErrorItem` | Non-fatal error surfaced as a thread item within the stream. | `codex-rs/exec/src/exec_events.rs` |

*(Note: Because `raw.githubusercontent.com` could not be fetched directly in this environment, exact field names inside `McpToolCallItem`, `CollabToolCallItem`, `WebSearchItem`, and `ErrorItem` beyond those verified above should be treated as partial and checked against the exact release tag if building strict Rust/TypeScript deserializers; `codex app-server generate-json-schema` only emits the `app-server` protocol schema, not `exec_events.rs`.)*

### 2.3 Mid-Turn Token, Compaction, and Approval Events

- **No dedicated mid-turn token usage event in `codex exec --json`:** Internal `TokenCount` / `ThreadTokenUsageUpdated` events are aggregated inside `event_processor_with_jsonl_output.rs` and surfaced only on `turn.completed` (`usage`). Failed or interrupted turns (`turn.failed`) have historically omitted token usage metrics (`openai/codex` issue tracking `turn.failed` token accounting).
- **No dedicated context compaction event in `codex exec --json`:** Context compaction happens internally during long turns (with feature flags like `async_compaction` under development in v0.179.0), and unhandled internal notifications fall through `_ => CodexStatus::Running` in `event_processor_with_jsonl_output.rs` rather than emitting a `ThreadEvent` variant.
- **No interactive approval-request event in `codex exec --json`:** `codex exec` is non-interactive; commands are either allowed by the sandbox/policy, auto-reviewed via `--approve-for-me`, or declined (`CommandExecutionStatus::Declined` / immediate failure returned to the model). Interactive approval prompts (`item/commandExecution/requestApproval`) exist only in `codex app-server`.

---

## 3. Flag Interactions and `codex exec resume` Inheritance

All flag availability and placement rules below were verified directly against `codex-cli 0.179.0` (`codex exec --help`, `codex exec resume --help`, and `clap` parsing checks).

### 3.1 Key Flag Interactions

| Flag(s) | Exact Behavior & Interactions (`codex-cli 0.179.0`) | Primary Source |
| :--- | :--- | :--- |
| `--output-schema <FILE>` + `-o/--output-last-message <FILE>` + `--json` | `--output-schema` constrains the model's final response shape to the provided JSON Schema file (not supported with `review`). `-o` writes the final agent message directly to `<FILE>`. `--json` streams `ThreadEvent` JSONL to `stdout`. All three can be combined cleanly: `--json` gives structured telemetry on `stdout` while `-o` captures the clean final JSON payload to disk without having to extract `agent_message` from JSONL. | `codex exec --help`; `developers.openai.com/codex` |
| Stdin (`-`) vs positional `[PROMPT]` | On `codex exec`: if `[PROMPT]` is omitted or `-`, instructions are read from `stdin`. If `stdin` is piped **and** a positional `[PROMPT]` is also given, `stdin` is appended as a `<stdin>` block. `codex exec resume` and `fork` document the same `<stdin>` block rule in `--help` ("If you open a pipe, close it before waiting for output"), **but see Pitfall #3 below** (`openai/codex` #60999). | `codex exec --help`; `codex exec resume --help`; `codex exec fork --help` |
| `--worktree` | Creates and runs the session in a new managed Git worktree under `$CODEX_HOME/worktrees`. Accepted on `exec`, `exec resume`, `exec fork`, and `exec review`. | `codex exec --help`; `github.com/openai/codex` #67799 |
| `--approve-for-me` | Routes approval requests through automatic review (OpenAI-managed reviewer model) using the `workspace-write` sandbox. Replaces the removed `--full-auto` flag. | `codex exec --help`; `developers.openai.com/codex` |
| `--subagents` / `--no-subagents` | Enables or disables subagent tools by default for a new local thread. `--no-subagents` states: "The thread can retain this choice on resume and fork. Enabling `features.multi_agent_v2` takes precedence over this preference." Under `--subagents`, legacy tool-selection models can still be kept disabled by `features.multi_agent=false`. | `codex exec --help` |
| `-m/--model <MODEL>` | Overrides the model for the turn. With `--remote <ADDR>`, explicit `--model` and `-c model_reasoning_effort` update the remote thread for this turn and subsequent turns; omitted settings are inherited from the server. | `codex exec --help`; `codex exec resume --help` |
| `-p/--profile <CONFIG_PROFILE_V2>` | Layers `$CODEX_HOME/<name>.config.toml` on top of the base user config. Note the v2 file-layering semantics in `codex-cli 0.179.0`. | `codex exec --help` |

### 3.2 What `codex exec resume` Accepts Directly vs Parent-Before-Subcommand vs Inherits

Verified by running `codex exec <flag> resume --help` vs `codex exec resume <flag> --help` on `codex-cli 0.179.0`:

- **Accepted directly after `resume` (`codex exec resume <FLAGS> <SESSION_ID> [PROMPT]`):**
  - Resume-specific: `--last`, `--all`, `-i/--image <FILE>`
  - Shared/global exec flags: `-m/--model`, `--output-schema <FILE>`, `--json`, `-o/--output-last-message <FILE>`, `--worktree`, `-c/--config` (deprecated), `--enable <FEATURE>`, `--disable <FEATURE>`, `--cloud`, `--env <ENV_ID>`, `--remote <ADDR>`, `--remote-auth-token-env <ENV_VAR>`, `--strict-config`, `--dangerously-bypass-approvals-and-sandbox`, `--dangerously-bypass-hook-trust`, `--thread-source <SOURCE>`, `--cyber-access-program <PROGRAM>`, `--skip-git-repo-check`, `--trust`, `--ephemeral`, `--ignore-user-config`, `--ignore-rules`.
- **Rejected after `resume`, but ACCEPTED before `resume` (`codex exec <FLAGS> resume <SESSION_ID> [PROMPT]`):**
  - `-s/--sandbox <SANDBOX_MODE>`
  - `-p/--profile <CONFIG_PROFILE_V2>`
  - `--approve-for-me`
  - `--subagents` / `--no-subagents`
  - `-C/--cd <DIR>`
  - `--add-dir <DIR>`
  - `--oss`, `--local-provider`, `--color`
- **Inherited from the persisted session rollout (when omitted):**
  - Conversation transcript/history, thread ID, persisted `cwd` / workspace roots (subject to bug #40702 below), and `--no-subagents` preference (unless overridden by `features.multi_agent_v2`).
  - **Warning:** Sandbox mode from `-s workspace-write` is **not** reliably preserved on resume due to bug #69701 (see Section 4).

---

## 4. Known Pitfalls, Bugs, and Failure Modes in Headless `codex exec` / `resume`

Every failure mode below is backed by a primary-source `openai/codex` GitHub issue or direct `codex-cli 0.179.0` CLI verification:

| # | Pitfall / Failure Mode | Primary Source | Mitigation for Antigravity Orchestration |
| :--- | :--- | :--- | :--- |
| 1 | **Exit code `0` on silent Linux sandbox or bootstrap failures:** In hardened containers (e.g., blocked user namespaces / missing bubblewrap) or when internal bootstrap dependencies (like code-mode hosts) fail, `codex exec` can fail to run commands and still exit with status `0`. | `openai/codex` #46246; #64358; (also macOS `app-server` #40010) | Never trust exit code `0` alone. Parse `--json` for `turn.completed`, check for `error` / `turn.failed` events, and verify non-empty `-o` output. Run `codex doctor --json` as pre-flight. |
| 2 | **Stdin deadlock when non-TTY pipe has no writer:** Passing a positional prompt when `stdin` is an open non-TTY pipe with no writer causes `codex exec` to hang indefinitely at 0% CPU waiting for EOF. | `openai/codex` #20919; `codex exec resume --help` | Always redirect stdin from `/dev/null` (`stdin=subprocess.DEVNULL`) when passing a positional prompt, or explicitly close the stdin pipe immediately after writing. |
| 3 | **Piped `stdin` silently dropped on `resume` and `fork` with a prompt:** Despite `--help` claiming piped stdin is appended as a `<stdin>` block, `codex exec resume` and `codex exec fork` silently discard piped stdin when a positional prompt is also supplied, and exit `0`. | `openai/codex` #60999 | Pass the full prompt either strictly via `-` (stdin-only) or strictly as the positional `[PROMPT]` argument; never mix both on `resume` or `fork`. |
| 4 | **`codex exec resume` drops `-s workspace-write` back to read-only:** Threads started with `codex exec -s workspace-write` can lose write privileges on `codex exec resume <id>` because legacy `-s` fails to persist the active permission profile in the initial turn context. | `openai/codex` #69701 | Pass `-s workspace-write` (or `--approve-for-me` / named profile `-p`) **before** `resume` (`codex exec -s workspace-write resume <id> ...`), or set `sandbox_mode = "workspace-write"` in repo/profile config. |
| 5 | **`codex exec resume` overrides persisted `cwd` / worktree when `-C` is omitted:** Resuming a thread created in a managed `--worktree` or custom `-C` directory can silently rebind to the caller's current directory if `-C` is not explicitly supplied. | `openai/codex` #40702 | Record the worktree/working directory from the initial run and explicitly pass `codex exec -C <dir> resume <id> ...` (and do not blindly pass `--worktree` again on resume, which allocates a new worktree). |
| 6 | **`--worktree` leaks unowned Git worktrees on `--output-schema` failure:** `codex exec --worktree` allocates and registers the Git worktree *before* validating `--output-schema`, leaving orphaned checkouts behind on every failed retry if the schema file is missing or malformed. | `openai/codex` #67799 | Validate the JSON Schema file locally before invoking `codex exec --worktree`. |
| 7 | **Schema adherence and structured-output failure modes:** (a) Strict schemas on `exec`/`resume` can immediately hit `max_output_tokens` and return no result (#58728); (b) constraints like `minLength`/`maxLength` can trigger model-dependent whitespace/newline stalls and timeouts (#54285); (c) `--output-schema` can leak into intermediate agent progress messages instead of applying only to the final message (#19816). | `openai/codex` #58728; #54285; #19816 | Keep `--output-schema` simple (avoid `minLength`/`maxLength`), validate the `-o` file against the schema in the orchestrator after exit, and handle empty/truncated output as a retryable failure. |
| 8 | **JSONL stream drops and mid-turn compaction hazards:** (a) Interrupted collaboration tool calls can drop `item.completed` (#64610); (b) proposed plan items can be omitted at turn completion (#67804); (c) mid-turn auto-compaction can lose goal continuation/audit constraints (#19910) or break subagent fork replay (#67124). | `openai/codex` #64610; #67804; #19910; #67124 | Do not assume every `item.started` receives a matching `item.completed` before `turn.completed`/`turn.failed`. Pass `--no-subagents` when Antigravity itself is the orchestrator to avoid nested subagent complexity and compaction replay bugs. |
| 9 | **`--full-auto` removed in v0.179.0:** Scripts invoking `codex exec --full-auto` fail immediately with `error: unexpected argument '--full-auto' found`. | `codex exec --full-auto --help` (`codex-cli 0.179.0`) | Replace `--full-auto` with `-s workspace-write` or `--approve-for-me`. |

---

## 5. Recommended Invocation Pattern for Antigravity Orchestration

For bounded, deterministic Antigravity handoffs on `codex-cli 0.179.0+`:

```bash
# Pre-flight (optional, fast health check)
codex doctor --json --summary

# Initial turn (stdin closed via </dev/null or prompt passed via stdin with '-')
codex exec \
  -s workspace-write \
  --no-subagents \
  -C /path/to/repo \
  --json \
  --output-schema /path/to/schema.json \
  -o /path/to/last-message.json \
  - < /path/to/prompt.txt

# Follow-up turn on the same thread_id (parent flags placed BEFORE 'resume')
codex exec \
  -s workspace-write \
  --no-subagents \
  -C /path/to/repo \
  resume "$THREAD_ID" \
  --json \
  --output-schema /path/to/schema.json \
  -o /path/to/last-message.json \
  - < /path/to/followup.txt
```

**Orchestrator post-conditions:**
1. Verify process exit code is `0` **and** `--json` stdout emitted `turn.completed` with no `turn.failed` or top-level `error`.
2. Capture `thread_id` from `thread.started` for any subsequent `resume` or `fork`.
3. Read and schema-validate the `-o` output file directly (never rely solely on `exit_code == 0`).

---

## Primary Sources

- Local binary verification: `codex-cli 0.179.0` (`codex --version`, `codex --help`, `codex exec --help`, `codex exec resume --help`, `codex exec fork --help`, `codex exec review --help`, `codex review --help`, `codex exec-server --help`, `codex app-server --help`, `codex app-server daemon --help`, `codex agents --help`, `codex queue --help`, `codex sandbox --help`, `codex doctor --help`, `codex features list`).
- OpenAI Codex official docs: `https://developers.openai.com/codex/noninteractive`, `https://developers.openai.com/codex/cli/reference`, `https://developers.openai.com/codex/app-server`.
- OpenAI Codex source repository: `https://github.com/openai/codex` (`codex-rs/exec/src/exec_events.rs`, `codex-rs/exec/src/event_processor_with_jsonl_output.rs`, `codex-rs/exec/src/cli.rs`, `codex-rs/exec/src/lib.rs`, `https://github.com/openai/codex/releases`).
- OpenAI Codex GitHub issues: `#14343`, `#19816`, `#19910`, `#20919`, `#22998`, `#40010`, `#40702`, `#46246`, `#54285`, `#58728`, `#60999`, `#64358`, `#64610`, `#67124`, `#67799`, `#67804`, `#69701`.
