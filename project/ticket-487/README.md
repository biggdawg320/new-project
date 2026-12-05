# Ticket 487: allow deleting an already merged ticket ref without a live writer lease

- **ID**: ticket-487
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Utworzono**: 2026-12-05

## Cel i Zakres

`.githooks/pre-push` przepuszcza każdy ref ticketowy przez `writer-check`, także
gdy push **usuwa** gałąź. Po scaleniu PR i rozliczeniu delivery (worktree
usunięty, lease `released`) nie istnieje już żaden rejestrowany worktree, więc
checker kończy się `GOV-CHANGE-LEASE-001` i usunięcie scalonej gałęzi jest
niemożliwe bez `--no-verify`. Deletion nie zmienia treści delivery, więc fence
ma zależeć od stanu dostawy: żywy writer nadal jest wymagany; zakończona dostawa
(scalona do deklarowanej gałęzi docelowej) pozostaje usuwalna.

## Kryteria Odbioru (Acceptance Criteria)
- [ ] AC-01: `writer-check --operation delete --sha <tip>` dopuszcza usunięcie refu, którego tip jest już w deklarowanej gałęzi docelowej, i odrzuca ref niezmergowany kodem `GOV-CHANGE-LEASE-004`.
- [ ] AC-02: Usunięcie refu przy żywym lease nadal wymaga tożsamości writera (`GOV-CHANGE-LEASE-002` dla innej sesji), a `--operation push` zachowuje dotychczasowe zachowanie.
- [ ] AC-03: `pre-push` przekazuje deletion jako `--operation delete --sha <remote tip>`; testy hooka i checkera przechodzą, bundled copy jest zsynchronizowany.

## Ryzyka i Uwagi
- Risk: osłabienie fence'u dla deletion — mitygacja: brak żywego lease wymaga potwierdzonej ancestry do deklarowanej gałęzi docelowej; reszta nadal fail-closed.

## Granica katalogu

Ten katalog przechowuje minimalny kontrakt i opcjonalne decyzje. Surowe logi
pozostają poza śledzonym repozytorium; Git zapisuje tylko skrót wyniku i
referencję do receiptu. Kod wykonywalny, skrypty badawcze i testy należą do
zwykłych katalogów źródłowych, nie do `project/ticket-487/`.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 68 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
