# In Progress

Beta. These skills are public on purpose: try them and tell me what breaks. They're excluded from the plugin and the top-level README until they graduate to a stable bucket, they get no docs pages, and they can change or disappear without warning.

The plugin won't give you these. Install one directly:

```bash
npx skills@latest add mattpocock/skills --skill=<name>
```

- **[loop-me](./loop-me/SKILL.md)**: Grill yourself into implementable workflow specs over multiple sessions, using the current directory as a stateful workspace. User-invoked.
- **[writing-beats](./writing-beats/SKILL.md)**: Shape an article as a journey of beats, choose-your-own-adventure style. Pick a starting beat, write only that beat, then pivot to the next, until the article reaches a natural end.
- **[writing-fragments](./writing-fragments/SKILL.md)**: Grilling session that mines you for fragments (heterogeneous nuggets of writing) and appends them to a single document as raw material for a future article.
- **[writing-shape](./writing-shape/SKILL.md)**: Take a markdown file of raw material and shape it into an article paragraph by paragraph, arguing format choices at each step.
- **[claude-handoff](./claude-handoff/SKILL.md)**: Hand the current conversation off to a fresh background agent that picks up the work immediately, seeded with a handoff summary via `claude --bg`. User-invoked.
- **[setup-ts-deep-modules](./setup-ts-deep-modules/SKILL.md)**: Wire dependency-cruiser into a TypeScript repo so each package is a deep module: implementation hidden in subfolders, reachable only through its entry-point files, tests exercising it through those. User-invoked.
- **[software-factory](./software-factory/SKILL.md)**: Shared language for designing a software factory: the tasks it runs and the services it plugs into. Call it alongside a grilling session. User-invoked.
- **[chief-of-staff](./chief-of-staff/SKILL.md)**: Delegate the work to fresh subagents and remember what it taught you in a dated wiki, so the next session picks up the thread. User-invoked.
- **[perfect-docs](./perfect-docs/SKILL.md)**: The target state for a library's docs site: quick starts, Learn, Guides and Reference, one home per fact, concepts in learning-graph order, every code example checked against the source, every export covered, rigorous cross-links and redirects.
- **[nfrs-23](./nfrs-23/SKILL.md)**: Score 23 Non-Functional Requirements.
- **[implement-no-test](./implement-no-test/SKILL.md)**: Implement code step by step without automated tests. The user tests manually.
- **[review](./review/SKILL.md)**: Zero-shot "kitchen-sink" prompt for code review.
- **[plain-english](./plain-english/SKILL.md)**: Same as ELI5, but zero-shot the phrase "plain English".
- **[architect](./architect/SKILL.md)**: Author or review designs against a Software Architecture Decision Rubric. User-invoked.
- **[ask](./ask/SKILL.md)**: Read-only mode. No file changes or write commands. User-invoked.
- **[eli5](./eli5/SKILL.md)**: Explain like I'm five. User-invoked.
- **[new-grilling](./new-grilling/SKILL.md)**: Stress-test a plan, decision, or idea through structured, relentless interrogation before execution. User-invoked.
- **[proof-read](./proof-read/SKILL.md)**: Proofread posts, articles, or documentation before publication. Checks spelling, grammar, logic, and link validity. User-invoked.
- **[read-paper](./read-paper/SKILL.md)**: Structured four-question framework for analyzing a research paper and its codebase.
