#!/usr/bin/env python3
"""Scheduled scan reconciliation and check interpretation test fixtures.

Validates the standard rules defined in docs/information/local-ci-publication.md:
- AC-01: Gate idempotence within TTL for unchanged (head, base)
- AC-02: Pending / queued observations interpreted as in-flight, never synthesized as FAIL
- AC-03: Structured diagnostics distinguishing in-flight, missing, and terminal failure with timestamps
- AC-04: Test fixtures for unchanged re-run, stale observation, in-flight pending, and terminal failure
- AC-05: Exact-head freezing and required check contexts strictly enforced
"""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from enum import Enum
import json
from pathlib import Path
from typing import Dict, List, Optional
import unittest


class CheckStatus(str, Enum):
    PENDING = "pending"
    QUEUED = "queued"
    SUCCESS = "success"
    FAILURE = "failure"


class AssessmentVerdict(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    IN_FLIGHT = "IN_FLIGHT"
    MISSING = "MISSING"


class DiagnosticCode(str, Enum):
    SETTLED_SUCCESS = "SETTLED_SUCCESS"
    IN_FLIGHT_REVERIFICATION = "IN_FLIGHT_REVERIFICATION"
    MISSING_OBSERVATION = "MISSING_OBSERVATION"
    TERMINAL_FAILURE = "TERMINAL_FAILURE"


@dataclass
class VerificationReceipt:
    repository: str
    pull_request: int
    head_sha: str
    base_sha: str
    run_id: str
    status: str  # "SUCCESS" or "FAILURE"
    issued_at: datetime
    ttl_seconds: int = 3600


@dataclass
class CommitStatus:
    context: str
    state: CheckStatus
    updated_at: datetime
    description: str = ""


@dataclass
class ReconcileDecision:
    action: str  # "REUSE" or "RERUN"
    reason: str
    receipt: Optional[VerificationReceipt] = None


@dataclass
class AssessmentReport:
    decision: str  # "MERGE_ELIGIBLE", "WAIT_IN_FLIGHT", "BLOCKED"
    diagnostic_code: DiagnosticCode
    required_checks: Dict[str, AssessmentVerdict]
    observational_checks: Dict[str, AssessmentVerdict]
    timestamps: Dict[str, str]
    message: str


class ScheduledScanReconciler:
    def __init__(self, default_ttl_seconds: int = 3600):
        self.default_ttl_seconds = default_ttl_seconds

    def reconcile(
        self,
        repository: str,
        pull_request: int,
        head_sha: str,
        base_sha: str,
        previous_receipt: Optional[VerificationReceipt],
        current_time: datetime,
        ttl_seconds: Optional[int] = None,
    ) -> ReconcileDecision:
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds

        if previous_receipt is None:
            return ReconcileDecision(action="RERUN", reason="NO_PREVIOUS_RECEIPT")

        if (
            previous_receipt.repository != repository
            or previous_receipt.pull_request != pull_request
        ):
            return ReconcileDecision(action="RERUN", reason="REPOSITORY_OR_PR_MISMATCH")

        # Invariant: Head and base must match exactly
        if previous_receipt.head_sha != head_sha:
            return ReconcileDecision(action="RERUN", reason="HEAD_SHA_CHANGED")

        if previous_receipt.base_sha != base_sha:
            return ReconcileDecision(action="RERUN", reason="BASE_SHA_CHANGED")

        # Check TTL freshness
        age_seconds = (current_time - previous_receipt.issued_at).total_seconds()
        if age_seconds > ttl:
            return ReconcileDecision(action="RERUN", reason="RECEIPT_EXPIRED_TTL")

        # Previous receipt must be terminal success
        if previous_receipt.status != "SUCCESS":
            return ReconcileDecision(
                action="RERUN",
                reason="PREVIOUS_RECEIPT_NOT_SUCCESS",
                receipt=previous_receipt,
            )

        # All criteria met: reuse receipt and do not toggle commit status to pending
        return ReconcileDecision(
            action="REUSE",
            reason="FRESH_TERMINAL_RECEIPT_WITHIN_TTL",
            receipt=previous_receipt,
        )


class ValidatorCheckAssessment:
    def __init__(self, default_ttl_seconds: int = 3600):
        self.default_ttl_seconds = default_ttl_seconds

    def assess(
        self,
        required_contexts: List[str],
        observed_statuses: Dict[str, CommitStatus],
        receipts: List[VerificationReceipt],
        head_sha: str,
        base_sha: str,
        current_time: datetime,
        ttl_seconds: Optional[int] = None,
    ) -> AssessmentReport:
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        req_eval: Dict[str, AssessmentVerdict] = {}
        obs_eval: Dict[str, AssessmentVerdict] = {}
        timestamps: Dict[str, str] = {
            "evaluated_at": current_time.isoformat(),
        }

        # Find fresh valid terminal receipt for exact (head_sha, base_sha)
        fresh_receipt = None
        for r in receipts:
            if (
                r.head_sha == head_sha
                and r.base_sha == base_sha
                and r.status == "SUCCESS"
            ):
                if (current_time - r.issued_at).total_seconds() <= ttl:
                    fresh_receipt = r
                    break

        # Evaluate required checks
        for ctx in required_contexts:
            if ctx not in observed_statuses:
                req_eval[ctx] = AssessmentVerdict.MISSING
            else:
                st = observed_statuses[ctx]
                timestamps[f"status_timestamp:{ctx}"] = st.updated_at.isoformat()
                if st.state == CheckStatus.SUCCESS:
                    req_eval[ctx] = AssessmentVerdict.PASS
                elif st.state in (CheckStatus.PENDING, CheckStatus.QUEUED):
                    # AC-01 / AC-02: If a fresh valid terminal receipt exists within TTL, reuse it;
                    # otherwise, treat as IN_FLIGHT, NEVER synthesize FAIL!
                    if fresh_receipt is not None:
                        req_eval[ctx] = AssessmentVerdict.PASS
                        timestamps[f"receipt_timestamp:{ctx}"] = fresh_receipt.issued_at.isoformat()
                    else:
                        req_eval[ctx] = AssessmentVerdict.IN_FLIGHT
                elif st.state == CheckStatus.FAILURE:
                    req_eval[ctx] = AssessmentVerdict.FAIL
                else:
                    req_eval[ctx] = AssessmentVerdict.IN_FLIGHT

        # Evaluate non-required observational contexts
        for ctx, st in observed_statuses.items():
            if ctx not in required_contexts:
                timestamps[f"status_timestamp:{ctx}"] = st.updated_at.isoformat()
                if st.state == CheckStatus.SUCCESS:
                    obs_eval[ctx] = AssessmentVerdict.PASS
                elif st.state == CheckStatus.FAILURE:
                    obs_eval[ctx] = AssessmentVerdict.FAIL
                else:
                    obs_eval[ctx] = AssessmentVerdict.IN_FLIGHT

        # Determine overall decision & diagnostic code
        # Rule: Failures in non-required observational contexts MUST NOT block merge eligibility
        if all(v == AssessmentVerdict.PASS for v in req_eval.values()):
            decision = "MERGE_ELIGIBLE"
            diag_code = DiagnosticCode.SETTLED_SUCCESS
            message = "All required checks passed."
        elif any(v == AssessmentVerdict.FAIL for v in req_eval.values()):
            decision = "BLOCKED"
            diag_code = DiagnosticCode.TERMINAL_FAILURE
            message = "One or more required checks failed with terminal failure observation."
        elif any(v == AssessmentVerdict.IN_FLIGHT for v in req_eval.values()):
            decision = "WAIT_IN_FLIGHT"
            diag_code = DiagnosticCode.IN_FLIGHT_REVERIFICATION
            message = "Re-verification in flight; awaiting terminal outcome."
        else:
            decision = "BLOCKED"
            diag_code = DiagnosticCode.MISSING_OBSERVATION
            message = "No observation recorded for required check on this head and base."

        return AssessmentReport(
            decision=decision,
            diagnostic_code=diag_code,
            required_checks=req_eval,
            observational_checks=obs_eval,
            timestamps=timestamps,
            message=message,
        )


class ScheduledScanReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.repo = "paxlet-com/willmux"
        self.pr = 475
        self.head_sha = "2f996238" + "0" * 32
        self.base_sha = "bf2172d0" + "0" * 32
        self.now = datetime(2026, 10, 22, 8, 45, 0, tzinfo=timezone.utc)
        self.reconciler = ScheduledScanReconciler(default_ttl_seconds=3600)
        self.validator = ValidatorCheckAssessment(default_ttl_seconds=3600)
        self.required_checks = ["onedev/local-verify"]

    def test_unchanged_head_base_within_ttl_reuses_receipt(self):
        """AC-01: Reconcile reuses fresh terminal receipt for unchanged (head, base) within TTL."""
        issued_at = self.now - timedelta(minutes=10)
        receipt = VerificationReceipt(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            run_id="run-101",
            status="SUCCESS",
            issued_at=issued_at,
            ttl_seconds=3600,
        )

        decision = self.reconciler.reconcile(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            previous_receipt=receipt,
            current_time=self.now,
        )
        self.assertEqual(decision.action, "REUSE")
        self.assertEqual(decision.reason, "FRESH_TERMINAL_RECEIPT_WITHIN_TTL")
        self.assertEqual(decision.receipt, receipt)

    def test_stale_observation_triggers_rerun(self):
        """AC-04: Observation older than TTL triggers verification re-run."""
        issued_at = self.now - timedelta(minutes=75)  # 75 mins > 60 mins TTL
        receipt = VerificationReceipt(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            run_id="run-100",
            status="SUCCESS",
            issued_at=issued_at,
            ttl_seconds=3600,
        )

        decision = self.reconciler.reconcile(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            previous_receipt=receipt,
            current_time=self.now,
        )
        self.assertEqual(decision.action, "RERUN")
        self.assertEqual(decision.reason, "RECEIPT_EXPIRED_TTL")

    def test_moved_base_invalidates_receipt_and_triggers_rerun(self):
        """AC-01, AC-05: Moved base SHA requires fresh merge-result verification."""
        receipt = VerificationReceipt(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha="old_base_" + "0" * 31,
            run_id="run-101",
            status="SUCCESS",
            issued_at=self.now - timedelta(minutes=5),
        )

        decision = self.reconciler.reconcile(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            previous_receipt=receipt,
            current_time=self.now,
        )
        self.assertEqual(decision.action, "RERUN")
        self.assertEqual(decision.reason, "BASE_SHA_CHANGED")

    def test_new_head_invalidates_receipt_and_triggers_rerun(self):
        """AC-01, AC-05: New head SHA requires fresh verification."""
        receipt = VerificationReceipt(
            repository=self.repo,
            pull_request=self.pr,
            head_sha="older_head_" + "0" * 29,
            base_sha=self.base_sha,
            run_id="run-101",
            status="SUCCESS",
            issued_at=self.now - timedelta(minutes=5),
        )

        decision = self.reconciler.reconcile(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            previous_receipt=receipt,
            current_time=self.now,
        )
        self.assertEqual(decision.action, "RERUN")
        self.assertEqual(decision.reason, "HEAD_SHA_CHANGED")

    def test_in_flight_pending_window_never_synthesizes_fail(self):
        """AC-02, AC-04: Pending status window without previous receipt is IN_FLIGHT, NEVER FAIL."""
        statuses = {
            "onedev/local-verify": CommitStatus(
                context="onedev/local-verify",
                state=CheckStatus.PENDING,
                updated_at=self.now - timedelta(seconds=30),
                description="OneDev verification in progress",
            )
        }

        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses=statuses,
            receipts=[],
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        self.assertEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.IN_FLIGHT)
        self.assertNotEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.FAIL)
        self.assertEqual(report.decision, "WAIT_IN_FLIGHT")
        self.assertEqual(report.diagnostic_code, DiagnosticCode.IN_FLIGHT_REVERIFICATION)

    def test_pending_window_with_fresh_receipt_maintains_merge_eligibility(self):
        """AC-01, AC-02: Scheduled re-run pending window never flips merge-eligible PR to unmergeable."""
        receipt = VerificationReceipt(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            run_id="run-101",
            status="SUCCESS",
            issued_at=self.now - timedelta(minutes=3),
        )
        # Incident reproduction: Status polled as PENDING because a reconcile re-run started
        statuses = {
            "onedev/local-verify": CommitStatus(
                context="onedev/local-verify",
                state=CheckStatus.PENDING,
                updated_at=self.now - timedelta(seconds=20),
            )
        }

        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses=statuses,
            receipts=[receipt],
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        # Evaluates to PASS by reusing fresh terminal receipt, maintaining merge eligibility!
        self.assertEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.PASS)
        self.assertEqual(report.decision, "MERGE_ELIGIBLE")
        self.assertEqual(report.diagnostic_code, DiagnosticCode.SETTLED_SUCCESS)
        self.assertIn("receipt_timestamp:onedev/local-verify", report.timestamps)

    def test_terminal_failure_reported_as_fail(self):
        """AC-02, AC-03, AC-04: Explicit terminal failure is reported as FAIL with TERMINAL_FAILURE code."""
        statuses = {
            "onedev/local-verify": CommitStatus(
                context="onedev/local-verify",
                state=CheckStatus.FAILURE,
                updated_at=self.now - timedelta(minutes=1),
                description="Tests failed in onedev matrix",
            )
        }

        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses=statuses,
            receipts=[],
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        self.assertEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.FAIL)
        self.assertEqual(report.decision, "BLOCKED")
        self.assertEqual(report.diagnostic_code, DiagnosticCode.TERMINAL_FAILURE)

    def test_missing_observation_reported_as_missing(self):
        """AC-03: Missing observation is reported as MISSING_OBSERVATION."""
        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses={},
            receipts=[],
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        self.assertEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.MISSING)
        self.assertEqual(report.decision, "BLOCKED")
        self.assertEqual(report.diagnostic_code, DiagnosticCode.MISSING_OBSERVATION)

    def test_observational_contexts_do_not_fail_merge(self):
        """AC-02: Non-required observational contexts failing must not block merge."""
        # Incident case: observational contexts FAIL, but required onedev/local-verify PASSES
        statuses = {
            "onedev/local-verify": CommitStatus(
                context="onedev/local-verify",
                state=CheckStatus.SUCCESS,
                updated_at=self.now - timedelta(minutes=2),
            ),
            "governance / enforce": CommitStatus(
                context="governance / enforce",
                state=CheckStatus.FAILURE,
                updated_at=self.now - timedelta(minutes=2),
            ),
            "governance / remote lifecycle": CommitStatus(
                context="governance / remote lifecycle",
                state=CheckStatus.FAILURE,
                updated_at=self.now - timedelta(minutes=2),
            ),
        }

        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses=statuses,
            receipts=[],
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        self.assertEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.PASS)
        self.assertEqual(report.observational_checks["governance / enforce"], AssessmentVerdict.FAIL)
        self.assertEqual(report.observational_checks["governance / remote lifecycle"], AssessmentVerdict.FAIL)
        self.assertEqual(report.decision, "MERGE_ELIGIBLE")
        self.assertEqual(report.diagnostic_code, DiagnosticCode.SETTLED_SUCCESS)

    def test_recalculable_timestamps_in_diagnostics(self):
        """AC-03: Diagnostic report includes recalculable status timestamps."""
        st_time = self.now - timedelta(seconds=45)
        statuses = {
            "onedev/local-verify": CommitStatus(
                context="onedev/local-verify",
                state=CheckStatus.FAILURE,
                updated_at=st_time,
            )
        }

        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses=statuses,
            receipts=[],
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        self.assertIn("status_timestamp:onedev/local-verify", report.timestamps)
        self.assertEqual(report.timestamps["status_timestamp:onedev/local-verify"], st_time.isoformat())
        self.assertEqual(report.timestamps["evaluated_at"], self.now.isoformat())

    def test_strict_exact_head_and_context_freezing_enforced(self):
        """AC-05: Tampering with head/base SHA or missing required check fails closed."""
        receipt = VerificationReceipt(
            repository=self.repo,
            pull_request=self.pr,
            head_sha=self.head_sha,
            base_sha=self.base_sha,
            run_id="run-101",
            status="SUCCESS",
            issued_at=self.now - timedelta(minutes=5),
        )
        different_head = "3a" + "0" * 38
        statuses = {
            "onedev/local-verify": CommitStatus(
                context="onedev/local-verify",
                state=CheckStatus.PENDING,
                updated_at=self.now,
            )
        }

        # Evaluated against different head SHA: cached receipt cannot be reused!
        report = self.validator.assess(
            required_contexts=self.required_checks,
            observed_statuses=statuses,
            receipts=[receipt],
            head_sha=different_head,
            base_sha=self.base_sha,
            current_time=self.now,
        )
        self.assertEqual(report.required_checks["onedev/local-verify"], AssessmentVerdict.IN_FLIGHT)
        self.assertEqual(report.decision, "WAIT_IN_FLIGHT")
        self.assertNotIn("receipt_timestamp:onedev/local-verify", report.timestamps)


if __name__ == "__main__":
    unittest.main()
