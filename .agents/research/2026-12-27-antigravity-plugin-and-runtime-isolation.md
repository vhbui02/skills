# Antigravity Plugin Isolation, Team Updates, and Runtime Reproducibility for Codex-Orchestrating Workflows

**Date:** 2026-12-27
**Checked Latest Versions:** Antigravity CLI (`agy`) `1.6.4` (verified locally via `agy --version`); OpenAI Codex CLI (`@openai/codex`) `0.180.0` (released 2026-12-23, verified against `github.com/openai/codex/releases`).
**Scope:** Primary-source investigation of (1) machine-global prerequisites when distributing a Codex-orchestrating skill or plugin across teammates, (2) Antigravity first-party plugin installation and auto-update mechanisms, and (3) three architectural tiers for achieving Docker-image-like isolation and runtime reproducibility.

---

## Executive Summary

1. **Zero-prerequisite portability does not exist on the host.** A Codex-orchestrating Antigravity skill or plugin inherits at least seven machine-global dependencies: host OS, `codex` CLI binary and version, OS sandbox backend (`bwrap`/userns on Linux, Seatbelt on macOS, restricted tokens on Windows), `~/.codex/` config and OAuth/API-key state, Python 3.8+ / `ANTIGRAVITY_PYTHON` resolution, Antigravity terminal sandbox and permission grants, and VS Code / CLI Workspace Trust.
2. **Antigravity has no automatic Git-URL plugin updater.** Official Marketplace plugins (`antigravity-plugins-official` and `antigravity-plugins-partners`) support version checking and cross-surface sync (App and CLI), with permission-diff re-prompting on upgrade. By contrast, `agy` `1.6.4` has **no `agy plugin update` subcommand** (`agy plugin --help`), and repo-committed `.agents/plugins/<name>/` or `.agents/plugins.json` entries update strictly via VCS (`git pull`, git submodule, or git subtree).
3. **Recommended architecture by isolation requirement:**
   - **Best pragmatic default for most teams (Tier A + optional Dev Container):** Ship the plugin in-repo at `.agents/plugins/<name>/` (or via a git submodule/subtree), enforce a stdlib-only Python preflight doctor checking `codex --version` and sandbox health, pass `--ignore-user-config --ignore-rules` to `codex exec`, and pair with a project `devcontainer.json` (Tier B-DevContainer) for teammates who want full build/test parity.
   - **When to use per-call containerized `codex exec` (Tier B-Container):** Only when you can use API-key auth (`CODEX_API_KEY` / `OPENAI_API_KEY`) instead of ChatGPT OAuth `auth.json` (whose single-use rotating refresh tokens break under read-only or copied mounts) and either do not need project build toolchains inside `codex` or bake the project's full build image.
   - **Why Tier C (Sidecars / bundled binaries) is not a Docker substitute:** Antigravity plugins have no built-in OCI container runtime. Sidecars (`sidecar.json`) are host background/automation daemons, not ephemeral execution sandboxes, and bundling host binaries hits OS/arch matrices and macOS Gatekeeper/code-signing friction.

---

## 1. Machine-Global Prerequisites and Assumptions Inventory

When a team distributes a Codex-orchestrating skill or plugin across developer workstations, every layer below introduces potential drift or silent failure:

| Layer | Machine-Global Assumption / Prerequisite | Drift / Failure Modes Across Teammates | Primary Sources |
| :--- | :--- | :--- | :--- |
| **Host OS** | Linux, macOS, or Windows (native or WSL2). | Path separators, shell syntax (`sh -c` on Unix vs `cmd /c` on Windows in `hooks.json`), line endings, and OS-specific sandbox backends differ. | Local `agy-customizations/docs/hooks.md`; `developers.openai.com/codex` |
| **`codex` CLI binary & version** | `@openai/codex` installed on `PATH` (via `npm install -g @openai/codex`, `brew install --cask codex`, or `curl -fsSL https://chatgpt.com/codex/install.sh \| sh`). Latest as of Dec 2026: `0.180.0` (released 2026-12-23). | Teammates on older versions lack newer flags (e.g., `--ignore-user-config`, `--ignore-rules` added in commit `0af962c`; `--effort`, `--verbosity`, `--reasoning-summary` added in `0.180.0`). On macOS, GUI-launched Antigravity App from the Dock may not inherit shell `PATH` additions (`~/.npm-global/bin`, Homebrew). | `github.com/openai/codex/releases`; `antigravity.google/docs/features.md` (macOS Dock env caveat) |
| **Codex OS sandbox backend** | **Linux:** Bubblewrap (`bwrap`) + unprivileged user namespaces (`kernel.unprivileged_userns_clone=1`) + Landlock/seccomp. **macOS:** Apple Seatbelt (`sandbox-exec`). **Windows:** Write-restricted process tokens (and experimental `elevated_windows_sandbox = true` in `config.toml`). | On Linux, missing `/usr/bin/bwrap` (Codex has had hardcoded `/usr/bin/bwrap` lookup issues bypassing custom `PATH`), disabled userns, or restricted container kernels fail with `bwrap: No permissions to create a new namespace` or `RTM_NEWADDR`. On Windows, sandbox parity lags Unix without elevated sandbox config. | `developers.openai.com/codex`; `github.com/openai/codex` issues on `bwrap` and `elevated_windows_sandbox` |
| **`~/.codex/config.toml` & `auth.json`** | User config at `$CODEX_HOME/config.toml` (default `~/.codex/config.toml`) and credentials at `$CODEX_HOME/auth.json` or OS keychain. | User-global `config.toml` settings (custom `model`, `approval_policy`, `sandbox_mode`, MCP servers, or custom providers) leak into orchestrated runs unless overridden or suppressed with `--ignore-user-config`. Copying or sharing `auth.json` across isolated `CODEX_HOME` dirs breaks single-use OAuth refresh tokens (`401 Unauthorized`). | `developers.openai.com/codex`; `github.com/openai/codex` issues on `auth.json` and `CODEX_HOME` |
| **`python3` / `ANTIGRAVITY_PYTHON`** | Antigravity `run_workflow` requires Python 3.8+. Antigravity unpacks its own bundled Python interpreter on first workflow run; `ANTIGRAVITY_PYTHON` overrides it with a host interpreter (name on `PATH` or absolute path). | Scripts assuming third-party `pip` packages fail under Antigravity's bundled stdlib-only Python unless every teammate configures `ANTIGRAVITY_PYTHON` to a matching venv. On macOS, Dock-launched Antigravity App may not inherit `ANTIGRAVITY_PYTHON` from `.zshrc`. Local Python modules in the workspace are not importable inside `run_workflow` scripts. | Local `run-workflow/SKILL.md`; `antigravity.google/docs/features.md` |
| **Antigravity `run_workflow` sandboxing & permissions** | Antigravity's OS terminal sandbox (Linux namespaces, macOS `sandbox-exec`, Windows AppContainer) blocks outbound network access and sensitive paths (`~/.ssh`, `.env`, `~/.git-credentials`) by default. `run_workflow` runs its Python script in a separate subprocess; `call_tool()` inside a workflow **cannot** prompt the user (unapproved calls are denied with `ToolError.denied == True`). | Because `codex` needs outbound HTTPS access to OpenAI APIs, invoking `codex` via `run_command` fails inside the default sandbox unless `BypassSandbox: true`, `Auto`/`Turbo` mode, or explicit network/permission grants are configured per machine (`~/.gemini/antigravity-cli/settings.json` or `~/.gemini/config/config.json`). Critically, `run_command` permission rules and hooks do **not** intercept Python `subprocess` calls spawned directly from a `run_workflow` script. | `antigravity.google/docs/sandbox.md`; `antigravity.google/docs/permissions.md`; local `run-workflow/SKILL.md`; `.agents/research/2026-12-27-antigravity-block-codex-dangerous-flags.md` |
| **VS Code / CLI Workspace Trust** | Newly cloned or unfamiliar repositories open in Restricted Mode until explicitly trusted. Antigravity App/VS Code extension shares VS Code Workspace Trust; Antigravity CLI maintains `trustedWorkspaces` in `~/.gemini/antigravity-cli/settings.json`. | In Restricted Mode, repo-committed `.agents/` hooks, skills, plugins, and local MCP servers are blocked silently or gated until the teammate explicitly trusts the workspace. | `antigravity.google/docs/permissions.md`; `antigravity.google/docs/ide/extensions.md`; VS Code Workspace Trust docs |

---

## 2. Antigravity Plugin Installation and Automatic Update Mechanisms

Antigravity supports four distinct first-party distribution and configuration mechanisms. Their discovery rules, update semantics, and trust boundaries differ significantly.

### Comparison Matrix

| Mechanism | Storage / Discovery Path | Auto-Update from External Repo? | Scope | Trust / Re-Prompt Behavior | Primary Sources |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Repo-committed `.agents/plugins/<name>/`** | Discovered automatically by walking up from CWD to repo root (`.agents/`, `.agent/`, `_agents/`, `_agent/`). Requires `plugin.json` at root; `hooks.json` must be directly at plugin root. | **No.** Updates only when the host repo updates (`git pull`, `git submodule update --remote`, or `git subtree pull`). | Workspace-scoped (highest precedence in discovery order). | Gated by Workspace Trust. No global side effects on other repos. | Local `agy-customizations/SKILL.md`; `agy-customizations/docs/plugins.md` |
| **2. `.agents/plugins.json` (`entries` / `inherits`)** | `.agents/plugins.json` (workspace) or `~/.gemini/config/plugins.json` (global). Scans each `entries[].path` one level deep; supports `inherits` chains and literal `include_only` / `exclude`. | **No.** Resolves local filesystem paths only (`/abs`, `~/home`, or workspace-relative). No remote URL fetching. | Workspace or global. Precedence rank 2 (workspace declared) or 5 (global declared). | Inherits local filesystem trust; useful for monorepo shared paths or a team-cloned shared repo (`~/team-plugins`). | Local `agy-customizations/docs/json_configs.md`; `agy-customizations/SKILL.md` |
| **3. `agy plugin install` / Marketplace / Git URL** | Installs into `~/.gemini/config/plugins/<dir>/` (machine-global). Official catalogs: `antigravity-plugins-official` and `antigravity-plugins-partners`. `agy plugin validate` also accepts `.zip` URLs, GitHub URLs, and `marketplace.json`. | **Official Marketplace: Yes** (automatic version checking and App/CLI cross-surface sync). **Git URL / local dir: No** (`agy` `1.6.4` has no `agy plugin update` subcommand; users must re-run `agy plugin install` or pull and reinstall). | Global (active across all workspaces unless disabled in `config.json` or scoped inside hooks). | Marketplace upgrades re-prompt for review **only** if `hooks.json`, MCP `variables`/args, or sidecar permissions/args changed. | Local `agy plugin --help` (`agy` `1.6.4`); `agy plugin validate --help`; local `plugin/SKILL.md`; `antigravity.google/docs/plugins.md` |
| **4. Antigravity Sidecars + `${PLUGIN_ROOT}` / `${PLUGIN_DATA}`** | Global: `~/.gemini/config/sidecars/<id>/sidecar.json`. Plugin-bundled: `<plugin>/sidecars/<id>/sidecar.json`. Runtime data: `~/.gemini/antigravity/sidecar_data/<id>/`. | Follows whichever plugin distribution mechanism ships the sidecar (Marketplace auto-sync vs VCS pull). | Global or tied to plugin lifecycle. | Plugins with sidecars declaring `arguments` or `agent_permissions` start **disabled** until the user completes the UI review walkthrough; permission changes re-trigger review. | `antigravity.google/docs/sidecars.md`; local `plugin/SKILL.md` (Step 4) |

### Key Primary-Source Details

1. **Repo-committed `.agents/plugins/<name>/` vs submodules/subtrees:**
   - Antigravity walks up from CWD to the `.git` root and loads plugins from `.agents/plugins/<name>/` with highest priority (`agy-customizations/SKILL.md`).
   - Because Antigravity does not fetch remote Git URLs referenced in `plugin.json`'s `repository` field (that field is metadata only; `plugin/SKILL.md` Step 3), external updates require either:
     - **Git submodule** (`.agents/plugins/<name>` pinned to an exact commit SHA; teammates update via `git submodule update --init --recursive` or `--remote`), or
     - **Git subtree / vendored copy** (zero extra `git` flags for teammates on `git clone` and `git pull`, at the cost of maintainer subtree pulls).
   - **Critical manifest rule:** Native plugins discovered from `.agents/plugins/` or `plugins.json` do **not** run extension staging; `hooks.json` **must** live at `<plugin_dir>/hooks.json` (not `hooks/hooks.json`), and unknown top-level fields in `plugin.json` are silently discarded (`agy-customizations/docs/plugins.md`; `plugin/SKILL.md`).

2. **`agy plugin` CLI surface (`agy` `1.6.4`):**
   - Verified directly via `agy plugin --help`:
     `list`, `import`, `install <target>`, `uninstall`, `enable`, `disable`, `validate`.
   - There is **no `update` subcommand** in `agy` `1.6.4`.
   - `agy plugin validate --help` confirms first-party support for validating a directory, `.zip` file/URL, `github.com/<owner>/<repo>/tree/<branch>/<path>` URL, or `marketplace.json` catalog file/URL.
   - Private team marketplaces can organize plugins with a `marketplace.json` descriptor and validate them in CI with `agy plugin validate --strict marketplace.json`, but built-in one-click auto-updates and cross-surface sync are documented for the Antigravity Marketplace (`antigravity-plugins-official` and `antigravity-plugins-partners`), not arbitrary unauthenticated or private Git URLs.

3. **`${PLUGIN_ROOT}` and `${PLUGIN_DATA}` portability variables:**
   - `${PLUGIN_ROOT}` expands to the absolute path of the read-only plugin directory (`~/.gemini/config/plugins/<name>` or workspace plugin path) in `mcp_config.json` (`args`, `cwd`, `env`) and sidecar configs, and is exported as `PLUGIN_ROOT` to plugin MCP servers and hooks (`antigravity.google/docs/plugins.md`).
   - `${PLUGIN_DATA}` expands to a persistent, writable per-plugin state directory outside the workspace (`~/.gemini/config/plugin_data/<name>`) and is exported as `PLUGIN_DATA` (`antigravity.google/docs/plugins.md`).
   - These two variables eliminate hardcoded host paths inside plugin configs and keep caches/state out of the user's Git working tree.

---

## 3. Achieving Docker-Image-Like Isolation: Tier A vs Tier B vs Tier C

Can we make a Codex-orchestrating Antigravity plugin immune to host environment drift? Below is a concrete trade-off comparison of the three tiers.

### Tier A: Hermetic Host Execution

**Design:**
- Distribute the plugin via repo-committed `.agents/plugins/<name>/` (or git subtree) so all teammates stay synchronized via `git pull` with zero global side effects.
- Write all orchestration and `run_workflow` scripts using **Python 3.8+ standard library only** (zero third-party `pip` dependencies), so they execute identically on Antigravity's bundled Python runtime without requiring `ANTIGRAVITY_PYTHON`.
- Run a fast **preflight doctor script** before invoking Codex that checks:
  - `codex --version` against a pinned minimum/exact semver range (e.g., `>=0.180.0`),
  - Linux `/usr/bin/bwrap` + userns availability (or macOS `sandbox-exec` / Windows sandbox config),
  - valid authentication (`codex login status` or `CODEX_API_KEY` / `OPENAI_API_KEY` presence).
- Invoke `codex exec` with **`--ignore-user-config --ignore-rules`** (introduced in `openai/codex` commit `0af962c`) plus explicit flags (`--sandbox workspace-write`, `--model ...`, `--effort ...`) so local `~/.codex/config.toml` and `.rules` files cannot alter execution behavior.
- Bundle a root `hooks.json` `PreToolUse` guard (blocking dangerous sandbox-bypass flags) if enforcing policy.

**Trade-offs:**
- **Pros:** Zero container overhead; works identically with ChatGPT OAuth `auth.json` (token refresh works natively on host); full access to host build/test toolchains for Phase 3 verification; works out-of-the-box with Antigravity `run_workflow`.
- **Cons:** Not truly hermetic across OSes (Linux vs macOS vs Windows sandbox differences remain); teammates must still install and upgrade `codex` on the host; host build toolchains (Node/Go/Rust/Python versions) can still drift between machines.
- **Downstream costs:** Low operational overhead; occasional support burden when teammates fall behind on `codex` upgrades or hit macOS Dock `PATH` issues.

---

### Tier B: Containerized `codex exec` vs Dev Containers (`devcontainer.json`)

Tier B splits into two fundamentally different container patterns with very different trade-offs:

#### Tier B1: Per-Invocation Containerized `codex exec` (Docker / Podman wrapper)
A plugin script or `run_workflow` spawns a version-pinned OCI image (e.g., `ghcr.io/org/codex-runner:0.180.0@sha256:...`) containing exact `@openai/codex@0.180.0`, `python3`, and optional toolchains, mounting only the workspace (`-v "$PWD:/workspace"`) and minimal auth.

#### Tier B2: Full Dev Container (`devcontainer.json`)
Teammates open the repo in VS Code / Antigravity IDE inside a version-pinned Dev Container that contains the project's full build/test toolchain **plus** pinned `@openai/codex@0.180.0` and `python3`. Antigravity's extension, `run_workflow`, and `codex exec` all run inside the same container environment.

#### Concrete Trade-Off Analysis (Tier B1 vs Tier B2)

| Dimension | Tier B1: Containerized `codex exec` (`docker run ...`) | Tier B2: Dev Container (`devcontainer.json`) |
| :--- | :--- | :--- |
| **Auth: `auth.json` OAuth refresh vs `OPENAI_API_KEY` / `CODEX_API_KEY`** | **High friction with OAuth `auth.json`.** (1) Mounting `auth.json` `:ro` fails when OAuth access tokens expire and need refresh. (2) Copying `auth.json` into the container breaks either the host or container with `401 Unauthorized` because OAuth refresh tokens are single-use. (3) Bind-mounting a single `auth.json` file `:rw` hits Docker atomic-rename `EBUSY` (`Resource busy`) errors on token refresh. (4) Mounting all of `~/.codex` `:rw` leaks host `config.toml` and risks SQLite/daemon lock contention (`openai/codex` issues). **Practical requirement:** Use stateless `CODEX_API_KEY` / `OPENAI_API_KEY` env injection (API billing, not ChatGPT subscription OAuth). | **Medium-low friction.** Users either run `codex login` once inside a persistent container volume (`~/.codex` volume mount, dedicated to the Dev Container so it does not contend with the host) or inject `CODEX_API_KEY` / `OPENAI_API_KEY` via `remoteEnv` / Codespaces secrets. |
| **Linux `bwrap` inside Docker** | Unprivileged Docker containers typically block unprivileged user namespaces (`bwrap: No permissions to create a new namespace`). You must either grant container capabilities/unconfined seccomp or treat the ephemeral container itself as the outer sandbox and pass `--dangerously-bypass-approvals-and-sandbox` (which OpenAI docs allow **only** inside hardened ephemeral containers/micro-VMs, and which conflicts with any repo `PreToolUse` hook blocking `--yolo` / bypass flags unless scoped carefully). | Same `bwrap` constraint inside standard Dev Containers unless `runArgs` enables userns or the team configures `.codex/config.toml` accordingly inside the container. |
| **Phase 3 build/test environment parity** | **Poor unless you duplicate the full project image.** A thin `codex`-only image lacks project compilers, SDKs, databases, and caches, so `codex exec` cannot run `npm test`, `go test`, `pytest`, or `cargo test` inside the container. Baking the full project toolchain into the `codex` runner image duplicates CI/devcontainer maintenance and slows pulls. | **Excellent.** The Dev Container *is* the project's build/test environment, so `codex exec` and human developers run tests against the exact same compilers, libraries, and services. |
| **Antigravity `run_workflow` invocation** | **High friction.** `run_workflow` cannot prompt for approvals in `call_tool`, and Antigravity's terminal sandbox blocks Docker socket access and outbound network by default. Running `docker run` from `run_workflow` requires unsandboxed host execution (`BypassSandbox: true` / host Docker socket access), plus Docker Desktop / Podman installed and running on every teammate's laptop (including macOS/Windows VM overhead and Docker Desktop licensing). | **Clean.** Once VS Code is attached to the Dev Container, Antigravity's agent, `run_workflow`, and `codex` execute inside the container with zero Docker-in-Docker or socket-mounting gymnastics. |

---

### Tier C: Antigravity Sidecars or Bundled Runtime Inside a Plugin

**Question:** Can an Antigravity plugin ship a container or pinned binary inside itself to achieve Docker-like isolation?

**Primary-source answer: No native container runtime; limited host-only binary bundling.**

1. **No OCI container runtime in Antigravity plugins:**
   - An Antigravity plugin is a static directory containing `plugin.json`, `skills/`, `agents/`, `rules/`, `hooks.json`, `mcp_config.json`, and `sidecars/<name>/sidecar.json` (`agy-customizations/docs/plugins.md`; `antigravity.google/docs/sidecars.md`). Antigravity does not ship or manage an embedded OCI/container engine for plugins.
2. **Sidecars (`sidecars/<name>/sidecar.json`) are for background daemons, not ephemeral sandboxes:**
   - Sidecars run long-lived, scheduled, or event-driven host processes (`command`, `args`, `restart_policy`) managed by the Antigravity App under **Automations**, communicating with conversations via `agentapi` (`antigravity.google/docs/sidecars.md`).
   - Any plugin sidecar declaring user `arguments` or `agent_permissions` (`workspace_uris`, `access_grants`) ships **disabled** until the teammate manually completes the UI permissions review walkthrough (`plugin/SKILL.md` Step 4; `antigravity.google/docs/sidecars.md`).
   - While a sidecar or `mcp_config.json` stdio server *could* set `"command": "docker"` and `"args": ["run", ...]` (using `${PLUGIN_ROOT}` and `${PLUGIN_DATA}`), this still requires Docker/Podman pre-installed on the host and inherits all Tier B1 trade-offs (auth refresh, toolchain parity, Docker Desktop licensing).
3. **Bundling pinned binaries in `${PLUGIN_ROOT}` or bootstrapping into `${PLUGIN_DATA}`:**
   - A plugin *can* include a thin launcher script in `${PLUGIN_ROOT}/scripts/` that downloads/verifies a checksum-pinned `@openai/codex` binary into `${PLUGIN_DATA}/bin/codex-<version>` on first run, avoiding global `codex` version drift.
   - **Trade-offs:** Still executes on the host OS (no filesystem/toolchain isolation), requires maintaining a multi-platform binary matrix (`linux-x64`, `linux-arm64`, `darwin-arm64`, `win32-x64`), triggers macOS Gatekeeper / notarization warnings for unsigned binaries, and requires outbound network on first bootstrap (blocked inside Antigravity's default terminal sandbox).

---

## 4. Decision Matrix and Recommendation

| Goal | Best Tier | Why |
| :--- | :--- | :--- |
| **Fast team adoption, ChatGPT OAuth login (`auth.json`), zero Docker requirement** | **Tier A** (Repo `.agents/plugins/<name>/` + stdlib-only Python + preflight doctor + `--ignore-user-config --ignore-rules`) | Eliminates config/rule drift and Python dependency drift with zero container overhead; keeps native OAuth token refresh and host build toolchains working. |
| **Strict Phase 3 build/test parity across Linux/macOS/Windows** | **Tier A + Tier B2 (Dev Container)** | Repo `.agents/plugins/<name>/` delivers the skill/hooks via `git pull`, while `devcontainer.json` pins `codex`, `python3`, `bwrap`, and all project compilers/services in one shared image. |
| **Stateless CI / headless API-key execution with strict host isolation** | **Tier B1** (Pinned OCI image + `CODEX_API_KEY` + ephemeral container boundary) | Avoids OAuth `auth.json` rotation bugs by using `CODEX_API_KEY`, and isolates execution completely in CI or hardened runner hosts. |
| **Eliminating global `codex` version drift without Docker** | **Tier A + `${PLUGIN_DATA}` version-pinned bootstrapper** | Keeps a checksum-verified `codex` binary in `${PLUGIN_DATA}` while preserving host OAuth and toolchains, at the cost of OS/arch matrix handling. |

---

## 5. Primary Sources Consulted

- **Local Antigravity Built-in Documentation (checked 2026-12-27):**
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/SKILL.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/plugins.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/json_configs.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/agy-customizations/docs/skills.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/plugin/SKILL.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/run-workflow/SKILL.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/antigravity_guide/SKILL.md`
  - `/home/silverbullet069/.gemini/antigravity/builtin/skills/antigravity_guide/references/cli.md`
- **Local CLI Introspection (checked 2026-12-27):**
  - `agy --version` (`1.6.4`)
  - `agy --help`, `agy plugin --help`, `agy plugin validate --help`
- **Live Official Google Antigravity Docs (`antigravity.google`):**
  - `https://antigravity.google/docs/plugins.md`
  - `https://antigravity.google/docs/sidecars.md`
  - `https://antigravity.google/docs/sandbox.md`
  - `https://antigravity.google/docs/permissions.md`
  - `https://antigravity.google/docs/features.md`
  - `https://antigravity.google/docs/ide/extensions.md`
- **Live Official OpenAI Codex CLI Docs & Repository (`developers.openai.com` / `github.com/openai/codex`):**
  - `https://github.com/openai/codex/releases` (latest version `0.180.0`, released 2026-12-23)
  - `https://github.com/openai/codex` (commit `0af962c` introducing `--ignore-user-config` and `--ignore-rules`; issues covering `auth.json` single-use refresh tokens, single-file Docker bind-mount `EBUSY`, `CODEX_HOME` contention, `/usr/bin/bwrap` and unprivileged userns inside containers)
  - `https://developers.openai.com/codex` (installation, `config.toml`, OS sandboxing, Windows `elevated_windows_sandbox`, `CODEX_API_KEY` / `OPENAI_API_KEY` non-interactive `codex exec`)
