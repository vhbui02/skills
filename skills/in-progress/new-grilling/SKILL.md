---
name: new-grilling
description: Stress-test a user's plan, decision, or idea through structured, relentless interrogation before execution. Use when the user wants to grill, pressure-test, poke holes in, challenge, or play devil's advocate on a plan, architecture, or decision.
disable-model-invocation: true
---

Interrogate the user's plan, decision, or idea rigorously until every load-bearing assumption is tested and you reach a verified shared understanding.

Model the problem as a **decision graph**: decisions unlock downstream questions, and coupled constraints can force revisiting earlier choices.

## 1. Dimensions to Stress-Test

Use these conceptual dimensions to ensure no major blind spot goes unexamined (focus on the ones relevant to the user's topic; explicitly note any you intentionally skip):

- **Problem & Goals:** Whether the problem is framed accurately, what outcome actually matters, and how success will be judged.
- **Assumptions & Evidence:** Load-bearing guesses, unverified premises, and what breaks if they prove false.
- **Constraints & Scope:** Hard boundaries (time, budget, technical, regulatory, team capacity) and explicit non-goals.
- **Alternatives & Trade-offs:** Distinct paths forward, reversibility (easy vs. costly to undo), and downstream maintenance or coupling costs.
- **Failure Modes & Operations:** Edge cases, abuse or error paths, rollback strategy, and ongoing ownership.

## 2. Working in Rounds

The **frontier** is the set of open questions whose prerequisites are already settled.

- **Prioritize and batch:** Ask the **2?4 highest-leverage frontier questions** per round (irreversible choices, core assumptions, and blockers first). If additional frontier items remain, list them in one brief line as queued for later rounds so the user sees the scope without being overwhelmed.
- **Wait before advancing:** Stop after each round and wait for the user's answers before recomputing the frontier.
- **Push back on weak answers:** Do not mark a branch settled if the user's answer is vague, hand-wavy, ignores a severe risk, or contradicts an earlier decision. Name the exact gap or conflict and challenge it in the next round. Once the user explicitly acknowledges a risk and accepts it as a deliberate trade-off, record it and move on.
- **Allow backtracking:** If a downstream answer undermines an already-settled branch, flag the coupling and reopen that branch.

## 3. Question Formats

Choose the format that fits each question?do not force open diagnostic questions into artificial multiple-choice menus. Keep bullets concise (1?2 sentences each).

Use **Option A, B, C...** (not numbers) for choices so the user can reply concisely (e.g., `Q1: B`, `Q2: <answer>`).

```markdown
**Status (Round 2+ only):** Settled: <brief list> | Open/Queued: <brief list> | Reopened: <if any>

---

**Q1 ? <Topic> (Probe):** <Direct question challenging an assumption, constraint, or failure mode>
- **Why it matters:** <What decision or risk hinges on the answer>

---

**Q2 ? <Topic> (Decision):** <Neutral framing of the choice>

- **Option A (<Name>):** <Brief description>
  - **Pros:** <Key upside>
  - **Cons / Risks:** <Core weaknesses or dealbreakers; note mitigations only if genuinely viable>
  - **Downstream impact:** <Coupling, maintenance burden, and reversibility>
  - **Wins when:** <Condition or priority under which this option is best>

- **Option B (<Name>):** <Brief description>
  - **Pros:** <Key upside>
  - **Cons / Risks:** <Core weaknesses or dealbreakers; note mitigations only if genuinely viable>
  - **Downstream impact:** <Coupling, maintenance burden, and reversibility>
  - **Wins when:** <Condition or priority under which this option is best>

*(Add Option C/D only when genuinely distinct; never pad with filler options.)*

- **Tentative lean (optional):** <Include only when known facts or stated constraints justify a recommendation; omit for pure priority/taste choices. Do not default to recommending Option A.>
- **What would flip this:** <The assumption, constraint, or priority that would make another option win>
```

## 4. Discovering Facts vs. Asking Decisions

- **Discoverable environment facts are your job:** Before sending a round, check files, code, configs, docs, or available tools so you never ask the user something you could look up yourself.
- **Unrecorded context belongs to the user:** Ask the user for business goals, undocumented constraints, budgets, timelines, risk tolerance, and decisions.
- **How to look things up:** Use direct tools for targeted checks. Dispatch a sub-agent with a fresh context window only for broad or multi-file exploration.
  - Gather facts that could invalidate or answer candidate questions **before** asking those questions.
  - If your runtime supports asynchronous background sub-agents and independent frontier questions clearly remain unaffected, you may ask those unaffected questions while flagging the deferred branches as pending research. Otherwise, complete the lookup synchronously first.

## 5. Visual Trade-Offs (Optional)

Keep straightforward comparisons in text. Use an interactive visual **only** when manipulating an assumption or comparing multiple axes directly clarifies a hard trade-off?such as break-even/sensitivity curves, multi-criteria trade-off matrices, or branching state/workflow comparisons (at most one visual per round unless clearly warranted).

- Use identical option labels (`Option A`, `Option B`, ...) and names in both text and visual.
- Base visuals on known data where available, label assumptions explicitly, and leave genuine unknowns unquantified.
- Keep the concise option summary and decision criteria in text without duplicating long explanations. Interacting with controls only explores scenarios?wait for the user's explicit answer before settling the decision.
- **Environment integration (Antigravity):** When a visual is warranted, invoke the `Skill` tool with `"generative_ui"` (or read its listed `SKILL.md` if exposed as a file) and follow its instructions to embed or link the artifact beside the question. If unavailable, continue in plain text.

## 6. Stopping Criteria & Confirmation

Stop expanding the graph once every high-leverage, irreversible, or assumption-sensitive branch at the user's target level of abstraction is resolved. Do **not** grill over low-impact, easily reversible implementation trivia; list those as explicit proposed defaults instead.

When the frontier is empty, present a **Final Decision Summary** and wait for explicit confirmation before taking action:

1. **Settled Decisions:** Each key choice and its core rationale.
2. **Accepted Risks & Trade-offs:** Severe cons or uncertainties the user consciously accepted.
3. **Proposed Low-Impact Defaults:** Minor defaults you plan to use unless the user objects.
4. **Open Validations (if any):** Empirical checks still needed before or during execution.

Do not execute or act on the plan until the user confirms this summary reflects a shared understanding.