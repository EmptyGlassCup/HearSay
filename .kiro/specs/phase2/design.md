# Phase 2 — Justification-based Truth Maintenance System (JTMS)

> Documented after the fact. The binding contract for this phase was the "Correctness
> properties" section of `protocol.md` (steering) — the ten properties, of which six are the
> JTMS properties implemented and tested here.

Owner: [HUMAN]. The mathematical core of the project; written line by line by the developer,
with Kiro explaining the least-fixed-point model, reviewing, and co-designing the tests.

## Goal
Track which claims are believed (IN) vs ghosted (OUT) given claims, justifications, and
retractions — so that retracting a premise cascades automatically to everything that
depended on it.

## Data model (`tms/jtms.py`)
- `Claim` (frozen): `id`, `text`, `kind`.
- `Justification` (frozen): `id`, `conclusion`, `premises` (tuple).
- `JTMS`: dicts of claims and justifications keyed by id (O(1) lookup), plus sets of
  retracted claim / justification ids.

## The labeling rule (`in_set`)
A claim is IN iff it is an unretracted raw premise (no active justification concludes it),
OR it has at least one active justification whose premises are all IN. Computed as a
**least fixed point**: seed with raw premises, then repeatedly add any claim whose
justification is satisfied, until nothing changes. This definition handles cycles correctly
(a self-supporting loop never bootstraps itself IN) and makes retraction a pure recompute.

Design decisions:
- Retraction is **permanent** (no un-retract). A ghosted claim revives only when a NEW
  justification with all-IN premises is added — keeping the event log append-only. (This
  revised the originally-worded "revival" property; see `protocol.md`.)
- Methods take string ids (not whole objects) for retraction, and validate references:
  `add_justification` rejects dangling premises/conclusions.
- `in_set` is a pure read; it never mutates state.

## Correctness properties (property-based tests, `tests/test_jtms.py`, Hypothesis)
1. Soundness — every IN claim is a raw premise or has a justification with all premises IN.
2. Completeness — IN set equals an INDEPENDENT naive from-scratch oracle (catches silently
   missing claims).
3. Incremental = batch — N/A: `in_set` always recomputes from scratch (no incremental mode).
4. Order independence — same assertions/retractions in any order give the same IN set.
5. Revival — permanent-retraction semantics (above), tested with hand-built cases.
6. No self-support — cyclic justifications alone never make claims IN.

A composite Hypothesis strategy generates random valid JTMS instances (claims, reference-safe
justifications, retractions). Property 2's oracle is deliberately written differently from
`in_set` so agreement is a real correctness result, not a tautology.
