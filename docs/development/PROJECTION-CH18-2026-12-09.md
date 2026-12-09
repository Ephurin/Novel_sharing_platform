# Demo novel: chapter 18/19 state projection investigation

Date: 2026-12-09. Investigation only; no application code or database changes.

## Finding

The correction is valid in the stored event history. The PostgreSQL writing-context reader removes its parent before passing the remaining events to a projector that requires that parent. This causes the logged error. The earliest affected **chapter cutoff is 16**, including 18 and 19 and every later cutoff while this history remains present. This is not a correction first introduced at chapter 18.

Scope:

- Novel: `e82e5640-e77c-4c19-8e4d-b02a8375100a`
- Story Brain: `070e6827-6a02-49fa-a47b-b6072fa4790e`
- Tenant: `00000000-0000-0000-0000-000000000001`
- After dump: `demo-embedded-20261209-1353/postgres.sql`
- Older baseline: `demo-20261120-1607/postgres.sql`

Both dumps were streamed read-only as PostgreSQL COPY blocks using Python's standard library, with COPY escapes decoded before JSON parsing. No manuscript, user rows, credentials, or event summaries are reproduced here. Docker was not started.

## Exact correction and target

There are 48 events for this novel in each dump, all confirmed. There is exactly one event with a nonempty `event_metadata.supersedes_id`.

| Role | Event ID | Type | Chapter | Narrative order | Created (UTC) |
| --- | --- | --- | --- | --- | --- |
| Correction | `c77d62c0-ed7f-4048-86b7-afa9620c20b9` | `ARRIVAL_OR_DEPARTURE` | 16 | 49152 | 2026-11-18 01:50:12.851015 |
| Target | `86517f35-f6b5-58f7-9de7-a4cc9d3717a5` | `ARRIVAL_OR_DEPARTURE` | 16 | 43008 | 2026-11-17 07:26:36.168082 |

The correction points directly to the target above. The target exists in the same scoped event history, is confirmed, precedes the correction, and has no competing successor. The correction is not dangling, self-referential, or a fork.

Associated transition IDs:

- Original event: `0ce7ad6f-5b69-59bd-8a19-c6fea872563d`
- Correction event: `769afc58-9a0c-44d3-bad4-f488aa411bcb`

**All 48 scoped event rows, including metadata, are identical between the two dumps**, verified by decoded row dictionary equality. The correction and its target already exist in the November 20 baseline; the later snapshot did not introduce this event-history problem. This establishes reproducibility with current code against older data, not proof that the same deployed code emitted warnings on November 20.

## What “existing, active” actually means

In `ai-service/domain/projection.py:303`, `project()` builds `by_id` and `replacements` in input order. For each correction:

1. Its target must already be in `by_id`: present **earlier in the supplied sequence**, not merely somewhere in the database.
2. Its target must not already be a key in `replacements`: no earlier correction in that sequence has superseded it.

Failure of either test raises `Correction must supersede an existing, active event`. This particular check does not consult the database, confirmation status, or `is_retired`. Scope, confirmation, cutoff, and ordering are the caller's responsibility. A chain can supersede its current leaf, but two corrections cannot supersede the same parent.

The projector follows replacement chains from each root and replays the final successor at the root's original position, preserving later events. Keeping historical roots is therefore essential to both validation and replay order.

## Fault in the context reader

`ai-service/infrastructure/postgres_narrative_repository.py`, `get_structured_context()`:

1. Loads confirmed scoped events with `chapter_number <= cutoff`, ordered by `narrative_order`, then ID (around lines 2617-2628).
2. Builds replacements and removes superseded parents to form `active_events` (around lines 2630-2642).
3. Selects transitions referencing active events or allowed facts.
4. Constructs `proj_events` from **active_events**, retaining the correction's `supersedes_id` (around line 2707).
5. Calls `project()` and catches its exception, logs the warning, and sets `state_by_entity = {}` (around lines 2720-2729).

At cutoff 16+, step 2 removes `86517f35-f6b5-58f7-9de7-a4cc9d3717a5`. Step 4 still includes `c77d62c0-ed7f-4048-86b7-afa9620c20b9` pointing to that removed event. The projector correctly rejects this incomplete input. This is a mismatch between the reader and projector contracts, not evidence of corrupt author history.

## Likely origin: author correction and approval

The older dump contains the accepted correction proposal with the same ID as the correction event. Its payload has `source_type: author`, `supersedes_id`, and the original chapter. It belongs to dependency group `3670f541-2c78-454a-b14b-2d05a304693a` and analysis run `971ab31e-5e52-4558-8c50-2efb8e53dfb9` (`proposal_batch`, `legacy-v1`). The run remains marked pending despite accepted proposals; that marker alone is not evidence that projection failed.

The event proposal and replacement transition both have acceptance receipts at 2026-11-18 01:50:12.851015 UTC:

- Event decision: `f29fbf77-d8e6-44d0-b97e-fba1f35f8991`
- Transition decision: `36537f64-e416-41e0-9c12-f44985751191`

This matches the current author workflow: `AuthorMemoryPanel.tsx` calls `correctMemoryEvent()`, which posts to `/story-brains/{brain_id}/events/{event_id}/corrections`; `NarrativeApplicationService.propose_event_correction()` creates a pending author correction plus transition proposals; review acceptance materializes them. The evidence strongly supports that workflow, although a dump cannot distinguish a browser action from an API client using the same endpoint.

Both event rows have column `source_type = AI`, but that does not contradict author correction: the PostgreSQL acceptance materializer hardcodes that column to `AI` while preserving the author marker in the event metadata. Do not infer AI generation solely from that column.

A projection rebuild reads history and rewrites derived states/relationships (`_projection_inputs()`, `_persist_projection()`, around lines 1276-1335); it does not create this correction. No event-supersession migration was found in the inspected migrations; `0010_fact_supersession.py` concerns facts. There is no affirmative evidence that a rebuild or migration created this edge, and the acceptance receipts provide a more direct explanation. Exact deployment history was not reconstructed.

## Writing-context effect

| Chapter cutoff | This correction's lineage check |
| --- | --- |
| 1-15 | Passes: correction and target not yet in scope |
| 16-17 | Fails after reader prefiltering |
| 18-19 | Same failure as the supplied logs |
| 20 onward | Continues to fail while this correction remains in scope |

The cutoff is the value passed to `get_structured_context()`. It is not necessarily an independently inferred next-chapter number; callers should be assessed by the cutoff they supply.

The reader loses **all projected dynamic state**, including unaffected entities and fact-derived transition state, because the failure replaces the entire map with `{}`. It does not erase stored events, transitions, or materialized current-state rows. The context can still contain approved entities/profiles, facts/rules, and active recent events, subject to their ordinary filters and budgets. Entity output falls back to static status/location (or `Alive`/`Unknown` defaults); last-seen event location can also be used. These fallbacks can conceal missing dynamic state and give writing generation stale or incomplete continuity information.

The no-cutoff branch reads `current_entity_states` instead of doing this replay, so this specific failure path does not apply there. A successful global rebuild can coexist with chapter-scoped context failure.

## Verification and limits

- Parsed both COPY event histories and compared all 48 decoded scoped rows: identical.
- Checked every cutoff 1 through 21 in both dumps, using the reader's confirmation filter and ordering.
- Called the actual imported `domain.projection.project()` for every cutoff with event objects and empty entities/facts/transitions, isolating event-lineage behavior. Complete candidate history passes; reader-prefiltered history raises the exact logged error for every tested cutoff 16-21 and passes 1-15. Assertions enforced both outcomes.
- This is a focused lineage reproduction, not a full state replay: transition values, locked facts, relationships, and downstream model output were not validated. Raw event ordering was also inspected for missing parents and competing corrections; none were found.
- No running PostgreSQL, Docker, live UI, or deployed service was used. No code fix was applied: completing a safe fix requires repository-level regression coverage beyond this investigation.

## Recommendation

**Fix the code; retain the accepted author history.** Pass the complete ordered, confirmed, cutoff-scoped candidate event history to the projector. Keep `active_events` for recent-event output and participant routing. Review transition selection alongside that change: the projector is designed to validate historical transitions and apply only the effective successor's transitions, so align it with the full-history rebuild contract while retaining the temporal and fact scope filters. Do not simply strip `supersedes_id` from active events: that bypasses lineage validation and can replay a correction at its appended position rather than the original root position.

Add a PostgreSQL structured-context regression with a chapter-16 root and accepted successor, checking cutoffs 15, 16, 18, and 19 and comparing the dynamic result with the intended as-of projection. Include a later event affecting the same attribute to detect replay-order regressions; include a correction chain and malformed/forked lineage to preserve rejection behavior. The in-memory structured-context reader also passes active events to the projector and needs the same contract review. Existing global rebuild/correction tests do not by themselves exercise this PostgreSQL cutoff path.

Risks of the code change: exposing genuinely malformed histories currently hidden by filtering, widening transition validation, and accidentally including future-chapter transitions if temporal scope is lost. Preserve fail-closed behavior for invalid histories and test cutoff isolation. A rebuild may be useful after a separate derived-state problem is established, but it cannot fix this reader prefilter bug.

**Author UI action is not a remedy.** Correcting the current successor creates another supersession edge and leaves the reader contract broken. Correcting the old parent is rejected as already superseded. Re-accepting, retiring unrelated memory, or rebuilding adds work without addressing the cause.

**Data repair is not indicated by these dumps.** Deleting the correction, clearing its supersedes link, rejecting accepted history, or changing its chapter would discard approved intent/provenance or alter replay order and continuity. Such edits could affect transitions and derived/semantic memory references. Reserve audited, backed-up repair for independently proven malformed history; none was found for this edge. No repair SQL is proposed or executed.
