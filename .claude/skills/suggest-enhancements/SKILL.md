---
name: suggest-enhancements
description: Use when asked what to build or improve next, or at the end of a milestone. Reads docs/ROADMAP.md and docs/DECISIONS.md, the code and the data-health result, ranks ideas by impact, effort and risk across data, quant, UI, infrastructure and learning, checks them against the locked decisions, and files approved ones as enhancement issues. Never implements anything.
---

# Suggesting enhancements

Ideas only: this skill never changes code, data or settings.

## Steps

1. Read `docs/ROADMAP.md` (status, roadmap, risks), `docs/DECISIONS.md` (decisions), the "Rules
   that must not change" in `CLAUDE.md`, and the open issues: `gh issue list --state open`.
2. Look at the evidence: `python run_pipeline.py --data-health` (read-only), test coverage
   (`MYSQL_HOST=127.0.0.1 MYSQL_PORT=1 pytest -q`), and the code areas the roadmap names.
3. Collect ideas in five areas: data, quant (strategies and backtests), UI, infrastructure,
   learning (what would teach the maintainer the most).
4. Check each idea against the locked rules and the decisions. An idea that contradicts one is
   dropped, or kept only as "needs a decision" with the rule named.
5. Rank them in one table:

   | Idea | Area | Impact (1-5) | Effort (S/M/L) | Risk | Conflicts with | Why now |
   |---|---|---|---|---|---|---|

6. Give your own pick of the top three in two sentences each, and the risks the maintainer did
   not ask about.
7. Ask which ideas to file. File only those, one issue each with the label `enhancement` (skill
   `github-issue`).

## Never

- Never implement an idea without the maintainer's OK in chat.
- Never re-open a locked decision silently; name it.
