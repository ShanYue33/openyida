v207 formal release candidate, published on 2026-11-30 as
`official-document-ai-review-2026-11-30-v207-punctuation-detail-scoping-formal`.

Based on the live v206 package. The release routes punctuation-only W5 findings
to punctuation handling, suppresses disabled paired-symbol findings, and keeps
multiple text corrections from the same sentence separate only when each
candidate can be matched to unique review evidence. Ambiguous mappings remain
unverified and duplicate findings at the same location are not counted twice.

The release does not backfill existing business results or operate human
approval tasks. See the repository root
`当前最大成功版本与同应用表单迁移手册.md` for the deployment anchor, acceptance
scope, rollback point, and evidence locations.
