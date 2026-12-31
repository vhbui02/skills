---
name: read-paper
description: Questions to answer when reading a research paper. Use when the user wants to read a research paper.
---

Spawn a subagent (ask user which model to use if not explitcitly specified) to analyze the target paper. If the authors release an official open-source repository, pull alongside the text via running `git clone --depth=1 ...` under `/tmp` directory. Ground every major claim by pointing to its exact location in the paper or codebase.

Answer FOUR key questions:

1. What did the authors try to accomplish? Explain the core gap or objective driving the work and why existing approaches were insufficient.
2. What were the key elements of the approach? Explain how the core contribution works, separating what is genuinely new from standard prior practice, and state where the approach breaks down or remains limited.
3. What can we apply to our own work? Evaluate the findings against our current repository or stated goal - highlighting either actionable ideas worth adopting, dead ends worth avoiding, or stating plainly that nothing transfers.
4. What other references are worth following? Highlight 3-5 high-value citations from the paper and state why each is worth reading next.
