# Ticket 484 — Prepare new-project 0.20.169 for first adoption

- **ID**: ticket-484
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Utworzono**: 2026-11-30

## Outcome

Prepare the next immutable standard release so SHS can adopt its merged fix for a root-anchored Subactor ignore rule.

SESSION_EXECUTION_AUTHORIZATION: the user requested continued SHS implementation and protected merging. The release preparation is a prerequisite to applying the independently merged installer fix.

## Acceptance criteria

- [x] AC-01. The four version declarations agree on 0.20.169 and the changelog covers the merged changes since 0.20.168.
- [x] AC-02. Release-authentication tests and the governance gate pass before the preparation PR is opened.

Publishing a tag and GitHub Release requires the independently merged preparation commit and the documented clean-checkout verification.

## Evidence

The version-consistency check and the release authentication test passed. The protected PR gate checks the exact staged candidate.
