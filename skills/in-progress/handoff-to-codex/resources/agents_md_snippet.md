## Codex handoff

- Once `/grill-me` reaches shared understanding, save a Markdown implementation plan on disk before concluding. Record final decisions, rejected alternatives and rationale, non-goals, and acceptance criteria.
- Treat `.agents/handoff-to-codex.json` as the authoritative, version-controlled source of `verify_commands` for this repository; do not duplicate raw verification commands in `AGENTS.md`.
- Never invoke Codex with `--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `--dangerously-bypass-hook-trust`, `--sandbox danger-full-access`, `-s danger-full-access`, `-p`, `--profile`, `--add-dir /`, or `-c` or `--config` overrides for `sandbox_mode` or `approval_policy`. This includes attached and quoted forms.
