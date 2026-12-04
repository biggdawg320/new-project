#!/usr/bin/env python3
"""Report how far each adopter has drifted from the published standard.

Every fact here already exists in the workspace: the adoption lock names the
version and revision an adopter accepted, the managed digests say whether its
copy is intact, and its workflows say whether anything runs the gate. Nothing
collects them, so a fleet spread across five minor versions looks healthy from
inside any single repository.

Read-only. Run from the workspace root that holds the repositories. Use
``--recursive`` for an organization checkout containing nested repositories.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HUB = "new-project"
DEFAULT_WARN_RELEASES_BEHIND = 10
# The validator holds its own per-repository check names. required-checks.json
# names it an external consumer that must read from the repository, so any
# disagreement means the declared source of truth and the operational one have
# drifted apart -- and the consumer is usually the accurate side.
DEFAULT_VALIDATOR_REGISTRY = (
    Path.home() / "github/subactor/validator-agent/config/direct-pr-registry.json"
)
GATE_MARKERS = ("governance_check.py", "governance-check.sh", "governance-check.bat")
HOST_CONTRACT = ".governance/agent-hosts.json"
BASELINE_PACKS = (
    "wellmanifest/new-project",
    "wellmanifest/git-lifecycle",
    "wellmanifest/worktrees",
    "wellmanifest/merge",
    "wellmanifest/validation-attestation",
    "wellmanifest/ticket-lifecycle",
    "wellmanifest/logs",
    "wellmanifest/docs",
)
SKIPPED_DIRS = {
    ".git", ".worktrees", "worktrees", ".subactor", ".deployments",
    "node_modules", ".venv", "venv", "db", "postgres-data", "data_new",
}


def excluded_repository(root: Path, workspace: Path) -> bool:
    """Exclude operational and historical trees from an active-fleet scan."""
    try:
        parts = root.relative_to(workspace).parts
    except ValueError:
        return True
    return any(
        part in {".rescue", "archive"} or "retired" in part
        for part in parts
    )


def git(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, check=False, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def released_versions(hub: Path) -> list[str]:
    """Published tags, newest first, so 'releases behind' is a real number."""
    raw = git(hub, "tag", "--list", "v*", "--sort=-v:refname") or ""
    return [line[1:] for line in raw.splitlines() if re.fullmatch(r"v[0-9.]+", line)]


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def repository_name(root: Path) -> str | None:
    url = git(root, "remote", "get-url", "origin")
    if not url:
        return None
    match = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?$", url)
    return match.group(1) if match else None


def digest_drift(root: Path, lock: dict[str, Any]) -> list[str]:
    drifted = []
    for relative, expected in lock.get("managedFiles", {}).items():
        path = root / relative
        if not path.is_file():
            drifted.append(f"{relative}:MISSING")
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            drifted.append(f"{relative}:DRIFT")
    return drifted


def gate_workflows(root: Path) -> list[str]:
    directory = root / ".github/workflows"
    if not directory.is_dir():
        return []
    found = []
    for workflow in sorted(directory.glob("*.y*ml")):
        try:
            text = workflow.read_text(encoding="utf-8")
        except OSError:
            continue
        if any(marker in text for marker in GATE_MARKERS):
            found.append(workflow.name)
    return found


def wellman_binding(root: Path) -> bool:
    """Observe a declared wellman runtime without executing repository code."""
    candidates = [
        root / "pyproject.toml",
        root / "requirements.txt",
        root / "requirements-dev.txt",
        root / "uv.lock",
        root / ".githooks/pre-commit",
        root / ".governance/standard_pack_check.py",
    ]
    workflow_dir = root / ".github/workflows"
    if workflow_dir.is_dir():
        candidates.extend(sorted(workflow_dir.glob("*.y*ml")))
    for path in candidates:
        try:
            if path.is_file() and re.search(r"\bwellman\b", path.read_text(encoding="utf-8")):
                return True
        except OSError:
            continue
    return False


def baseline_observation(root: Path) -> dict[str, Any]:
    """Return only filesystem observations needed for the baseline rollout."""
    adoption = load_json(root / ".governance/standard-adoption.json")
    records = adoption.get("adoptions", []) if isinstance(adoption, dict) else []
    adopted = {
        record.get("id") for record in records
        if isinstance(record, dict) and isinstance(record.get("id"), str)
    }
    missing = [pack for pack in BASELINE_PACKS if pack not in adopted]
    worktree_projection = (
        (root / ".governance/worktrees.schema.json").is_file()
        and (root / ".governance/worktrees.lock.json").is_file()
    )
    ticket_carrier = (
        (root / "project/new-ticket.sh").is_file()
        and (root / "project").is_dir()
    )
    return {
        "adoptionMode": adoption.get("mode") if isinstance(adoption, dict) else None,
        "baselineMissing": missing,
        "wellman": wellman_binding(root),
        "worktrees": worktree_projection,
        "tickets": ticket_carrier,
    }


def required_checks_truth(root: Path, actual_repository: str | None) -> str:
    """The declared SSOT for check names is false when it describes another repo."""
    declaration = load_json(root / ".governance/required-checks.json")
    if declaration is None:
        return "absent"
    declared = declaration.get("repository")
    workflow = declaration.get("workflowFile")
    problems = []
    if actual_repository and declared and declared != actual_repository:
        problems.append(f"claims {declared}")
    if workflow and not (root / workflow).is_file():
        problems.append(f"no {workflow}")
    return "; ".join(problems) if problems else "true"


def validator_registry(path: Path | None) -> dict[str, list[str]]:
    """Absent or unreadable is not an error: the column reports 'unregistered'."""
    if path is None:
        return {}
    document = load_json(path)
    if not isinstance(document, dict):
        return {}
    return {
        name: entry.get("required_checks", [])
        for name, entry in document.get("repositories", {}).items()
        if isinstance(entry, dict)
    }


def checks_agreement(
    root: Path, repository: str | None, registry: dict[str, list[str]]
) -> str:
    if not repository or repository not in registry:
        return "unregistered"
    operational = registry[repository]
    declaration = load_json(root / ".governance/required-checks.json") or {}
    declared = declaration.get("requiredCheckNames")
    if declared is None:
        declared = [check.get("name") for check in declaration.get("requiredChecks", [])]
    return "agree" if sorted(declared or []) == sorted(operational) else "differ"


def inspect(
    root: Path,
    releases: list[str],
    registry: dict[str, list[str]],
    display_name: str | None = None,
) -> dict[str, Any] | None:
    lock = load_json(root / ".governance/manifest.lock.json")
    if lock is None:
        return None
    standard = lock.get("standard", {})
    version = standard.get("version")
    try:
        behind = releases.index(version) if version in releases else None
    except ValueError:
        behind = None
    repository = repository_name(root)
    return {
        "repository": display_name or root.name,
        "state": "adopted",
        "remote": repository,
        "version": version,
        "revision": (standard.get("sourceRevision") or "")[:8],
        "releasesBehind": behind,
        "digestDrift": digest_drift(root, lock),
        "gateWorkflows": gate_workflows(root),
        "hostContract": (root / HOST_CONTRACT).is_file(),
        "requiredChecks": required_checks_truth(root, repository),
        "checksVsValidator": checks_agreement(root, repository, registry),
        "baseline": baseline_observation(root),
        "tickets": (
            len(list((root / "project").glob("ticket-*")))
            if (root / "project").is_dir() else 0
        ),
    }


def classify(root: Path) -> str:
    """Three states, because 'not adopted' hides the dangerous middle one."""
    if (root / ".governance/manifest.lock.json").is_file():
        return "adopted"
    if (root / ".governance").is_dir() or (root / "AGENTS.md").is_file():
        return "claimed"  # follows the standard on paper, nothing pins it
    return "outside"


def repository_roots(workspace: Path, recursive: bool) -> list[Path]:
    if not recursive:
        return [
            child for child in sorted(workspace.iterdir())
            if child.is_dir() and not child.is_symlink()
            and not excluded_repository(child, workspace)
            and (child / ".git").exists()
        ]

    roots: list[Path] = []
    for current, dirs, files in os.walk(workspace, topdown=True, followlinks=False):
        current_path = Path(current)
        is_repo = ".git" in dirs or ".git" in files
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS and not d.startswith("."))
        if current_path == workspace:
            continue
        if excluded_repository(current_path, workspace):
            dirs[:] = []
            continue
        if is_repo:
            roots.append(current_path)
            dirs[:] = []
    return roots


def collect(
    workspace: Path,
    registry_path: Path | None = None,
    recursive: bool = False,
) -> dict[str, Any]:
    hub = workspace / HUB
    releases = released_versions(hub) if hub.is_dir() else []
    current = releases[0] if releases else None
    registry = validator_registry(registry_path)
    adopters: list[dict[str, Any]] = []
    claimed: list[str] = []
    outside: list[str] = []
    observations: list[dict[str, Any]] = []
    for child in repository_roots(workspace, recursive):
        # Symlinks alias a repository that is already listed under its real name.
        if child.is_symlink() or not child.is_dir() or child.name == HUB:
            continue
        if not (child / ".git").exists():
            continue
        display_name = (
            child.relative_to(workspace).as_posix() if recursive else child.name
        )
        state = classify(child)
        if state == "adopted":
            record = inspect(child, releases, registry, display_name)
            if record is not None:
                adopters.append(record)
                observations.append(record)
                continue
            state = "claimed"
        (claimed if state == "claimed" else outside).append(display_name)
        observations.append({
            "repository": display_name,
            "state": state,
            "remote": repository_name(child),
            "version": None,
            "baseline": baseline_observation(child),
        })
    return {
        "schema": "wellmanifest.fleet-report/v1",
        "currentStandard": current,
        "recursive": recursive,
        "repositories": sorted(observations, key=lambda item: item["repository"]),
        "adopters": adopters,
        "claimed": claimed,
        "outside": outside,
    }


def render(report: dict[str, Any]) -> str:
    current = report["currentStandard"] or "unknown"
    rows = report["adopters"]
    width = max((len(r["repository"]) for r in rows), default=10)
    lines = [
        f"wellmanifest fleet report — published standard {current}",
        "",
        f"{'repository':<{width}}  {'adopted':<8} {'behind':>6}  {'drift':<6} "
        f"{'gate in CI':<12} {'hosts':<6} {'vs validator':<13} required-checks",
        "-" * (width + 60),
    ]
    for row in rows:
        behind = "current" if row["releasesBehind"] == 0 else (
            str(row["releasesBehind"]) if row["releasesBehind"] is not None else "?"
        )
        drift = "ok" if not row["digestDrift"] else f"{len(row['digestDrift'])}!"
        gate = ",".join(row["gateWorkflows"]) or "-"
        hosts = "yes" if row["hostContract"] else "-"
        lines.append(
            f"{row['repository']:<{width}}  {row['version'] or '?':<8} {behind:>6}  "
            f"{drift:<6} {gate[:12]:<12} {hosts:<6} "
            f"{row['checksVsValidator']:<13} {row['requiredChecks']}"
        )

    behind_counts = sorted(r["releasesBehind"] for r in rows if r["releasesBehind"] is not None)
    median = behind_counts[len(behind_counts) // 2] if behind_counts else "n/a"
    lines += [
        "",
        f"repositories observed: {len(report['repositories'])}",
        f"with wellman binding: {sum(1 for r in report['repositories'] if r['baseline']['wellman'])}",
        f"with worktrees projection: {sum(1 for r in report['repositories'] if r['baseline']['worktrees'])}",
        f"with ticket carrier: {sum(1 for r in report['repositories'] if r['baseline']['tickets'])}",
        f"adopters: {len(rows)}",
        f"on the published standard: {sum(1 for b in behind_counts if b == 0)}",
        f"median releases behind: {median}",
        f"running the gate in CI: {sum(1 for r in rows if r['gateWorkflows'])}",
        f"carrying the host contract: {sum(1 for r in rows if r['hostContract'])}",
        f"with a truthful required-checks declaration: "
        f"{sum(1 for r in rows if r['requiredChecks'] == 'true')}",
        f"managed digest drift: {sum(len(r['digestDrift']) for r in rows)} files",
        f"declaration agreeing with the validator registry: "
        f"{sum(1 for r in rows if r['checksVsValidator'] == 'agree')}",
    ]
    if report["claimed"]:
        lines += [
            "",
            "claimed but not pinned (AGENTS.md or .governance without an adoption lock):",
            f"  {', '.join(report['claimed'])}",
        ]
    if report["outside"]:
        lines += ["", f"outside the standard: {', '.join(report['outside'])}"]
    return "\n".join(lines) + "\n"


def _drift_warnings(
    row: dict[str, Any],
    published: str | None,
    warn_releases_behind: int,
) -> tuple[bool, list[str]]:
    behind = row["releasesBehind"]
    stale = behind is not None and behind > warn_releases_behind
    warnings: list[str] = []
    if stale:
        warnings.append(
            f"stale: {behind} releases behind (threshold > {warn_releases_behind})"
        )
    if row["digestDrift"]:
        warnings.append(f"managed-file-drift: {len(row['digestDrift'])} file(s)")
    if behind is None and published is not None:
        warnings.append("unknown-version: installed version not in published tags")
    return stale, warnings


def build_adoption_drift_report(
    report: dict[str, Any],
    warn_releases_behind: int = DEFAULT_WARN_RELEASES_BEHIND,
) -> dict[str, Any]:
    """Project a fleet observation into a read-only adoption-drift summary."""
    published = report["currentStandard"]
    entries: list[dict[str, Any]] = []
    for row in report["adopters"]:
        stale, warnings = _drift_warnings(row, published, warn_releases_behind)
        drifted_files = list(row["digestDrift"])
        entries.append({
            "repository": row["repository"],
            "installedVersion": row["version"],
            "publishedVersion": published,
            "releasesBehind": row["releasesBehind"],
            "driftedManagedFiles": drifted_files,
            "driftedManagedFileCount": len(drifted_files),
            "stale": stale,
            "warnings": warnings,
        })
    entries.sort(
        key=lambda item: (
            -(item["releasesBehind"] if item["releasesBehind"] is not None else -1),
            item["repository"],
        )
    )
    return {
        "schema": "wellmanifest.adoption-drift/v1",
        "mode": "adoption-drift",
        "readOnly": True,
        "publishedVersion": published,
        "warnReleasesBehind": warn_releases_behind,
        "recursive": report["recursive"],
        "adopters": entries,
        "summary": {
            "adopters": len(entries),
            "current": sum(1 for item in entries if item["releasesBehind"] == 0),
            "staleWarnings": sum(1 for item in entries if item["stale"]),
            "driftedAdopters": sum(1 for item in entries if item["driftedManagedFiles"]),
            "driftedManagedFiles": sum(item["driftedManagedFileCount"] for item in entries),
            "claimed": len(report["claimed"]),
            "outside": len(report["outside"]),
        },
        "claimed": list(report["claimed"]),
        "outside": list(report["outside"]),
    }


def render_adoption_drift(drift_report: dict[str, Any]) -> str:
    """Render the adoption-drift report as a human-readable table."""
    published = drift_report["publishedVersion"] or "unknown"
    threshold = drift_report["warnReleasesBehind"]
    rows = drift_report["adopters"]
    width = max((len(r["repository"]) for r in rows), default=10)
    lines = [
        f"wellmanifest adoption-drift report — published standard {published} "
        f"(warn > {threshold} releases behind)",
        "",
        f"{'repository':<{width}}  {'installed':<10} {'published':<10} "
        f"{'behind':>6}  {'drifted':<8} status",
        "-" * (width + 52),
    ]
    for row in rows:
        behind = (
            "0" if row["releasesBehind"] == 0
            else str(row["releasesBehind"]) if row["releasesBehind"] is not None
            else "?"
        )
        drifted = (
            "0" if not row["driftedManagedFiles"]
            else f"{row['driftedManagedFileCount']}!"
        )
        status = "WARN" if row["warnings"] else "ok"
        lines.append(
            f"{row['repository']:<{width}}  {row['installedVersion'] or '?':<10} "
            f"{row['publishedVersion'] or '?':<10} {behind:>6}  {drifted:<8} {status}"
        )

    warned = [row for row in rows if row["warnings"]]
    if warned:
        lines += ["", "warnings:"]
        for row in warned:
            lines.append(f"  - {row['repository']}: {'; '.join(row['warnings'])}")

    summary = drift_report["summary"]
    lines += [
        "",
        f"adopters: {summary['adopters']}",
        f"on published standard: {summary['current']}",
        f"stale warnings (> {threshold} releases behind): {summary['staleWarnings']}",
        f"adopters with drifted managed files: {summary['driftedAdopters']}",
        f"drifted managed files: {summary['driftedManagedFiles']}",
    ]
    if drift_report["claimed"]:
        lines += ["", f"claimed (not pinned): {', '.join(drift_report['claimed'])}"]
    if drift_report["outside"]:
        lines += ["", f"outside the standard: {', '.join(drift_report['outside'])}"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workspace", default=".", help="Directory holding the sibling repositories"
    )
    parser.add_argument(
        "--recursive", action="store_true",
        help="Scan nested repositories and skip historical/operational trees",
    )
    parser.add_argument(
        "--mode", choices=("fleet", "adoption-drift"), default="fleet",
        help="Report mode: full fleet check or read-only adoption-drift summary",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--validator-registry", default=None,
        help="direct-pr-registry.json to cross-check against; skipped when absent",
    )
    parser.add_argument(
        "--warn-releases-behind", type=int, default=DEFAULT_WARN_RELEASES_BEHIND,
        help="Warn in adoption-drift mode when an adopter exceeds this lag (default: 10)",
    )
    parser.add_argument(
        "--max-releases-behind", type=int, default=None,
        help="Exit non-zero when any adopter is further behind than this",
    )
    args = parser.parse_args(argv or sys.argv[1:])
    if args.warn_releases_behind < 0:
        parser.error("--warn-releases-behind must be >= 0")

    registry_path = (
        Path(args.validator_registry).expanduser()
        if args.validator_registry
        else DEFAULT_VALIDATOR_REGISTRY
    )
    report = collect(Path(args.workspace).resolve(), registry_path, args.recursive)
    if args.mode == "adoption-drift":
        drift_report = build_adoption_drift_report(report, args.warn_releases_behind)
        sys.stdout.write(
            json.dumps(drift_report, indent=2) + "\n"
            if args.format == "json"
            else render_adoption_drift(drift_report)
        )
    else:
        sys.stdout.write(
            json.dumps(report, indent=2) + "\n" if args.format == "json" else render(report)
        )
    if args.max_releases_behind is None:
        return 0
    worst = max(
        (r["releasesBehind"] for r in report["adopters"] if r["releasesBehind"] is not None),
        default=0,
    )
    return 1 if worst > args.max_releases_behind else 0


if __name__ == "__main__":
    raise SystemExit(main())
