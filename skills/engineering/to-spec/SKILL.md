---
name: to-spec
description: "Turn the current conversation into a spec and publish it to the project issue tracker: no interview, just synthesis of what you've already discussed."
disable-model-invocation: true
---

This skill takes the current conversation context and codebase understanding and produces a spec. Do NOT interview the user; just synthesize what you already know.

The issue tracker and triage label vocabulary should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

## Process

1. Read the chat, `GLOSSARY.md`, `docs/adr/`, and any plan or notes. Then check the code and config. Sort each part of the feature into three groups: already works, exists but is stubbed, mocked, or misconfigured, and new.

2. Sketch out the seams at which you're going to test the feature. Existing seams should be preferred to new ones. Use the highest seam possible. If new seams are needed, propose them at the highest point you can. Prefer one seam; if different parts must run in different test environments (for example, unit tests vs. a live environment), state what runs where.

Check with the user that these seams match their expectations.

3. Write the spec using the template below, then publish it to the project issue tracker. Apply the `ready-for-agent` triage label - no need for additional triage.

Before publishing, check that nothing decided in chat is lost. `GLOSSARY.md` only defines terms and ADRs only explain *why*. So every concrete rule, limit, default, and edge case from the chat goes into the spec, unless a repo file already holds it. In that case, link the file.

<spec-template>

## Problem Statement

The problem that the user is facing, from the user's perspective.

## Solution

The solution to the problem, from the user's perspective.

## User Stories

A LONG, numbered list of user stories. Each user story should be in the format of:

1. As an <actor>, I want a <feature>, so that <benefit>

<user-story-example>
1. As a mobile bank customer, I want to see balance on my accounts, so that I can make better informed decisions about my spending
</user-story-example>

This list of user stories should be extremely extensive and cover all aspects of the feature.

## Implementation Decisions

A list of implementation decisions that were made. This can include:

- The modules that will be built/modified
- The interfaces of those modules that will be modified
- Technical clarifications from the developer
- Architectural decisions
- Schema changes
- API contracts
- Specific interactions
- Concrete rules, limits, defaults, and links to relevant ADRs or repo docs
- Known gaps in current code or config

Describe *new* code by behavior and module interface, not file paths for files that don't exist yet. You *can* link existing docs/ADRs and name existing files or configs when pointing out reusable code or unfinished stubs.

Exception: if a prototype produced a snippet that encodes a decision more precisely than prose can (state machine, reducer, schema, type shape), inline it within the relevant decision and note briefly that it came from a prototype. Trim to the decision-rich parts, not a working demo, just the important bits.

## Testing Decisions

A list of testing decisions that were made. Include:

- A description of what makes a good test (only test external behavior, not implementation details)
- Which modules and test environments will be used (if more than one environment exists, state what runs where)
- Prior art for the tests (noting any fake or mock helpers that must not be mistaken for real end-to-end tests)

## Out of Scope

A description of the things that are out of scope for this spec.

## Further Notes

Any further notes about the feature.

</spec-template>
