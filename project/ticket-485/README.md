# ticket-485: Add read-only adoption-drift reporting and warning thresholds to fleet_report.py

- **ID**: ticket-485
- **Owner**: agent:coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION

## Goal and scope

Deliver a read-only adoption-drift workspace report with warning thresholds in scripts/fleet_report.py, documentation in docs/information/adoption-drift.md and docs/README.md, and fixture tests in tests/fleet-report.test.sh.

SESSION_EXECUTION_AUTHORIZATION: validated native ticket PLF-32085; Willman request 701c3a22-ceb1-4810-9752-6afdf8db97cf; protected publication only.

## Acceptance criteria

- [x] AC-01: scripts/fleet_report.py provides a read-only adoption-drift report over workspace repositories showing repository, installed version, published version, releases behind, and drifted managed files
- [x] AC-02: scripts/fleet_report.py supports configurable warning thresholds (defaulting to >10 releases behind) to flag stale adopters without modifying any repository
- [x] AC-03: docs/information/adoption-drift.md documents the adoption-drift report, warning thresholds, and read-only scope per wellmanifest/docs, and docs/README.md links to it
- [x] AC-04: tests/fleet-report.test.sh verifies adoption-drift on a multi-version fixture with at least two repositories at different standard versions and warning threshold triggers
- [x] AC-05: bash tests/fleet-report.test.sh and ./project/governance-check.sh --actor agent pass

## Evidence

- `scripts/fleet_report.py`: added `--mode adoption-drift`, `--warn-releases-behind` (default `10`), `build_adoption_drift_report`, and `render_adoption_drift` (`wellmanifest.adoption-drift/v1`, `readOnly: true`).
- `docs/information/adoption-drift.md` and `docs/README.md`: documented the `adoption-drift` contract, warning thresholds, read-only scope, and 2026-11-04 `maskservice/*` baseline context.
- `tests/fleet-report.test.sh`: verified multi-version `adoption-drift` JSON/text output, default (`>10`) and custom warning thresholds, and `managedFiles` digest drift.
- Verification: `bash tests/fleet-report.test.sh` and `./project/governance-check.sh --actor agent` passed.
