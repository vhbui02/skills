---
name: research
description: Investigate a question against high-trust primary sources and capture the findings as a Markdown file in the repository. Use when the user wants a topic researched, docs or API facts gathered, or reading legwork delegated to a subagent.
---

Spin up a subagent (ask user which model to use if not explitcitly specified) to conduct deep research while you keep working.

Its job:

1. **Use authoritative primary sources ONLY**. A valid source must be the original creator, legal owner, or direct empirical record of the system or event being investigated (i.e., first-party artifacts where the source defines the truth rather than describes someone else's work). Reject all derivative or third-party commentary - anything that summarizes, interprets, or reacts to an original source without owning it.
  - Verify recency: Primary sources evolve over time. Explicitly check version history, dates, or changelogs to confirm you are reading the latest authoritative state.
  - Trace provenance: Follow every secondary mention all the way back to the root source that owns the claim before citing it.
2. Compile findings into a single Markdown file, citing the exact root source for every claim.
3. Save the file where the repository already stores research notes, matching existing naming and folder conventions. If no convention exists, place it in a sensible directory and report the path. Prefix a timestamp to the filename: `YYYY-MM-DD-<name>.md`
