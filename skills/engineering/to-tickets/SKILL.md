---
name: to-tickets
description: Break a plan, spec, or the current conversation into a set of tracer-bullet tickets, each declaring its blocking edges, published to the configured tracker (edges as text in one file per ticket locally, or native blocking links on a real tracker).
disable-model-invocation: true
---

# To Tickets

Break a plan, spec, or conversation into a set of **tickets**: tracer-bullet vertical slices, each declaring the tickets that **block** it.

The issue tracker and triage label vocabulary should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

## Process

### 1. Gather context

Work from whatever is already in the conversation context. If the user passes a reference (a spec path, an issue number or URL) as an argument, fetch it and read its full body and comments. Also read `GLOSSARY.md`, relevant `docs/adr/` files, and any repo docs linked by the spec.

### 2. Check the codebase

Unless the repo is empty, check the code before slicing:
- Note existing code to reuse, user stories that already work, and **traps** in current code (stubs, hardcoded placeholders, wrong config values, fake test helpers that look real, or background jobs).

Use `GLOSSARY.md` terms, respect ADRs, and look for opportunities to prefactor ("make the change easy, then make the easy change").

### 3. Draft vertical slices

Break the work into **tracer bullet** tickets.

<vertical-slice-rules>

- Each slice cuts a narrow but COMPLETE path through every layer (schema, API, UI, tests): vertical, NOT a horizontal slice of one layer
- A completed slice is demoable or verifiable on its own
- Each slice is sized to fit in a single fresh context window
- Any prefactoring should be done first

</vertical-slice-rules>

Give each ticket its **blocking edges**: the other tickets that must complete before it can start. A ticket is blocked when it needs another ticket's:

- code, schema, or prefactoring,
- environment, tooling, or safety setup,
- check that must pass before this ticket's results can be trusted, or
- output data or decision.

A ticket with no blockers can start immediately.

**Wide refactors are the exception to vertical slicing.** A **wide refactor** is one mechanical change (rename a column, retype a shared symbol) whose **blast radius** fans across the whole codebase, so a single edit breaks thousands of call sites at once and no vertical slice can land green. Don't force it into a tracer bullet; sequence it as **expand–contract**. First expand: add the new form beside the old so nothing breaks. Then migrate the call sites over in batches sized by blast radius (per package, per directory), each batch its own ticket blocked by the expand, keeping CI green batch to batch because the old form still exists. Finally contract: delete the old form once no caller remains, in a ticket blocked by every migrate batch. When even the batches can't stay green alone, keep the sequence but let them share an integration branch that all block a final integrate-and-verify ticket; green is promised only there.

**Before Step 4, check:**

- Every in-scope user story and test requirement in the spec is covered by a ticket's `Satisfies`, or is listed as already working.
- `Target` is set when the spec uses more than one test environment.
- `Known state` is set when existing code has reusable parts, stubs, or misleading helpers or config.

### 4. Quiz the user

Present the proposed breakdown as a numbered list. For each ticket, show:

- **Title**: short descriptive name
- **Blocked by**: which other tickets (if any) must complete first
- **Satisfies** (and **Target** if several environments): which spec stories it covers, and where it is tested
- **What it delivers**: the end-to-end behaviour this ticket makes work

Also list any user stories that already work and need no ticket.

Ask the user:

- Does the granularity feel right? (too coarse / too fine)
- Are the blocking edges and test targets right?
- Should any tickets be merged or split further?

Iterate until the user approves the breakdown.

### 5. Publish the tickets to the configured tracker

Publish the approved tickets. **How** depends on the tracker `/setup-matt-pocock-skills` configured; the tickets are the same either way, only the shape of the blocking edges changes:

- **Local files** → write one file per ticket under `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01` in dependency order (blockers first). Each file's "Blocked by" lists the numbers/titles it depends on. Use the per-ticket file template below: one ticket per file, never a single combined file.
- **A real issue tracker (GitHub, Linear, …)** → publish one issue per ticket in dependency order (blockers first) so each ticket's blocking edges can reference real identifiers. Use the platform's native blocking relationship where it has one; otherwise set each ticket's "Blocked by" to the blocking issues. If the source was an existing issue, make each ticket its sub-issue (tracker doc's operation). Apply the `ready-for-agent` triage label unless instructed otherwise; the tickets are agent-grabbable by construction.

Work the **frontier**: any ticket whose blockers are all done. For a purely linear chain that means top to bottom.

Do NOT close or modify any parent issue.

<local-ticket-template>

# <NN>: <Ticket title>

**What to build:** the end-to-end behaviour this ticket makes work, from the user's perspective, not a layer-by-layer implementation list.

**Blocked by:** the numbers/titles of the tickets that gate this one, or "None (can start immediately)".

**Status:** ready-for-agent

**Target:** *(only when the spec uses several test environments)* where this ticket is tested.

**Satisfies:** the spec user stories or checks this ticket covers.

**References:** links to the parent spec, the ADRs it relies on, and any repo docs the spec links to.

**Known state:** *(only when existing code could help or mislead)* code to reuse, stubs, wrong config values, fake helpers not to rely on, or background jobs.

- [ ] Acceptance criterion 1
- [ ] Acceptance criterion 2

</local-ticket-template>

<issue-template>

## References

Parent spec or issue, the ADRs it relies on, and any repo docs the spec links to.

## Satisfies

The spec user stories or checks this ticket covers (plus **Target** when the spec uses several test environments).

## What to build

The end-to-end behaviour this ticket makes work, from the user's perspective, not layer-by-layer implementation.

## Known state (when needed)

Code to reuse, stubs, wrong config values, fake helpers not to rely on, or background jobs.

## Acceptance criteria

- [ ] Criterion 1
- [ ] Criterion 2

## Blocked by

- A reference to each blocking ticket, or "None (can start immediately)". Omit this section when blockers were set as native edges.

</issue-template>

Describe new work by what it does, not by file paths for files that don't exist yet. Do link specs, ADRs, and docs in `References`, and name existing files or config in `Known state`. Exception: if a prototype produced a snippet that encodes a decision more precisely than prose can (state machine, reducer, schema, type shape), inline it and note briefly that it came from a prototype. Trim to the decision-rich parts, not a working demo, just the important bits.
