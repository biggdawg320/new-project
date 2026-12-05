"""A legacy lease repositoryRef is migrated without touching anything else."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "migrate_legacy_lease_repository_ref",
    ROOT / "scripts/migrate_legacy_lease_repository_ref.py",
)
MIGRATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATE)


def lease(ticket: str, repository: str) -> dict:
    return {
        "schema": "wellmanifest.change-lease/v1", "leaseId": f"allocation-{ticket}",
        "repositoryRef": repository, "targetBranch": "main", "ticketId": ticket,
        "workstream": "governance", "scopeHash": "1" * 64,
        "branchRef": f"refs/heads/ticket/{ticket[7:]}-fixture",
        "worktreeId": f"{ticket}--fixture", "ownerActor": "agent:fixture",
        "ownerSession": "session-fixture", "phase": "claimed", "leaseRevision": 3,
        "fencingToken": 4, "issuedAt": "2026-01-01T00:00:00Z",
        "expiresAt": "2099-01-01T00:00:00Z", "heartbeatAt": "2026-01-01T00:00:00Z",
        "headSha": None, "pullRequest": None, "validatorRunId": None,
        "publicationFrozen": False, "planHash": "2" * 64,
        "previousReceiptRef": None, "eventSequence": 7,
    }


def target(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".subactor/leases").mkdir(parents=True)
    (root / ".subactor/leases/ticket-001--fixture.json").write_text(
        json.dumps(lease("ticket-001", "repair-agent")))
    (root / ".subactor/leases/ticket-002--fixture.json").write_text(
        json.dumps(lease("ticket-002", "subactor/repair-agent")))
    return root


def test_plan_only_reports_the_legacy_lease(tmp_path):
    rows = MIGRATE.plan(target(tmp_path), "subactor/repair-agent")
    assert [row["ticket"] for row in rows] == ["ticket-001"]
    assert rows[0]["before"] == "repair-agent" and rows[0]["after"] == "subactor/repair-agent"


def test_apply_rewrites_only_the_repository_ref_and_journals(tmp_path):
    root = target(tmp_path)
    rows = MIGRATE.plan(root, "subactor/repair-agent")
    journal = MIGRATE.apply(root, "subactor/repair-agent", rows)
    assert journal is not None and journal.is_file()
    migrated = json.loads((root / ".subactor/leases/ticket-001--fixture.json").read_text())
    assert migrated["repositoryRef"] == "subactor/repair-agent"
    assert (migrated["ownerActor"], migrated["ownerSession"]) == ("agent:fixture", "session-fixture")
    assert (migrated["leaseRevision"], migrated["fencingToken"]) == (3, 4)
    assert migrated["phase"] == "claimed"
    untouched = json.loads((root / ".subactor/leases/ticket-002--fixture.json").read_text())
    assert untouched["repositoryRef"] == "subactor/repair-agent"
    recorded = json.loads(journal.read_text())
    assert recorded["schema"] == "new-project.lease-repository-migration/v1"
    assert [entry["ticket"] for entry in recorded["entries"]] == ["ticket-001"]


def test_the_migration_is_idempotent(tmp_path):
    root = target(tmp_path)
    rows = MIGRATE.plan(root, "subactor/repair-agent")
    MIGRATE.apply(root, "subactor/repair-agent", rows)
    assert MIGRATE.plan(root, "subactor/repair-agent") == []
    assert MIGRATE.apply(root, "subactor/repair-agent", []) is None


def test_symlinked_leases_are_ignored(tmp_path):
    root = target(tmp_path)
    link = root / ".subactor/leases/ticket-003--fixture.json"
    link.symlink_to(root / ".subactor/leases/ticket-001--fixture.json")
    assert [row["ticket"] for row in MIGRATE.plan(root, "subactor/repair-agent")] == ["ticket-001"]


def test_cli_rejects_a_non_canonical_repository(tmp_path, capsys):
    code = MIGRATE.main(["--target-root", str(target(tmp_path)), "--repository", "repair-agent"])
    assert code == 2
    assert "canonical owner/name" in capsys.readouterr().err


def test_cli_plan_and_apply_report_the_journal(tmp_path, capsys):
    root = target(tmp_path)
    assert MIGRATE.main(["--target-root", str(root), "--repository", "subactor/repair-agent",
                         "--json"]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["mode"] == "plan" and planned["journal"] is None
    assert MIGRATE.main(["--target-root", str(root), "--repository", "subactor/repair-agent",
                         "--apply", "--json"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied["mode"] == "apply" and applied["journal"].endswith(".json")
    assert len(applied["leases"]) == 1
