# Engineering depth, part 2: "what can I craft now?"

Date: 2026-12-10. Status: draft for the owner's review.
Parent: roadmap spec `2026-11-03-ellie-roadmap-design.md`, section 8, item 1. Part 2's first two features, `plan_upgrade` (`2026-11-08-engineering-upgrade-plan-design.md`) and the engineer unlock tracker (`2026-11-13-engineer-unlock-tracker-design.md`), have shipped. **This spec covers the last one.**

## 1. Purpose and success

A commander asks "what can I craft now?" and learns, for the ship they are flying, what they could do with the materials they hold and the engineers they have unlocked, and what is stopping the rest. Asking about one module gives that module's detail. The answer leads with what they can do, never states a number the code did not compute, and never offers something they cannot apply.

Done when all of these hold, each pinned by a test (section 8):

1. With no module named, `craft_options` gives an overview of the fitted ship in three sentences: what can be done now (upgrades and experimental effects), what is blocked and who is needed, and how many modules could switch to another upgrade, ending by asking which module.
2. With a module named, it gives that module's options, the rolls the held materials cover, who can apply them, and who would be needed for the blocked ones.
3. Nothing is called ready unless the materials for at least one roll are held **and** an unlocked engineer has the rank for it **and** it is a legal next step for the module as fitted.
4. The four existing faults in section 7 are fixed.
5. New benchmark questions pass with the default model in at least 4 of 5 trials each, and the existing questions do not regress beyond run-to-run noise against a control copy of `main`.

## 2. What the owner chose (brainstorm, 2026-12-10)

| Question | Answer |
|---|---|
| What should "what can I craft now?" answer? | **Upgrades for this ship** (not "what can one engineer do", not "what can my materials make" across every module) |
| What else should it include? | **All three:** what is blocked and why; experimental effects; switching to another upgrade |
| How should a long answer be shaped? | **An overview, then ask**; naming a module gives the detail |
| Does the design look right? | Yes, write the spec |

## 3. What the investigation found (2026-12-10)

Read-only checks of the code, a copy of the owner's database and the current commander's journals.

| # | Finding | Consequence |
|---|---|---|
| F1 | Across every module, 513 blueprint grades are craftable for the owner today. Materials rule out only 27 of 908 combinations; engineers rule out most of the rest. | An unscoped list is useless, and "do you have the materials" is nearly always yes. |
| F2 | On the fitted ship, 8 modules are engineered, 7 of them finished at grade 5. The only next grade is Dirty thrusters 3 to 4, and no engineer who offers grade 4 is unlocked. Among the unengineered modules only armour has anything craftable (5 blueprints at grade 1). The pulse laser and power plant have no experimental effect. Counting switches, the list grows from 5 to 28. | The honest answer is often "little, and here is why". The blocked part carries real information. |
| F3 | No grade is ever skipped: of 257 real crafts, every one stayed on its grade or went up by one, and a new or replacement blueprint always started at grade 1. A move up happened at a quality of 0.85 or more every time. | The next step is decided by the fitted grade and quality. |
| F4 | An experimental effect was only ever applied at the engineer's base, to a module that already had a graded modification. No table says which engineers apply which effect. | Effects need their own rule, and the engineer for one is an inference. |
| F5 | The watcher updates materials on `EngineerCraft` but not the fitted module. The next full `Loadout` came a median 885 seconds later, and in 41 of 257 crafts not in that session. | Asked at the workshop, Ellie would offer the grade just applied. |
| F6 | A craft can change the ship's mass (26 of 257 crafts by more than 1 t; one frame shift drive session added 48 t) or cargo room. Only `Loadout` writes the ship totals. | Updating the module without the totals gives contradictions, such as a current jump range far above the maximum. |
| F7 | The watcher stores a traded material's internal key as its display name. A material first obtained by trade cannot be found by its game name until the next session. | "You can't" right after the commander traded so that they could. |
| F8 | `missing_materials` never looks at engineers: it says "You have everything" for Dirty thrusters grade 4. | The two tools would contradict each other. |
| F9 | The journal calls a multi-cannon's blueprint `Weapon_Overcharged`; Coriolis lists `MC_Overcharged`. Every lookup by the journal's name finds nothing. | A fitted one would read as a different modification with no engineers. |
| F10 | Cargo racks' only blueprint is a preset: grade 5, no cost, no engineer. Rail gun and plasma accelerator have "Legacy" effects with no cost. | "Listed for this module" does not mean it can be crafted. |
| F11 | Armour has no `module_stats` row (it is found by its slot) and its group `bh` has no display name. | It must be handled by slot and named "Armour". |

## 4. Not in this version

- Other ships and stored modules: only the fitted ship is in the database.
- Pinned blueprints and remote crafting: the journal does not say what is pinned. Ellie names the engineer.
- Which engineer applies which experimental effect: no data exists (section 6.3 says what Ellie does instead).
- Telling a bought, pre-engineered module from a crafted one: Ellie does not store that, so a switch may be offered on one.
- A material-gathering or "best upgrade" recommendation.
- The answer-polish pass the owner asked for on 2026-12-10, beyond writing this tool's summaries to lead with the answer.

## 5. The tool

`craft_options(module_name: str = None) -> dict`. One tool with an optional argument, not two tools: every extra tool is another chance for a small model to pick wrong, and "what about my thrusters?" is the same question narrowed.

Description (first draft, tuned on the benchmark): "What the commander can craft or upgrade right now on the ship they are flying, using the materials they hold and the engineers they have unlocked, and what is blocked. Use it when no particular blueprint is named."

## 6. Rules

### 6.1 Which modules

Every slot of `current_loadout_modules` whose module group has something an engineer can do: a blueprint with a grade 1 that `blueprint_engineers` lists for the group, or a fitted blueprint. The group comes from `module_stats`; armour is taken from the `Armour` slot as group `bh` and called "Armour". Everything else (cosmetics, cargo racks with nothing fitted, symbols not in `module_stats`) is left out of the overview. Modules with the same group and the same state (blueprint, grade, quality, effect) are reported once with a count; size and rating do not matter.

The fitted blueprint name is translated once, as the row is read, before any lookup (section 7, fix 4). If it is still not one of the group's blueprints, Ellie reports what is fitted and offers no upgrade, effect or switch for that module.

### 6.2 Graded upgrades

A candidate exists only where `blueprint_engineers` lists that blueprint at that grade for the group; a preset nobody offers is never a candidate. For one module with fitted blueprint `B`, grade `L`, quality `q` (missing counts as 1.0), and `max(B)` the highest grade listed for `B` on this group:

- **Unengineered:** each of the group's blueprints at grade 1.
- **Engineered, `q >= 0.85` and `L < max(B)`:** `B` at grade `L + 1`. If that is not ready and `q < 1`, finishing grade `L` is a candidate too.
- **Engineered, otherwise, `q < 1`:** finishing `B` grade `L`.
- **Engineered, otherwise:** finished; no upgrade.
- **Switches** (engineered modules only): each other blueprint of the group at grade 1.

Each candidate has two independent facts, **materials** (is one roll held) and **engineer** (is anyone unlocked with a rank of at least this grade):

| Materials | Engineer | Called |
|---|---|---|
| held | yes | **ready** |
| held | no | **blocked** |
| not held | yes | **short** (says what is lacking) |
| not held | no | **short**, and also says who is needed |

"Who is needed" names the engineers who offer it, by what is wrong: not unlocked; unlocked but rank too low; unlocked with a rank the journal has not shown (worded as `plan_upgrade` words it, not called too low). At most three names, then "or N others".

Rolls covered = the smallest `held // needed` over the roll's materials. Costs come from the same helper `plan_upgrade` uses (spreadsheet first, then Coriolis), so the tools never disagree. A candidate with no recorded cost is left out.

An unengineered module is **ready** if any of its candidates is ready, otherwise **blocked** if any is blocked (names combined), otherwise short.

### 6.3 Experimental effects

Candidates: an engineered module with no experimental effect, for each effect `module_specials` lists for its group **that has a recorded cost** (which drops the Legacy ones). Costs come from the lookup `get_experimental_effect` uses.

The engineers are *inferred*: those who offer the module's fitted blueprint **at the fitted grade** and are unlocked with at least that rank. This is the cautious reading: Ellie says they "should be able to apply it", and that it has to be done at their base. All 11 effect applications in the journal were by an engineer this rule would name.

An effect is **ready** with its materials held and such an engineer, **blocked** with the materials and none, and otherwise short. A module that already has an effect is not offered another; its detail names the one it has.

### 6.4 The overview

`summary` is at most three sentences, because the chat prompt asks the model for at most three:

1. **Now:** the modules with a ready upgrade, then those that can take a ready effect. For example: "You can engineer your armour (5 grade 1 upgrades) or add an experimental effect to your power plant or pulse laser."
2. **Not yet:** the first blocked upgrade or effect with who is needed, then how many other modules are waiting for an engineer. For example: "Your thrusters can't go to grade 4 until you unlock Chloe Sedesi, Mel Brandon or Professor Palin, and N other modules need an engineer too."
3. **Switches and the question, as one sentence:** "N modules could switch to a different upgrade; which module do you want to hear about?" N counts only modules with a ready switch.

With nothing for sentence 1 it reads "Nothing new to craft right now." A sentence with nothing to say is dropped; with no switches the third is only the question, which always stays. If nothing is blocked and something is short, sentence 2 says what is lacking.

Order within a sentence: next grades of modules already engineered, then unengineered modules, then effects; within each, core slots, then weapons, then optional slots, then utility mounts. At most three modules are named, then "and N more".

### 6.5 One module

`module_name` is resolved with the same resolver as the other tools, with one addition for this tool: "shields", "shield" and "shield generator" match any fitted standard, bi-weave or prismatic shield.

At most three sentences: what it carries now and the next upgrade (ready with rolls and engineer; blocked with who is needed; short with what is lacking); the effects it could take, ready ones named; the switches that are ready. An unengineered module lists its ready upgrades, or its blocked ones. At most three effects and three switches are named, then "and N more". When several fitted modules of the kind are in different states, each gets one sentence instead, by slot, at most three, then "and N more".

- Unknown name: the usual "Ellie doesn't know a module called ..." reply.
- Known but not fitted: "You don't have one fitted on this ship."
- Fitted with nothing an engineer can do: "Ellie has no upgrade data for it."

### 6.6 What comes back

`{"found", "scope": "ship" or "module", "ready", "effects", "blocked", "short", "switch_modules", "as_of", "stale", "summary"}`. The lists hold one compact entry per module (name, what, grade, rolls, engineers); `effects` holds the ready ones, and blocked or short effects go in `blocked` and `short` with the upgrades. They are capped so the whole result stays well inside the model's context (about 3,000 characters of JSON on the owner's ship). The summary carries every number the model may say.

### 6.7 When data is missing

- No loadout captured, or no materials, or no engineer rows: `found: False` with the command that fixes it (`python journal_watcher.py`).
- No ship or blueprint tables: the existing setup message.
- Journal data older than 7 days: the same note the engineer tools give, as one extra sentence after the summary (the only thing allowed past three). Fresh data is not mentioned.

## 7. Faults fixed along the way

1. **A craft updates the ship (F5, F6).** On `EngineerCraft`, the watcher updates the row for that `Slot`, only if its item matches the event's `Module`: blueprint, level, quality, modifiers, and the experimental effect (taken from the event; kept when a roll on the same blueprint does not carry it, cleared when the blueprint changes without one). In the same transaction it moves the ship's empty mass by the module's mass change (new mass from the event's `Mass` modifier, else the base; old from the stored row's, else the base; a modifier's `OriginalValue` gives the base, including for armour), moves cargo capacity by any capacity change the same way, and clears the stored maximum jump range until the next `Loadout`. Applying an event twice changes nothing the second time.
2. **Traded materials keep their game name (F7).** `MaterialTrade` passes `Material_Localised` as the display name, falling back to the key.
3. **`missing_materials` says when nobody can apply it (F8).** When no unlocked engineer has the rank, the summary adds who is needed. It says nothing new when there is no engineer data, or when Ellie lists no engineer for that blueprint and grade (including blueprints only the spreadsheet has).
4. **Multi-cannon Overcharged is recognised (F9).** One alias, applied where the fitted name is read, in `plan_upgrade` and this tool.

## 8. Testing

- **Next-step rules:** unengineered; grade 3 at quality 1.0, 0.85, 0.84; quality 0.9 with the next grade blocked (finishing is offered); grade 5 finished and unfinished; a blueprint whose highest grade is below 5; switches only at grade 1; the cargo rack preset never offered.
- **Ready, blocked, short:** engineer locked, rank too low, rank unknown, usable; materials exactly one roll, one short; short with no engineer; a candidate with an empty cost left out.
- **Effects:** unengineered module (none); engineered with and without an effect; a rail gun's Legacy effects absent; engineers inferred at the fitted grade (a power plant where a rank-3 engineer offers lower grades only).
- **Grouping:** identical modules once with a count; different states apart; armour by slot with its name; a multi-cannon on the journal's name reaching its next grade; a fitted blueprint not in the group's list.
- **Summaries:** at most three sentences for overview and module; the closing question present; the order; "and N more"; the nothing-to-craft case; every number in the summary present in the data; the shield words.
- **Missing data:** no loadout, no materials, no engineers, stale.
- **Fixes:** each of section 7 with a failing test first. For the craft update: replayed twice; a mismatched slot item; a drive craft that adds mass moves the empty mass, shows no old maximum range and raises no jump-check warning.
- **Wiring:** the guard tests (decorator, `TOOLS`, `DISPATCH`), the connections-close snapshot test, a non-text or blank `module_name`.
- **Mutation checks** on the new rules.
- **Real-data check** on a copy of the owner's database, compared with F2.
- **Benchmark:** about six new questions ("what can I craft now?", "can I upgrade anything on my ship?", "what can I do to my thrusters?", "anything for my power plant?", and two that must still go to `missing_materials` and `plan_upgrade`), 5 trials, against a control copy of `main`, with the existing categories. The overview questions also check that the closing question survives.

## 9. Rollout

After the merge the owner restarts the watcher (or the chat window) so the fixes to craft and trade handling apply. No new tables, so `setup.py` does not need to run. Nothing is merged or pushed without the owner's say.

## 10. Judgment calls, open to the owner's correction

- "Ready" means at least one roll, not enough to finish the grade (509 of the owner's 513 pass both).
- The next grade is offered from quality 0.85, taken from the owner's own crafts (F3); the game's exact threshold is not in Ellie's data.
- The engineer for an experimental effect is inferred, and cautiously (section 6.3).
- A module already carrying an effect is not offered a different one.
- Where the spreadsheet and Coriolis disagree on a cost (12 rows), the spreadsheet still wins, as everywhere else in Ellie.
- Fixing the four faults is part of this work rather than a separate change.

## 11. Results (2026-12-10)

`bonsai-2:4b`, 5 trials per question, the branch against an untouched copy of `main` on the same day.

| Questions | With `craft_options` | `main` |
|---|---|---|
| New: "what can I craft now?" (6) | 29/30 | 10/30 |
| Existing: blueprints and data (20) | 92/100 | 93/100 |
| Existing: upgrade planning (6) | 29/30 | 27/30 |
| Existing: engineer unlocks (6) | 30/30 | 29/30 |
| **Existing, total** | **151/160** | **149/160** |

Each new question passed at least 4 of 5 ("what can I do to my thrusters?" once asked back instead of calling the tool). `main` passes only the two new questions that older tools cover. One trial of "grade 5 Heavy Duty on a shield booster" went to the new tool.

Real-data check, on a copy of the owner's database: the overview matches finding F2 (armour ready, experimental effects open on the power plant and pulse laser, thrusters blocked at grade 4), in 1,982 characters of JSON. The armour cost and roll count and the engineers' status agree with `get_blueprint` and the journal. All nine mutation checks were caught.
