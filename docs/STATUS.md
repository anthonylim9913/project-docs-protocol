# STATUS

*Last updated: 2026-12-14*

## Current phase

**v0.7.0 is the latest public tag. Release tooling is on `main`, untagged.**
Doctor remains 1.9.1 and both companions 0.2.2 with unchanged registered
`sha256v2:` identities.

Since the tag, `main` gained a one-command release check
(`scripts/release-check.py`), an optional privacy scan with a sample pre-push
hook (`scripts/leak-scan.py`, scope in D-0045), and CI on pinned Linux and
macOS images with a weekly run. Two independent reviews asked for repairs
before the merge; hosted CI then passed on all four jobs (CHANGELOG
2026-11-26, four entries).

Branch `improve/session-continuity` adds a read-only `scripts/session-context.py`
handoff packet, a Doctor warning for owed delegated register fragments and a
corrected LG-0052 note. The independent review found and the branch repaired
two context-state edge cases. The full local suites measure 505 core, 123
research and 118 Architect tests, 746 in total. `main` is unchanged while the
branch awaits re-review.

## In flight

`LEDGER.md` is authoritative: 5 OPEN, 0 VERIFYING; 8 archived rows, no P0/P1.

The continuity branch is in flight pending the draft pull request and an
independent review. No release or merge is approved.

## Blocked

*No items.*

## Deferred

| Item | Deferred to | Reason |
|---|---|---|
| LG-0044 stage 2 | separate follow-up | self-approval gap, D-0029 |
| LG-0049 and LG-0053 | wave B | supplied passages and cache refusal, D-0030 |
| LG-0048 | wave C | registry pointer, D-0031; release registry gate applies |
| LG-0060 | separate test repair | temporary fixtures can inherit parent registers |
| Compaction procedure in Mode 3 | after a dry run | D-0005 |
| Full CommonMark/GFM conformance | separate scope | bounded syntax is intentional |
| External wiring re-sync | each project's next Close | missing current clauses WARN |

## Next

1. Run the final branch release gate, push `improve/session-continuity` and open a draft pull request.
2. Have an independent reviewer inspect the exact branch commit and repair any actionable findings.
3. Owner decides whether to merge after the review and green gate; do not merge automatically.
4. LG-0044 stage 2 and LG-0060, followed by waves B and C.
5. Decide whether the Doctor limits in the v0.7.0 entry need ledger rows.

## Open questions (owner)

*No open questions.*
