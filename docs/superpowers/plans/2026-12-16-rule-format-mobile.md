# Rule line format and phone layout (follow-up to plan 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development.

**Goal:** (1) Show every rule operand as "day, then what": `Daily Close  Greater than  Daily SMA(Close, 50)`, with the day first and indicators written like a function call. (2) Make the rule lines wrap cleanly on a phone. (3) Show the Screener results as cards on a phone instead of a wide table. Requested by the owner on 16 Dec 2026 after using the live app.

**Architecture:** Web app only (`web/`), React + TypeScript, no backend or deploy change. The condition tree and the words sent to the API do not change; only how the editor shows and orders its words.

**Spec:** `docs/superpowers/specs/2026-12-09-frontend-design.md` (rule builder, results). Existing components: `web/src/components/rules/{RuleLine,FieldMenu,IndicatorParams,NumberEditor,WordMenu,WordButton,SourceSwitch,RuleRow,GroupView}.tsx`, `web/src/components/results/ResultsTable.tsx`, `web/src/model/catalog.ts`.

## Global Constraints

- Work in `/home/ubuntu/nse-screener-scan` on branch `feat/rule-line-format`. Node 22 is only available per command: `export PATH=$HOME/.local/node/bin:$PATH &&` before every `npm`/`npx`/`node` command; never edit a shell profile.
- **The server has 951 MB RAM and runs the live site.** Run heavy commands (`npm install`, `npm run build`, `npm run test`) ONE AT A TIME; run `free -m` before each; if available memory is below 350 MB, stop and report. Do not start any heavy command after 17:30 UTC. `npm run lint` on the whole project runs out of memory here: lint only the files you changed (`npx eslint <files>`); the CI `web` job runs the full lint. Playwright cannot run here; do not try.
- No new packages. If you believe one is needed, stop and report.
- Do not touch `deploy/`, `.github/`, `api/`, `src/`, the live server, or `web/openapi.json`. Do not run anything against the real cache or server.
- **Rule words keep their accessible names** (`Left indicator`, `Left days ago`, `Right field`, ...), so the existing a11y tests and screen-reader names still hold; only the visible text and the order change. Every control stays keyboard reachable with a visible focus ring. Colour is never the only signal.
- The condition tree JSON, the paths, `setDaysAgo` (0 removes the key) and what is sent to `/api/scan` must not change.
- Commits: Conventional Commits, medium-sized (one commit per coherent piece, not per line), each ending with the line `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; push the branch after each commit. Do not open a PR, do not merge, do not touch `CHANGELOG.md` or other docs (the controller writes them after the work).
- Tests first where practical; test output must be clean. Before the last commit run `npm run typecheck`, `npm run test` (once, full) and `npm run build`; report the numbers. Do not claim anything you did not run.

## Rulings made by the controller (the owner's words in quotes)

- Day word: "instead of Today, directly show today = Daily & today = 0". So `days_ago` 0 or missing shows `Daily`. Any other number shows `N day ago` ("if 10 then 10 day ago"): always the singular words "day ago", also for 1 and for numbers above 1 (the owner's wording; do not make it "days").
- Order: the day word comes first, then the subject: `Daily Close`, `Daily SMA(Close, 50)`, `1 day ago RSI(Close, 9)`. For an index value: day, index name, field (`Daily NIFTY 50 Close`).
- Indicators read like a function call: name, `(`, source, `,` each number or choice parameter separated by `, `, `)`. Example from the live app: `SMA Close 200 today` becomes `Daily SMA(Close, 200)`. The brackets and commas are plain text, not buttons. An indicator with nothing inside (no source, no editable parameter) shows just its name.
- The day word is still the same editable control (click, type a whole number, Enter), minimum 0. Its visible text is the new wording; its accessible name keeps `<Side> days ago`.
- The grey sentence under each rule (`close > SMA(close, 50)`) and the text-only parts (window, math, func: `describeOperand`) are NOT changed in this plan.
- The ⇄ price/index switch stays right after the field or index words of its operand.
- A phone is a viewport narrower than 640 px (Tailwind `sm`). The owner picked two phone fixes: rules wrap cleanly; results as cards. Not chosen (leave alone): row actions in a menu, bottom-bar spacing.

### Task 1: Day first, indicators as `SMA(Close, 50)`

**Files:** `web/src/model/catalog.ts` (`daysAgoText`), `web/src/components/rules/FieldMenu.tsx`, `IndicatorParams.tsx` (+ small shared piece if it removes duplication), tests `web/src/model/catalog.test.ts`, `web/src/components/rules/RuleLine.test.tsx`, and any other test that reads the old words (search for `today`, `days ago`).

- [ ] `daysAgoText(undefined | 0)` returns `Daily`; `daysAgoText(n)` for n >= 1 returns `n day ago`. Update its comment and its tests (write the failing tests first: 0, undefined, 1, 10).
- [ ] `FieldMenu`: render the day control first, then the index (if any) and the field.
- [ ] `IndicatorParams`: render the day control first, then the indicator name menu, `(`, the source menu (when the indicator has one), then each number/choice parameter, `)`; commas between items; brackets and commas are plain text spans that are hidden from nothing (screen readers read them) and do not take clicks. Odd read-only values (`odd(...)`) keep working and stay visible inside the brackets.
- [ ] Update every existing test that asserted the old order or text; add tests that pin: `Daily Close` order for a field, `Daily SMA(Close, 200)` text for an indicator (use the textContent of the rule group), `10 day ago` after setting 10, `Daily` again after setting 0 (and that the saved node has no `days_ago` key), an index operand `Daily <index> <field>`, an indicator with no source and no parameters, and that every control still has its old accessible name.
- [ ] Commit (one or two commits), push.

### Task 2: Rule lines wrap cleanly on a phone

**Files:** `web/src/components/rules/RuleLine.tsx`, `RuleRow.tsx`, `GroupView.tsx` (layout classes only), `WordButton.tsx`, and their tests.

Today a rule is one flex-wrap line of loose words, so on a phone a break can fall between a day word and its indicator, and long text-only parts (math, window) run past the screen edge (seen on the live app: `(1.5 * SMA(Volume, 20) 1 day ag` cut at the edge).

- [ ] Wrap each operand (day, subject, brackets, parameters, ⇄ switch) in one group that does not break inside itself on a phone (`whitespace-nowrap`/`flex-nowrap` for the words), while the three groups (left, operator, right) wrap between each other. A single operand that is wider than the screen must still wrap inside itself rather than be clipped: allow it to wrap at the commas only when it would otherwise overflow (`max-w-full`, `flex-wrap` as a last resort).
- [ ] Text-only parts (`describeOperand` spans) and the grey sentence use `min-w-0 break-words` so nothing is clipped or scrolls sideways at 375 px.
- [ ] On phones (`max-sm`) the word buttons are at least 40 px tall (they are 32 px); keep desktop as it is.
- [ ] Add tests for what jsdom can check (the grouping elements exist and carry the classes; the group has an accessible name; keyboard order is day, subject, operator, day, subject). State plainly in the report that real layout at 375 px was not measured (jsdom has no layout, Playwright cannot run here).
- [ ] Commit, push.

### Task 3: Results as cards on a phone

**Files:** `web/src/components/results/ResultsTable.tsx` (and a new `ResultsCards.tsx` beside it), a small `useMediaQuery` hook in `web/src/hooks/`, `web/src/pages/Screener.tsx` only if it must change, tests.

- [ ] On a viewport narrower than 640 px (`window.matchMedia('(max-width: 639px)')`, updating when it changes; render the table when `matchMedia` is missing, as in jsdom without a mock) show a list of cards instead of the table: per stock the symbol, series, close (₹ format as the table), % change (green/red with the sign, the sign also written so colour is not the only signal), market cap in crore. Tapping a card opens the same stock drawer as a table row click, and the up/down stepping through rows keeps working in the drawer.
- [ ] Same rows as the table: the same sort order, symbol search, series chip and minimum market cap filters. Sorting on a phone: a compact "Sort by" select (symbol, close, % change, market cap) with an ascending/descending toggle above the cards; the table's other columns are not shown on a phone, and `Columns` is hidden there. Keep `Download CSV` (it exports the same columns as before).
- [ ] Render large result lists cheaply: use the same row virtualizer the table uses, or render at most the first 100 cards with a "Show more" button; choose what fits the existing code and say which in the report.
- [ ] Cards are a `list`/`listitem` of real buttons with accessible names (`<symbol>, close <price>, <change>`), visible focus, and at least 44 px touch height. The hover chart is for pointer devices and is not part of cards.
- [ ] Tests: cards render at a mocked narrow width and the table renders at a wide one; the same filters apply; tap opens the drawer; sort select changes order; no card for rows filtered out.
- [ ] Commit, push.
