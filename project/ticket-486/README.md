# Ticket 486: Treat an exact legacy Wellman scaffold manifest as no ticket contract in the worktree overlap audit

- **ID**: ticket-486
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Utworzono**: 2026-12-04

## Cel i Zakres
Fixes #692. During the first adoption of a repository that still has the legacy
Wellman scaffold manifest (`{"schema":"wellmanifest.manifest/v1","standard":{...}}`),
`active_statuses()` in `scripts/worktree_overlap_check.py` read the primary checkout's
manifest, found no `ticket` key and raised `GOV-WORKTREE-OVERLAP-003`. The adoption
commit could therefore never pass the pre-commit hook (observed in maskservice/viewer
ticket-17407, which needed an owner commit).

Scope: an exact `wellmanifest.manifest/v1` manifest **without** a `ticket` key is
treated like an absent manifest (no ticket scopes; physical dirty-path protection
still applies). Unreadable JSON and a present but malformed `ticket` contract still
fail closed. Paths: `scripts/worktree_overlap_check.py`, `tests/worktree-overlap.test.sh`.

## Kryteria Odbioru (Acceptance Criteria)
- [x] AC-01: A linked adoption worktree of a primary with the exact scaffold manifest is audited without `GOV-WORKTREE-OVERLAP-003` (regression case in `tests/worktree-overlap.test.sh`; it fails on the previous checker and passes now).
- [x] AC-02: A manifest that declares a malformed `ticket` contract still yields `GOV-WORKTREE-OVERLAP-003`.
- [x] AC-03: The full `tests/worktree-overlap.test.sh` suite passes.

## Ryzyka i Uwagi
- Fail-open risk: the exemption is limited to the exact legacy schema with no `ticket` key; any other manifest shape keeps the fail-closed path, and dirty-path overlap (`GOV-WORKTREE-OVERLAP-001`) is unaffected.

## Granica katalogu

Ten katalog przechowuje minimalny kontrakt i opcjonalne decyzje. Surowe logi
pozostają poza śledzonym repozytorium; Git zapisuje tylko skrót wyniku i
referencję do receiptu. Kod wykonywalny, skrypty badawcze i testy należą do
zwykłych katalogów źródłowych, nie do `project/ticket-486/`.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 52/100 |
| Complexity | M |
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
