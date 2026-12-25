# V220 R3 共用审查正式版

R3 对有唯一行列证据的整行汇率引文复用已核准的计算结果。

R2 在汇率复算时区分折算方向说明与调整条件，按原币列核验完整货币单位。

基于 V219 R4，复用文字证据投影、独立复核状态、金额台账及 W5 窗口管理。正式版已完成离线回放与专用流程验收。

以下为历史版本说明。

Official document review v218 R3 formal, 2026-12-21

Integrates the v216 table-only F5 closing evidence into v217. The editor
transport preserves literal text and shares source alignment with table checks.
Interval repetitions compare approved punctuation insertions, retrieve bounded
single-character candidates with numeric context or literal hints, and distinguish
cell paragraphs. Long omission reviews adapt proposal batches within the same
call budget. Identical verified closing punctuation edits count once. Successful
coverage diagnostics and incomplete display notices are persisted consistently.

Formal release. Configuration is inherited from v217; real AI acceptance
uses a separate dedicated runtime configuration and result-only operations.
The R2 build also preserves the same review coverage receipt for result-only
maintenance, including reviews with no monetary calculation.
R3 preserves an explicit separator between HTML table cells and reuses proved
ledger operand/result positions to prevent a redundant unequal-amount claim
from overriding an already reconciled arithmetic relationship.

Official document review v217 candidate, 2026-12-21

Based on the verified v215 release. The existing reconciliation ledger now
checks explicit original equations within individual body paragraphs and table
cells, together with the existing table relations. The original formula guard
uses the same snapshot-bound cached result. Arithmetic uses exact fractions
and verified unit scales. Ambiguous rounding, unsupported units, and
unverified source positions remain pending. The existing K3 result, source
boundary, risk count and pending receipt are shared by both kinds of relation.
No additional model request is needed for a proved direct equation.
Source-positioned W5 numeric replacement proposals that match the exact
verified result of a ledger equation also reuse it, including a numeric cell
inside a longer row quote. Other text edits retain their usual evidence check.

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
