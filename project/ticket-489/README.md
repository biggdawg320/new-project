# Ticket 489: release new-project 0.20.170 with the adoption-upgrade budget and lease migration

- **ID**: ticket-489
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Utworzono**: 2026-12-05

## Cel i Zakres
{Jasny opis celu biznesowego i zakresu prac}

## Kryteria Odbioru (Acceptance Criteria)
- [ ] AC-01: {Kryterium 1}
- [ ] AC-02: {Kryterium 2}

## Ryzyka i Uwagi
- Risk 1: {Opis ryzyka i mitygacja}

## Granica katalogu

Ten katalog przechowuje minimalny kontrakt i opcjonalne decyzje. Surowe logi
pozostają poza śledzonym repozytorium; Git zapisuje tylko skrót wyniku i
referencję do receiptu. Kod wykonywalny, skrypty badawcze i testy należą do
zwykłych katalogów źródłowych, nie do `project/ticket-489/`.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 64/100 |
| Complexity | L |
| Estimated effort | 68 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->

## Acceptance criteria

- [x] AC-01. The four declarations agree on 0.20.170 and CHANGELOG covers ticket-487 and ticket-488.
- [x] AC-02. Version-parity and release-authentication tests pass and the gate is green.
