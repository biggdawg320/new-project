---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "local-ci-publication",
  "kind": "information",
  "version": 6,
  "title": "Local OneDev verification and independent Validator publication",
  "status": "proposed",
  "owner": "wellmanifest/new-project",
  "created": "2026-09-07",
  "updated": "2026-10-22",
  "review_after": "2026-11-22",
  "source_revision": "1faf2fd4a0ea990dbc58f7efc51e2e50bb4f5545",
  "affected_repositories": [
    "wellmanifest/new-project"
  ],
  "evidence": [
    "https://github.com/subactor/validator-agent/blob/e0cc9d3707752d7cc3a8d55fa39f05b64254bb76/docs/LOCAL_VALIDATOR_APP_SETUP.md",
    "https://github.com/subactor/docs/pull/75",
    "https://github.com/wellmanifest/new-project/issues/515"
  ]
}
---

# Local OneDev verification and independent Validator publication

<!-- docs:section purpose -->
## Purpose

For every repository, prefer local OneDev verification followed by the
independent local Validator App. This is the default for all owners and
organizations; no organization list limits it. GitHub may remain the repository
and PR host; GitHub Actions execution is not a prerequisite for this local route.
This standard does not promise zero infrastructure or provider cost.
This transport-selection rule supersedes older unconditional
`dispatch-direct-pr.sh` examples in governance documentation.

### Optional scope restriction

The default is unrestricted. An adopter may narrow where this route is the
preferred default by committing `.governance/local-ci-publication.json`
(schema `new-project.local-ci-publication/v1`, defined in
`governance/local-ci-publication.schema.json`):

```json
{"schema": "new-project.local-ci-publication/v1", "scope": {"mode": "all"}}
```

`mode: "all"` and an absent file mean unrestricted. `mode: "restricted"` with a
non-empty `repositories` allowlist of `OWNER/REPO` or `OWNER/*` entries limits
the default to matching repositories. A restriction only narrows the default;
it never grants, widens or removes publication authority, required checks,
Validator policy or branch protection. A malformed file is reported by the
governance check and the unrestricted default applies.

<!-- docs:section scope -->
## Scope and authority

Wellmanifest owns this standard. `subactor/onedev-agent` owns the credential-
separated coordinator and test executor. `subactor/validator-agent` owns the
protected verification policy, App approval and explicit merge effect. The
coding agent invokes that boundary and never reviews or merges its own work.

Use the actual protected `config/direct-pr-registry.json` policy, its digest and
OneDev profile. A repository-local document, candidate configuration, green
shell command or LLM opinion cannot replace this authority. Existing explicit
checks remain required until their protected migration is complete.

<!-- docs:section evidence -->
## Evidence levels

Report each level independently for every repository:

1. **Declared:** immutable Wellmanifest revision and digest, indexed instructions.
2. **Configured:** OneDev test profile and canonical Validator policy agree.
3. **Deployed:** the running coordinator/executor and Validator use those pins.
4. **Verified:** a successful receipt binds the actual PR head, current base and
   tested merge result, including the profile and verification commands.
5. **Published:** independent exact-head approval and a fresh merge readback.

An organization policy covers identities but does not enumerate its repositories.
Audit the complete explicit repository inventory, including repositories absent
from both configuration files. Missing profiles are gaps, never success.

<!-- docs:section content -->
## Required agent workflow

1. Read the target's required checks through the protected Validator resolver.
   A legacy `workflowFile` / `requiredCheckNames` declaration can explicitly
   identify `onedev/local-verify` with
   `externalChecks: [{"name": "onedev/local-verify", "provider": "onedev"}]`.
   The context remains in `requiredCheckNames` and required by the protected
   registry. This closed binding keeps the hosted job comparison exact; it
   does not run OneDev, attest deployment, create a status or grant approval.
   Unknown providers, hosted-job aliases and duplicate or undeclared external
   names are refused. The independent publisher still requires the genuine
   exact-head/base OneDev result and every hosted/platform check.
   Observe whether the local timer already selected or published the exact PR;
   reuse its receipt before creating duplicate work.
2. Verify OneDev coverage and runtime health. OneDev must execute the repository's
   real test, governance and required platform matrix against the PR head merged
   with the current base. Candidate code runs without publication credentials;
   only the coordinator publishes `onedev/local-verify`.
3. Freeze the current head and wait for its fresh OneDev receipt. A moved base
   requires a new merge-result test even when the head has not changed. Use the
   existing bounded OneDev retry interface after diagnosing failure; do not
   delete retry state or write a success status manually.
4. Use the trusted local Validator deployment. The deployed reconciliation timer
   is preferred when it already owns the task. For an explicitly authorized
   single PR, the supported local adapter is:

   ```bash
   ./bin/run-local-direct-pr.sh \
     --repository OWNER/REPO --pull-request N --ticket ticket-NNN \
     --expected-head-sha EXACT_HEAD_SHA \
     --key-file "$VALIDATOR_APP_PRIVATE_KEY_FILE" \
     --output-dir "$VALIDATOR_RECEIPT_DIRECTORY" --merge
   ```

   Run it from an independently trusted Validator checkout, with the existing
   protected environment and App key reference. The key contents never enter
   chat, Git, command arguments or receipts. `--merge` invokes the independent
   App's gated publication; it is not self-approval. Without publication
   authorization use the adapter's default dry-run. Preserve all other required
   checks, scoped token verification and current-head/base checks.
5. Re-read the PR, trusted App review and merge result. A timer exit of zero,
   `idle`, pending status or missing receipt is not publication success.

`bin/dispatch-direct-pr.sh` uses GitHub Actions. Use that transport only when
selected by the protected deployment/profile and available. A hosted billing or
capacity error is not a test failure and does not prove that the independent
local route is unavailable. Diagnose OneDev and the local Validator before
escalating a hosted outage. The same distinction applies to `--wait-checks`:
waiting for a missing local status does not mean Validator has executed.

## Scheduled-scan re-verification idempotence and check interpretation

When a protected registry profile configures scheduled reconciliation (`scheduled_scan: true`),
the coordinator and validator must adhere to the following idempotence and interpretation rules:

1. **Gate idempotence within TTL**:
   When `(repository, headSha, baseSha)` are unchanged and a fresh terminal verification
   observation exists within the configured time-to-live (`reconcile_ttl_seconds`, default
   3600 seconds), the scheduled reconcile must reuse the existing receipt and commit status.
   It must not trigger redundant verification re-runs or oscillate commit status to `pending`.
   A moved base (`baseSha` change) or updated PR (`headSha` change) strictly invalidates cached
   receipts and requires a fresh merge-result verification.

2. **Check interpretation without synthetic failure**:
   Status values of `pending`, `queued`, or missing observation indicate "in-flight / not yet observed",
   never `FAIL`. A required check may only be assessed as `FAIL` when an explicit terminal failure
   observation bound to the exact `(repository, headSha, baseSha)` has been recorded.
   During stable-read evaluation, the validator must not synthesize a failure verdict from a temporary
   pending window; it must either respect the existing fresh terminal observation or wait for the
   in-flight run to reach a terminal state (`success` or `failure`).
   Non-required observational contexts (such as `governance / enforce` or `governance / remote lifecycle`)
   must remain advisory and must never cause required check evaluation to fail or block merge eligibility.

3. **Structured diagnostics and recalculable evidence**:
   When publication cannot proceed, the blocked report must explicitly distinguish between:
   - `IN_FLIGHT_REVERIFICATION`: Re-verification is currently running; await terminal completion.
   - `MISSING_OBSERVATION`: No verification observation has been recorded for this exact `(headSha, baseSha)`.
   - `TERMINAL_FAILURE`: A required check completed with a terminal failure for this exact `(headSha, baseSha)`.
   Every assessment report must include the observed status timestamps (`status_timestamp`,
   `observed_at`, and receipt `issued_at`) as immutable, recalculable evidence to eliminate timing ambiguity.

4. **Scheduled-scan outcome receipts**:
   Scheduled reconcile runs must persist durable outcome receipts bound to `(repository, pullRequest, headSha, baseSha, runId, outcome, timestamps)`.
   The independent validator inspects these receipts to observe the latest settled terminal outcome,
   preventing race conditions between validator stable reads and active reconcile runs.

## Migrating existing hosted checks

Before retiring any hosted context, enumerate its exact checks, operating
systems, dependency pins, isolation and test commands. Build a corresponding
trusted OneDev profile, deploy it and obtain a successful canary for the same
head/base. A Linux-only run cannot substitute for an untested Windows job.
Only then may an independently reviewed policy change require the local status
and explicitly retire the equivalent named hosted contexts. Preserve distinct
checks that are not covered, branch protection, trusted App identity and merge
approval. Never blanket-delete workflows, empty a check list, invent a receipt
or use an account wildcard to turn missing verification into approval.

For an unconfigured target, record the exact missing profile, environment,
App installation or verification capability and route it to its owning
repository. Source instructions alone do not enable runtime execution.

<!-- docs:section limitations -->
## Limitations

This file defines behavior and is distributed with the governance package. It
is not a deployment receipt, an executor profile or an execution grant. Adopting
it does not prove adoption of every Wellmanifest pack; select applicable packs
and retain their own immutable pins and conformance checks. Repositories with
existing custom policy need a reviewed, scoped adoption that preserves their
additional test and authority requirements.

<!-- docs:section next_actions -->
## Runtime references and adoption

For an existing host ancestor `AGENTS.md` with the owned
`wellmanifest:autonomous-merge` and `wellmanifest:nolimits` blocks, the published
`scripts/host_publication_policy.py` previews a deterministic reconciliation.
Pass the exact observed file digest with `--expected-sha256`. An authorized
`--apply --backup-directory PRIVATE_DIRECTORY` preserves unrelated sections,
checks the input again under an exclusive local lock, saves the original bytes
in a content-addressed backup and verifies the replacement. Unknown markers,
custom merge remedies, symlinks, stale content and a competing lock are refused.
Use an independently published script revision; preview is read-only and the
result grants neither a lease nor publication authority.

Successful filesystem ticket allocation also emits
`new-project.ticket-allocation-result/v1` JSON containing `ticket`, `branch`,
`worktreePath` and `leasePath`. Consume that exact result after exit zero;
never select a ticket through newest-directory ordering. A non-Git scaffold
has `kind: scaffold-only` and null delivery coordinates. The result's
`executionAuthorized: false` reflects the separate controller admission,
not permission to edit or publish.

The canonical runtime runbook is [Local Validator App with OneDev](https://github.com/subactor/validator-agent/blob/e0cc9d3707752d7cc3a8d55fa39f05b64254bb76/docs/LOCAL_VALIDATOR_APP_SETUP.md).
The [profile coverage audit](https://github.com/subactor/validator-agent/blob/e0cc9d3707752d7cc3a8d55fa39f05b64254bb76/docs/information/profile-coverage-audit.md)
compares configured policies; its configured-union mode does not establish a
full inventory. Retain dated, per-repository fleet evidence in `subactor/docs`.

Adopt the published governance package through `goal governance adopt` with an
immutable source revision. The managed consumer reference is
`.governance/docs/LOCAL_CI_PUBLICATION.md`; the managed `AGENTS.md` points to it.
The reference pins the canonical policy without copying authored metadata into
the target repository. This preserves canonical ownership and compatibility
with the documentation placement checker.
For a scoped instructions-only rollout, preserve the target's custom policy,
record the exact standard revision/document digest and explicitly label the
result as publication-policy adoption, not full governance or runtime adoption.
