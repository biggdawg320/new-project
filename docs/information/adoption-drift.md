---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "adoption-drift",
  "kind": "information",
  "version": 1,
  "title": "Read-only adoption-drift workspace report",
  "status": "proposed",
  "owner": "wellmanifest/new-project",
  "created": "2026-12-01",
  "updated": "2026-12-01",
  "review_after": "2027-01-01",
  "source_revision": "bd671e59c500482840e68a06287d5a4bee550f2c",
  "affected_repositories": ["wellmanifest/new-project"],
  "evidence": ["scripts/fleet_report.py", "tests/fleet-report.test.sh"]
}
---

# Read-only adoption-drift workspace report

<!-- docs:section purpose -->
## Purpose

`scripts/fleet_report.py --mode adoption-drift` provides a single read-only
workspace view showing how far each adopted repository lags behind the
published `wellmanifest/new-project` standard and whether any managed files
have drifted from `.governance/manifest.lock.json`.

<!-- docs:section scope -->
## Scope

The report is strictly read-only (`readOnly: true`). It inspects committed
`.governance/manifest.lock.json` metadata, `managedFiles` SHA-256 digests, and
published `v*` tags in the local `new-project` hub checkout. It never mutates
target repositories, never runs standard adoption rollouts, and never opens
tickets or pull requests.

<!-- docs:section content -->
## Report contract and warning thresholds

Run the report from the workspace root (add `--recursive` for nested
organization trees):

```bash
python3 scripts/fleet_report.py --workspace . --mode adoption-drift
python3 scripts/fleet_report.py --workspace . --mode adoption-drift --format json
```

Each adopter entry in `wellmanifest.adoption-drift/v1` reports:

- `repository`: workspace-relative repository name
- `installedVersion`: `standard.version` from `.governance/manifest.lock.json`
- `publishedVersion`: latest published `v*` tag in `new-project`
- `releasesBehind`: tag distance between `installedVersion` and `publishedVersion`
- `driftedManagedFiles`: `MISSING` or `DRIFT` entries against `managedFiles` digests
- `stale` and `warnings`: threshold and digest-drift flags

Warning thresholds:

- `--warn-releases-behind N` (default `10`): flags any adopter with
  `releasesBehind > N` as `stale: true` and emits a `WARN` status in text
  output without changing the process exit code.
- `--max-releases-behind N` (optional): turns the report into a non-zero exit
  gate when any adopter exceeds `N` releases behind.

### Baseline workspace audit context (2026-11-04)

The `adoption-drift` mode addresses the `maskservice/*` workspace audit finding
from 2026-11-04, where 11 repositories spanned 5 standard versions (64 patch
versions between oldest and newest):

| Repository | Audit version | Status vs `0.20.101` |
| --- | --- | --- |
| `bootloader` | `0.20.37` | stale warning (>10 releases behind) |
| `core` | `0.20.37` | stale warning (>10 releases behind) |
| `cm` | `0.20.37` | stale warning (>10 releases behind) |
| `boardnet-digital-twin` | `0.20.53` | behind |
| `stacknet-digital-twin` | `0.20.53` | behind |
| `maskservice-digital-twin-lab` | `0.20.53` | behind |
| `update` | `0.20.53` | behind |
| `confignet` | `0.20.81` | behind |
| `displaynet` | `0.20.81` | behind |
| `fleet` | `0.20.99` | behind |
| `workshop` | `0.20.101` | current |

<!-- docs:section evidence -->
## Evidence

`tests/fleet-report.test.sh` verifies `adoption-drift` in both JSON and text
formats against a multi-version fixture containing repositories at `0.20.37`,
`0.20.99`, and `0.20.101`, confirming default (`>10`) and custom warning
thresholds as well as `managedFiles` digest drift detection.

<!-- docs:section limitations -->
## Limitations

`releasesBehind` requires the local `new-project` checkout in the workspace to
carry published `v*` Git tags. Repositories with `.governance/` or `AGENTS.md`
but no `.governance/manifest.lock.json` are classified under `claimed` rather
than `adopters`.

<!-- docs:section next_actions -->
## Next actions

Use the report to prioritize which repositories need a governed adoption
update. Execute actual standard upgrades only inside each target repository
through its own ticket and adoption lock workflow.
