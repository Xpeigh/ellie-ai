# Engineering depth, part 2: the engineer unlock tracker

Date: 2026-11-13. Status: draft for the owner's review.
Parent: roadmap spec `2026-11-03-ellie-roadmap-design.md`, section 8, item 1. Part 1 (`2026-11-06-engineering-blueprint-data-design.md`) made the blueprint data correct; part 2's first feature, `plan_upgrade` (`2026-11-08-engineering-upgrade-plan-design.md`), shipped on 2026-11-08. **This spec covers the second feature of part 2, the engineer unlock tracker**, chosen by the owner on 2026-11-13. "What can I craft now" keeps its place on the roadmap and gets its own spec.

## 1. Purpose and success

A commander asks "which engineer should I unlock next?" or "what's left to unlock Petra Olmanova?" and gets an answer computed from their own data: where they stand with each engineer in the journal, which blueprints each unlock would open, and which of the engineer's requirements can be checked. The answer never states a number the code did not compute, and says plainly what Ellie cannot see.

Done when all of these hold, each pinned by a test (section 7):

1. `next_engineer_unlocks` lists the locked ship-module engineers in greedy order (section 6.5). Each entry's "adds" figures are what that engineer opens once the engineers above are unlocked, so when the list runs to the end its figures add up to exactly the blueprint-grade rows the commander cannot reach today, and with a `limit` they add up to `total_rows - reachable_now - still_open_after_listed`.
2. The ranking is ordered by the rows in blueprints the commander has crafted before, then by all rows, and falls back cleanly to all rows when there is no craft history.
3. `get_engineer` returns every key it returns today, unchanged, plus the commander's status, the engineer's requirements with a tick or cross where the data allows, and a summary. Names that differ only by Coriolis's, the sheet's or the journal's spelling resolve.
4. Referral and rank requirements are ticked from the journal and the commander status. Every other requirement is quoted word for word and marked as not checkable. The game's own stage wins over the sheet's text, and the answer says when they disagree.
5. The watcher stores the journal's rank progress and the set of blueprints the commander has crafted, both safe to replay; existing databases migrate; setup repairs and backfills them.
6. Every answer says when the journal data was last read, and says so plainly when that is more than 7 days ago.
7. New benchmark questions pass with the default model at the same bar as the other lookups (at least 2 of 3 trials each), and the existing lookups do not regress beyond run-to-run noise against a control copy of `main`.

## 2. Who it is for

Every Ellie user who plays with the journal watcher running. The ranking uses only Coriolis and the journal, so it works for everyone. The engineers' locations and the requirement lines live in the owner's optional spreadsheet; where the sheet is absent, the ranking still works and the checklist degrades (section 6.6).

## 3. What the investigation found (2026-11-13)

Read-only queries on the owner's database and on all 574 journal files (events ordered by their own timestamps; state to 2026-11-05T18:45:28Z).

**Corrected 2026-12-10.** The journal folder also holds three days (2025-02-28 to 2025-03-02) of a second commander, and the first investigation merged the two. F1, F4, F6, F7 and the figures in 6.3 and 6.5 are now for the current commander alone (journals to 2026-12-04).

| # | Finding | Evidence |
|---|---|---|
| F1 | **The stored engineer state is seven weeks old.** The database was last written on 2026-09-21 and shows 6 engineers unlocked. The journal shows 11 of the 25 ship-module engineers unlocked, 7 invited, 3 known and 4 not yet met (Odyssey engineers are listed separately). | `engineer_progress.last_updated` against the journal's `EngineerProgress` events. |
| F2 | **One launch of the watcher refreshes it.** The watcher replays the whole latest journal file on start, including the startup `EngineerProgress` snapshot, then follows it. | `journal_watcher.py` `replay_journal` and `main`. |
| F3 | **The journal carries rank progress that is not stored.** An unlocked engineer's event holds `Rank` and `RankProgress` (percent towards the next rank). The owner's Marco Qwent is rank 3 at 52%, which is what the sheet's "1/3 progress to G4 with Marco Qwent" needs for Chloe Sedesi and Professor Palin (both invited). | The table has only `rank_stage` and `rank_value`; the watcher drops the rest. |
| F4 | **No referral line contradicts the game today, but the sheet is hand-kept and can.** 20 of the 25 ship-module engineers have a referral line, and every invited or unlocked one has its referral met. Three known engineers (Lori Jameson, Mel Brandon, Petra Olmanova) have the referral met and are not yet invited, which fits: other requirements remain. | The sheet's `prerequisites` text against the journal state, with "N/M progress to G#" read as: referrer at rank G or above, or at rank G-1 with at least N/M progress. |
| F5 | **The sheet's requirement text has a small, regular grammar.** 78 lines over the 25 ship-module engineers: about 33 hand-ins and activity counts, 20 referrals ("1/3 progress to G4 with X"), 10 rank checks ("Combat rank ≥ Competent"), 7 reputation, 4 permits, 4 "Public Knowledge". The journal-fed database can check the referrals and the rank lines (`commander_status` holds the six rank ladders); it tracks little of the rest. | The `engineers.prerequisites` column. |
| F6 | **The eleven unlocked engineers reach 592 of 907 blueprint-grade rows; 315 are out of reach.** A row is one (module group, blueprint, grade) from `blueprint_engineers`. `CargoRack_IncreasedCapacity` grade 5, which no engineer offers, is not in the table. | `blueprint_engineers` against the journal's unlocked set. |
| F7 | **Standalone counts mislead because they overlap.** Each of the 315 open rows is offered by exactly one of four engineers: Marsha Hicks (94 rows, 22 at grade 5), Etienne Dorn (99, 23), Petra Olmanova (92, 20) and Mel Brandon (30, 10). The other locked engineers' rows lie inside those four: on their own Ram Tah opens 127, Tiana Fortune 124, The Sarge 84, Bill Turner 78, Lori Jameson 64, Juri Ishmaak 44, Didi Vatermann 10 and Chloe Sedesi, Professor Palin and Coloner Bris Dekker 6 each; the standalone figures sum to 864 for 315 rows. | Greedy cover over the open rows. |
| F8 | **The commander's craft history is narrow and matches Coriolis.** Of 257 `EngineerCraft` events, the non-experimental ones use 13 distinct blueprints (a craft with `ApplyExperimentalEffect` is excluded); all 13 are Coriolis `fdname`s. They cover 190 of the 907 rows, and only 21 of those 190 need a locked engineer (Marsha Hicks 9, Etienne Dorn 6, Petra Olmanova 4, Mel Brandon 2). | Journal `BlueprintName` against `blueprint_engineers.fdname`. |
| F9 | **The engineer names reconcile.** All 25 ship-module engineers appear in the sheet, Coriolis and the journal under `engineer_key` (the existing alias and punctuation rules). `get_engineer` today matches the name exactly, ignoring case, so "Tod McQuinn" (sheet: `Tod "The Blaster" McQuinn`) and "Colonel Bris Dekker" (sheet: "Coloner") find nothing. | Name comparison across the three sources; `get_engineer` code. |
| F10 | **Journal file names do not sort by time.** Nine files from 2021-10 to 2022-12 are named `Journal.YYMMDDHHMMSS.01.log`; the other 565 are `Journal.YYYY-MM-DDTHHMMSS.01.log`, so a name sort puts the old files last. The watcher is unaffected (it follows the newest file by modification time) and so is the shipped rolls table (none of the 246 non-experimental crafts is in an old-style file, and both orderings give identical results). Any new scan of the history must therefore order by event timestamp. | File listing; both orderings compared against the shipped fixture. |

## 4. Scope

In scope: the watcher's rank-progress column and craft-history set (with migration, setup repair and a backfill from the journals), the requirement ticks and the commander's status added to `get_engineer`, one new tool `next_engineer_unlocks`, tolerant engineer-name matching, the tool wording for the model, and the tests and benchmark questions that go with them.

Out of scope (later, own specs): saved unlock goals; travel distance and route to an engineer (the commander's position and EDSM are already in the database); matching hand-ins against the commander's inventory; tracking reputation, permits or other requirements the journal does not carry here; engineer rank-ups; ranking Odyssey engineers (Coriolis has no blueprint data for them); a timeline of when each engineer was unlocked; "which engineer for this upgrade" (`plan_upgrade` answers that).

## 5. Approaches considered

Tool shape (the owner chose A on 2026-11-13):

- **A. Extend `get_engineer`, add one ranking tool.** The checklist is the answer to "tell me about this engineer", which `get_engineer` already answers, so its result gains the commander's status and ticks. One new tool, `next_engineer_unlocks`. Only one new route for the model to learn and no second tool that overlaps `get_engineer`. **Recommended and chosen.**
- **B. Two new tools** (`engineer_unlock_status`, `next_engineer_unlocks`), leaving `get_engineer` alone. Cleaner separation, but the checklist tool overlaps `get_engineer`; the planner showed that overlapping tools mis-route until tuned.
- **C. One tool with an optional name.** Fewest tools, but a tool that does two jobs depending on an optional argument is harder for a 2-4B model to call.

Ranking: raw counts per engineer were rejected because they overlap (F7) and would be read as additive. A greedy order with "adds N more" figures was chosen. Ranking only by the commander's own crafts was rejected because it can never point at something new and is empty for a new commander; the chosen order uses the commander's crafts first and all rows second.

Craft history: counting crafts was rejected because the watcher replays a journal file on every start and would double-count. A set of blueprint names is unchanged by replay.

## 6. Design (approach A)

### 6.1 Stored state

**Rank progress.** `engineer_progress` gains `rank_progress INTEGER` (0-100). The watcher's `EngineerProgress` handler writes the journal's `RankProgress` the same way it writes `Rank`: `COALESCE(excluded.rank_progress, rank_progress)`, so an update that omits the field never blanks a stored value. One exception, found in review: the update the game sends after a rank-up carries `Rank` alone, so when the rank changes without a `RankProgress` the stored progress (which belonged to the old rank) becomes unknown. The handler's `INSERT` names its columns instead of relying on column order. `build_schema` creates the column for new databases and adds it to existing ones with the same `PRAGMA table_info` / `ALTER TABLE` step it already uses for other late columns.

**Craft history.** A new table `crafted_blueprints (fdname TEXT PRIMARY KEY, last_crafted TEXT)`. The watcher's `EngineerCraft` handler, for a craft with no `ApplyExperimentalEffect` and a `BlueprintName`, upserts the row, keeping the later timestamp. A set with a maximum is unchanged by replaying the same events, which the watcher does on every start.

**Backfill.** `crafted_from_journal.py` (importable function plus a small command line, like `rolls_from_journal.py`) scans every journal file, orders the `EngineerCraft` events by their own timestamp (F10), and fills the table. `setup.py` gains a step that runs it every time (it is idempotent; running it only on an empty table would skip it whenever the watcher had been started first), and skips with a plain message when there is no journal folder. The table joins the "Live state" group in `STEP_TABLES` and in the readiness report.

**Freshness.** `as_of` is the newest `engineer_progress.last_updated`. A shared helper reports it in every answer from the two tools and adds a plain note when it is more than 7 days before now (a constant, `STALE_AFTER_DAYS = 7`, with the clock injectable for tests). When `engineer_progress` is empty the answer says the watcher has not run and how to run it, instead of reporting "not met" for every engineer.

### 6.2 The commander's engineer state

`_commander_engineers` (journal stage and rank by `engineer_key`) also returns `rank_progress`. Its existing keys and its callers (`plan_upgrade` through `_engineers_offering`) are unchanged. An engineer with no journal row, or a NULL stage, is "not met".

An engineer counts as **unlocked** when the journal's stage is Unlocked, at any rank. Climbing the ranks is a separate question (section 4); the answer states that an unlocked engineer at a low rank may still need rank-ups for the higher grades.

### 6.3 Requirement ticks

Each line of an engineer's `prerequisites` (split on newlines, trimmed) becomes `{text, kind, met, detail}`.

- **Referral**, `N/M progress to G# with <engineer>`: the referrer is resolved with `engineer_key`. Met when the referrer is unlocked and either its rank is at least `G`, or its rank is `G-1` and its `rank_progress` is at least `100 * N / M`. Not met carries the reason ("Selene Jean is rank 1 at 0%", "Juri Ishmaak is invited, not unlocked", "Hera Tani has not been met"). The reading of the notation is the one in F4; no invited or unlocked engineer contradicts it.
- **Rank**, one of `Combat`, `Trader`, `Explorer`, `Imperial Navy`, `Federal Navy` followed by `rank ≥ <name>`: the name is looked up in the matching ladder (`COMBAT_RANKS`, `TRADE_RANKS`, `EXPLORE_RANKS`, `EMPIRE_RANKS`, `FEDERATION_RANKS`) and compared with the commander's rank from `commander_status`; the Elite-plus tiers sort above "Elite". An unrecognised ladder or rank name is "other", never a guess.
- **Everything else** (hand-ins, activity counts, reputation, permits, "Public Knowledge"): `kind: "other"`, `met: null`, quoted exactly as the sheet words it.

**The game wins.** When the journal's stage is Invited or Unlocked and a tick fails, the entry keeps its cross but the summary says the sheet and the game disagree and goes with the game (no line does today, F4; the rule is there for when one does). The tracker never claims which requirements an Invited engineer still lacks; it says the game reports the commander as invited, ticks what it can, and quotes the rest.

### 6.4 `get_engineer(name)` gains the commander's status

The name is matched with `engineer_key` against the sheet, so spelling variants and the quote styles resolve (F9). A miss behaves as today. It covers all 38 engineers in the sheet, ship-module and Odyssey alike; Odyssey engineers have no blueprint rows, so only their status and requirements are added.

Unchanged keys: everything the function returns now (`found`, the sheet row, `unlocks_by_grade` or `upgrades`). One fix to an old bug: `unlocks_by_grade` kept only one item per grade, so each value now names every item at that grade, comma separated. New keys:

- `your_status`: `{stage, rank, rank_progress, as_of, stale}`; stage is Unlocked, Invited, Known or "not met".
- `requirements`: the list from 6.3, in the sheet's order. Omitted for an unlocked engineer (nothing left to unlock); the rank and progress are given instead.
- `summary`: a short paragraph the model can read back: the stage, which ticked lines are met or not (by name and reason), the lines Ellie cannot check (quoted), any sheet/game disagreement, what the engineer offers (only the summary is kept for follow-up questions), a rank-up caveat for an unlocked engineer below rank 5, the freshness note.

The tool description gains one clause saying the answer also covers where the commander stands with the engineer (wording tuned on the benchmark, 7).

### 6.5 `next_engineer_unlocks(limit=5) -> dict`

`limit` is an integer from 1 to 10; anything else is refused like any bad argument.

**Candidates.** The ship-module engineers listed in `blueprint_engineers` whose journal stage is not Unlocked. (The engineers come from Coriolis, so the ranking works without the sheet.) Odyssey engineers have no Coriolis blueprint data and are left out; the summary says so.

**Rows.** The distinct `(grp, fdname, grade)` of `blueprint_engineers`. A row is *open* when no unlocked engineer offers it; a row is *used* when its `fdname` is in `crafted_blueprints`. Grade-5 rows are counted separately.

**Greedy order.** Repeat: for every candidate, count the open rows it offers (its *adds*, used rows and all rows); pick the candidate with the most used rows; ties by most rows overall, then by stage (Invited before Known before not met), then by name; treat it as unlocked, remove its rows from the open set, and repeat until `limit` picks are made or no candidate adds a row. Each entry reports:

- `adds`: used rows, all rows and grade-5 rows it opens on top of the engineers above it;
- `on_its_own`: the same three counts against the commander's current unlocks, so "Ram Tah opens 127 alone" is available;
- `stage`, and the engineer's system and station when the sheet has them;
- the unmet checkable requirements and the lines Ellie cannot check (section 6.3), when the sheet has them.

The result also carries: `reachable_now` and `total_rows`; `still_open_after_listed`; a list of the locked engineers who add nothing once the listed ones are unlocked, each with its `on_its_own` total (so a commander who asks about Ram Tah is told every one of his rows is also offered by an engineer already listed); the freshness fields; and a `summary` paragraph that carries every number. On the owner's data of 2026-12-04 the order is Marsha Hicks (adds 9 used, 94 rows, 22 at grade 5), Etienne Dorn (6, 99, 23), Petra Olmanova (4, 92, 20) and Mel Brandon (2, 30, 10), after which nothing is open.

**Limits stated in the summary.** A row counts equally whatever its usefulness. "Used" means the blueprint name was crafted on any module, so a weapon blueprint crafted once counts for every weapon group. An unlocked engineer counts for every grade they offer (6.2). With no craft history the order is by all rows and the summary says so.

### 6.6 Without the sheet, without the watcher

- **No sheet** (`engineers` missing): `next_engineer_unlocks` still ranks (names from Coriolis, stage from the journal) and omits location and requirements, saying so. `get_engineer` keeps its existing setup message.
- **No journal state** (`engineer_progress` empty): both tools say the watcher has not run and give the command, and `next_engineer_unlocks` does not rank on an empty unlocked set.
- **No craft history:** ordering by all rows, with a note.

### 6.7 Wiring and wording

`next_engineer_unlocks` is added to `TOOLS` and `DISPATCH` in `ellie_chat.py` and to the guard tests, with the `@_needs_setup` decorator directly above it. Tool-description wording is the lever that decides routing for a 2-4B model, so the first draft is tuned on the local benchmark against a control copy of `main` before the spec's wording is final, as for the planner; the spec is amended with what was learned. The README's tools list and `docs/blueprint-data.md` (or a short new section beside it) document both tools.

**Result (2026-12-10, `bonsai-2:4b`, 5 trials).** The first-draft wording passed without tuning. All six new questions passed 5 of 5; the existing lookups scored 96/100 (control copy of `main`: 91/100) and the planner questions 27/30 (control: 24/30). Tool choice was right on all 30 new turns, but the model's read-back of a long summary is not flawless: once it said the commander was at the engineer's station, and once it turned "invited, not unlocked" around. After the review fixes (longer engineer summaries) the same run gave new questions 30/30, existing lookups 93/100 and the planner 29/30; the model still occasionally garbles a detail when reading a summary back.

## 7. Testing

- **Pure ticks:** referral at rank 5; at rank 3 with 52% for a 1/3 requirement (met) and with 20% (not met); referrer invited not unlocked; referrer unknown; each rank ladder, an Elite-plus rank, an unknown rank name; an unrecognised line stays quoted.
- **Sheet against game:** an invited or unlocked engineer whose referral is unmet, as fixtures: the cross is kept, the game wins, the summary says so.
- **Greedy ranking:** on a small hand-built database where two engineers overlap, the second is credited only with what the first leaves; the sum of the adds equals the open rows; the order is deterministic (ties by stage then name); an unlocked engineer is never listed; `limit` stops the list; the overlap list is correct.
- **Used ordering:** with and without craft history; an experimental-effect craft does not count.
- **Names:** `get_engineer` resolves "Colonel Bris Dekker", "Tod McQuinn" and "Felicity Farseer"; unchanged keys still match the old output for an existing engineer.
- **Watcher:** `RankProgress` stored; an update without it does not blank it; the migration adds the column to a database built before; the craft set is unchanged by replaying the same journal twice and keeps the later timestamp.
- **Backfill:** orders by event timestamp (a fixture with one old-style and one new-style file name, the old file earlier by time); idempotent; setup repairs an empty table.
- **Freshness:** older than 7 days produces the note, at 7 days does not; empty `engineer_progress` produces the watcher message.
- **Wiring:** guard tests (decorator, `TOOLS`, `DISPATCH`), the connections-close snapshot test, argument validation.
- **Mutation checks** on the new code, as in part 2 (each guard shown able to fail by a one-line change).
- **Real-data check:** after the owner launches the watcher once, the live `next_engineer_unlocks` order and `get_engineer("Marco Qwent")` / `get_engineer("Bill Turner")` are compared with F4, F6 and F7.
- **Benchmark:** about six new questions (which engineer to unlock next; what is left for a named engineer, one Invited and one Known; "how far am I from <engineer>"; a name written differently from the sheet's; a question that must still go to `plan_upgrade`), 5 trials with the default model, against a control copy of `main`.

## 8. Rollout and owner actions

1. After the merge, launch `python journal_watcher.py` once, with or without the game running: it replays the latest journal file and brings the engineer state, ranks and materials up to date (F1, F2).
2. Run `python setup.py`: it adds the new column and table and backfills the craft history.
3. Nothing is pushed or merged without the owner's say.

## 9. Decisions made in the brainstorm (2026-11-13) and judgment calls

Owner's choices: the tracker answers "which engineer next" and "what is left for engineer X"; the ranking shows both counts (everything opened, and what the commander crafts) plus how close each engineer is; the checklist ticks referrals and ranks and quotes the rest; the tool shape is approach A.

Calls made in the design, open to the owner's correction: greedy "adds N more" ordering instead of plain counts; "crafted before" means the blueprint name on any module, stored as a set; the 7-day freshness threshold; the game's stage wins over the sheet's text; an unlocked engineer counts at any rank; the notation "1/3 progress to G4" is read as in F4; Odyssey engineers are excluded from the ranking; an Invited engineer's remaining requirements are not inferred.

## 10. Deferred, noted for later

- `rolls_from_journal.py` orders journal files by name (F10): harmless today, wrong if an old-style file ever held crafts. Fix with the timestamp ordering used by the new backfill.
- Distance and route to an engineer (the commander's position and EDSM are in the database).
- Rank-up requirements for engineers already unlocked.
- Tracking reputation and permits so more requirement lines can be ticked.
