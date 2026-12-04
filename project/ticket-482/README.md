# ticket-482: Make scheduled-scan re-verification idempotent and treat pending runs as in-flight rather than failed required checks

- **ID**: ticket-482
- **Owner**: agent:coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION

## Goal and scope

Scheduled reconcile reuses fresh terminal verification receipts for unchanged head/base within TTL, treats in-flight runs as pending rather than failed required checks, and records distinct diagnostics with recalculable evidence timestamps.

SESSION_EXECUTION_AUTHORIZATION: validated native ticket PLF-31096; Willman request 7974431a-0602-4fc1-8ddf-1aedd1c8219e; protected publication only.

## Acceptance criteria

- [x] AC-01: Scheduled reconcile reuses fresh terminal verification receipts/status for unchanged (head, base) within TTL instead of re-running full verification.
- [x] AC-02: Pending, queued, or missing required-check observations are interpreted as in-flight / not yet observed rather than synthesized as FAIL.
- [x] AC-03: Blocked reports distinguish in-flight re-verification, unobserved head/base, and terminal failure with recalculable status timestamps.
- [x] AC-04: Test fixtures verify unchanged head/base re-run, stale observation, in-flight pending window, and terminal failure.
- [x] AC-05: Exact-head freezing, required check contexts, and independent approval/merge boundaries remain strictly enforced without weakening.

## Evidence

- `docs/information/local-ci-publication.md`: updated standard defining scheduled-scan re-verification idempotence, TTL receipt reuse, non-synthetic failure check interpretation, and structured diagnostics.
- `tests/scheduled_scan_reconciliation_test.py`: unit test fixtures verifying gate idempotence, in-flight pending interpretation, stale observations, terminal failure, and structured diagnostic evidence.
- `tests/local-ci-publication.test.sh`: test suite passing with assertions verifying policy definitions and execution of scheduled-scan reconciliation test suite.
