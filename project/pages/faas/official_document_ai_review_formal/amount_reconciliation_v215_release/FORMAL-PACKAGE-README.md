Official document review v215, 2026-12-18

Reconcile explicit monetary equations against authored table cells, and
review monetary roles using compact, source-bound context. No schema change.

Official document review v214, 2026-12-17

Project long W5 attachment edits onto verified word spans.

Official document review v213, 2026-12-17

W5 presents whole words and validates the displayed replacement.

Official document review v212, 2026-12-17

B2 flags uploads without a body attachment list for manual review.
Additional supporting files alongside a matched list remain allowed.

Official document review v211, 2026-12-15

This release builds on the v210 formal source and retains the existing
rule catalogue, source fields, form mapping and approval routes.

interval_repetition.py recalls identical non-adjacent Han spans within one
authored clause, paragraph and table cell. Server offsets bind both copies
to one snapshot. A second independent semantic check must agree on a defect
before a W5 yellow finding can be generated. Different valid deletion choices
may describe the same defect. Competing approved spellings at that site are
separately checked. Ordinary spelling evidence, adjacent repetition safeguards
and unrelated edits remain independent.

If the two reviewers disagree, an optional third reading can clear a
normal construction only by grounding two separate phrases in the exact
source. Disagreement alone cannot introduce a warning. If an insertion
competes with two adjacent words already validated on the same snapshot,
compare their literal form and the exact edited form. A comparison alone
cannot promote an unconfirmed insertion. No word-list exception is used.

The omission pass retries only unresolved inputs within its existing call
budget. Both checks record bounded diagnostics and preserve incomplete states.
The deployment package must include interval_repetition.py alongside the
existing top-level Python modules. For regression use Python unittest discovery
with both existing history replay fixture paths. Synthetic workflow testing
uses an isolated runtime configuration outside this directory.
