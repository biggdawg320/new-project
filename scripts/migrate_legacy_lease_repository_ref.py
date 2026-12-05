#!/usr/bin/env python3
"""Migrate a legacy lease ``repositoryRef`` to the canonical ``owner/name`` form.

An adoption upgrade replaces ``change_lease_check.py`` with a contract that
requires ``owner/name``; leases issued by the previous allocator carry a bare
repository name and are then rejected (``GOV-CHANGE-LEASE-001``), which makes the
upgrade itself uncommittable (ticket-488).

This tool rewrites only that one field, keeps the owner, session, revision and
fencing untouched, journals every change under ``.subactor/recovery`` and is
idempotent. It never issues, releases or transfers a lease.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

CANONICAL = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
LEASE_ROOT = ".subactor/leases"
JOURNAL_ROOT = ".subactor/recovery"
MAX_BYTES = 65536


def _read(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise SystemExit(f"migrate: {path} is not a regular file")
            raw = stream.read(MAX_BYTES + 1)
    finally:
        pass
    if len(raw) > MAX_BYTES:
        raise SystemExit(f"migrate: {path} exceeds the bounded lease size")
    return raw


def _write(path: Path, payload: bytes) -> None:
    temporary = path.with_name(path.name + ".migrate-tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def plan(target: Path, repository: str) -> list[dict[str, str]]:
    leases = target / LEASE_ROOT
    if not leases.is_dir():
        return []
    rows: list[dict[str, str]] = []
    for path in sorted(leases.glob("*.json")):
        if path.is_symlink():
            continue
        try:
            document = json.loads(_read(path).decode("utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(document, dict):
            continue
        current = document.get("repositoryRef")
        if not isinstance(current, str) or CANONICAL.fullmatch(current):
            continue
        rows.append({"lease": path.name, "ticket": str(document.get("ticketId") or ""),
                     "before": current, "after": repository,
                     "sha256": hashlib.sha256(_read(path)).hexdigest()})
    return rows


def apply(target: Path, repository: str, rows: list[dict[str, str]]) -> Path | None:
    if not rows:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    journal = target / JOURNAL_ROOT / f"lease-repository-migration-{stamp}.json"
    entries = []
    for row in rows:
        path = target / LEASE_ROOT / row["lease"]
        raw = _read(path)
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise SystemExit(f"migrate: {row['lease']} changed while planning")
        document = json.loads(raw.decode("utf-8"))
        document["repositoryRef"] = repository
        _write(path, (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        entries.append({"lease": row["lease"], "ticket": row["ticket"],
                        "before": row["before"], "after": repository})
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps({"schema": "new-project.lease-repository-migration/v1",
                                   "repository": repository, "migratedAt": stamp,
                                   "entries": entries}, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
    return journal


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-root", type=Path, required=True)
    parser.add_argument("--repository", required=True, help="Canonical owner/name")
    parser.add_argument("--apply", action="store_true", help="Rewrite the leases; default is a plan.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if CANONICAL.fullmatch(args.repository) is None:
        print("migrate: --repository must be the canonical owner/name form", file=sys.stderr)
        return 2
    target = args.target_root.resolve()
    if not target.is_dir():
        print(f"migrate: {target} is not a directory", file=sys.stderr)
        return 2
    rows = plan(target, args.repository)
    journal = apply(target, args.repository, rows) if args.apply else None
    report = {"schema": "new-project.lease-repository-migration-report/v1",
              "mode": "apply" if args.apply else "plan", "repository": args.repository,
              "leases": rows, "journal": str(journal) if journal else None}
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for row in rows:
            print(f"{row['lease']}: {row['before']} -> {row['after']}")
        print(f"{len(rows)} lease(s) {'migrated' if args.apply else 'to migrate'}"
              + (f"; journal {journal}" if journal else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
