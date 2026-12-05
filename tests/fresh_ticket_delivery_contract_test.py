#!/usr/bin/env python3
"""A fresh ticket must not guarantee GOV-DELIVERY-001 on a required-delivery adopter."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
import governance_check as gc

MARKER = "PYDELIVERYSKELETON"


def extract_delivery_skeleton_script() -> str | None:
    """The allocator's own delivery-skeleton heredoc, runnable standalone.

    Extracted straight from project/new-ticket.sh so the test exercises the
    real allocator source without needing a Git worktree (unavailable in some
    containers) to scaffold a ticket end-to-end.
    """
    source = (ROOT / "project/new-ticket.sh").read_text()
    start_tag = f"<<'{MARKER}'\n"
    start = source.find(start_tag)
    if start == -1:
        return None
    body_start = start + len(start_tag)
    body_end = source.index(f"\n{MARKER}\n", body_start)
    return source[body_start:body_end + 1]


class FreshTicketDeliveryContractTest(unittest.TestCase):
    def rendered_intent(self):
        # Mirrors new-ticket.sh's render_json_template placeholder substitution.
        template = (ROOT / "template/files/intent.template.json").read_text()
        for placeholder, value in {
            "{TICKET_ID}": "ticket-001", "{NNN}": "001", "{SHORT_TITLE}": "Example ticket",
            "{TIMESTAMP}": "2026-12-05T00:00:00Z", "{YYYY-MM-DD}": "2026-12-05",
            "{PROVIDER}": "agent", "{WORKSTREAM}": "application",
            "{KIND}": "SERVICE", "{PRIORITY}": "P2", "{ORIGIN}": "health",
        }.items():
            template = template.replace(placeholder, value)
        return json.loads(template)

    def test_freshly_scaffolded_ticket_satisfies_a_required_delivery_contract(self):
        manifest = json.loads((ROOT / "governance/manifest.default.json").read_text())
        manifest["delivery"]["requiredForImplementation"] = True

        script = extract_delivery_skeleton_script()
        with tempfile.TemporaryDirectory() as tmp:
            intent_path = Path(tmp) / "intent.json"
            manifest_path = Path(tmp) / "manifest.json"
            intent_path.write_text(json.dumps(self.rendered_intent()))
            manifest_path.write_text(json.dumps(manifest))
            if script is not None:
                subprocess.run(
                    [sys.executable, "-c", script, str(intent_path), str(manifest_path),
                     "ticket-001", "main", "Example ticket", "a" * 40],
                    check=True,
                )
            intent = json.loads(intent_path.read_text())

        record = gc.TicketRecord(
            directory=Path("project/ticket-001"), status="IN_PROGRESS", workflow="EDIT",
            intent=intent, intent_error=None,
        )
        report = gc.Report(Path("."))
        gc.check_delivery_gate(Path("."), manifest, record, ["src/example.py"], None, None, report)
        codes = [finding.code for finding in report.findings]
        self.assertNotIn("GOV-DELIVERY-001", codes, codes)

        # The scaffolded delivery block must itself be schema-valid; a
        # malformed placeholder would trade GOV-DELIVERY-001 for an
        # immediate GOV-INTENT-002 on every active ticket, diff or not.
        self.assertIsNone(gc.delivery_intent_error(intent.get("delivery")), intent.get("delivery"))


if __name__ == "__main__":
    unittest.main()
