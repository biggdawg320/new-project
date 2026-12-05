"""An adoption upgrade must not consume the ticket's authoring budget."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("governance_check_budget", ROOT / "scripts/governance_check.py")
GOVERNANCE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = GOVERNANCE
SPEC.loader.exec_module(GOVERNANCE)

POLICY = {"maxImplementationFiles": 2, "maxAffectedComponents": 1,
          "publicInterfacePaths": [], "dependencyManifestPaths": []}
DELIVERY = {"budgets": {"maxImplementationFiles": 2, "maxAffectedComponents": 1,
                        "maxPublicInterfaceChanges": 0, "maxRuntimeDependencies": 0},
            "runtimeDependencies": []}


def check(tmp_path: Path, implementation: list[str], managed: list[str]) -> list[str]:
    root = tmp_path / "repo"
    (root / ".governance").mkdir(parents=True)
    if managed:
        (root / ".governance/manifest.lock.json").write_text(
            json.dumps({"schema": "new-project.adoption-lock/v1",
                        "managedFiles": {path: "0" * 64 for path in managed}}),
            encoding="utf-8")
    report = GOVERNANCE.Report(root)
    record = SimpleNamespace(directory=root / "project/ticket-001")
    GOVERNANCE.check_actual_delivery_budget(
        POLICY, DELIVERY, record, list(implementation), {"component"}, False, False, report,
    )
    return [finding.code for finding in report.findings]


def test_managed_files_do_not_consume_the_authoring_budget(tmp_path):
    managed = [".governance/governance_check.py", "project/new-ticket.sh",
               ".githooks/pre-push", "pyproject.toml", "AGENTS.md"]
    assert check(tmp_path, managed, managed) == []


def test_authored_files_still_count(tmp_path):
    managed = [".governance/governance_check.py", "pyproject.toml"]
    implementation = managed + ["src/module.py", "tests/test_module.py", "src/extra.py"]
    assert "GOV-BUDGET-001" in check(tmp_path, implementation, managed)


def test_without_a_lock_the_budget_is_unchanged(tmp_path):
    assert "GOV-BUDGET-001" in check(tmp_path, ["a.py", "b.py", "c.py"], [])
