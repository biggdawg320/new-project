# Ticket 483 — Accept a root-anchored Subactor ignore in first bootstrap

- **ID**: ticket-483
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Utworzono**: 2026-11-30

## Outcome

First bootstrap can qualify a committed `/.subactor/` rule using the existing exact-state ignore plan. This is the root ignore spelling used by SHS and the host worktree policy.

SESSION_EXECUTION_AUTHORIZATION: the user requested continued implementation and protected merging of the SHS changes. The installer fix is a prerequisite to that delivery.

## Acceptance criteria

- [x] AC-01. Real Git accepts both literal spellings. The projection preserves the original ignore bytes and makes only the two managed root files trackable under the previously ignored root directory.
- [x] AC-02. Pattern aliases and exclusions from other sources remain subject to the existing refusal. Nested ignore behavior remains consistent with the original rule.

## Risk and rollback

Bootstrap still requires a reviewed exact-state plan. Reverting the commit restores the previous allowlist.

## Evidence

The new Git regression reproduced the installer refusal before the fix. All 22 tests in `tests/bootstrap_ignore_plan_test.py` passed after the fix. Local governance passed.
