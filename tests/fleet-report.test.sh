#!/usr/bin/env bash
# ticket-114: the fleet report reads only committed adoption evidence.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPORT="$ROOT/scripts/fleet_report.py"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }

[[ -f "$REPORT" ]] || fail "scripts/fleet_report.py must exist"

workspace="$TMP/workspace"
mkdir -p "$workspace/new-project"
git init -q "$workspace/new-project"
git -C "$workspace/new-project" config user.email test@new-project.local
git -C "$workspace/new-project" config user.name new-project-test
printf '%s\n' "0.2.0" > "$workspace/new-project/VERSION"
git -C "$workspace/new-project" add VERSION
git -C "$workspace/new-project" commit -qm "seed"
git -C "$workspace/new-project" tag -a v0.1.0 -m "0.1.0"
git -C "$workspace/new-project" tag -a v0.2.0 -m "0.2.0"

adopter() {
  local name="$1" version="$2"
  mkdir -p "$workspace/$name/.governance"
  git init -q "$workspace/$name"
  git -C "$workspace/$name" remote add origin "git@github.com:wellmanifest/$name.git"
  cat > "$workspace/$name/.governance/manifest.lock.json" <<JSON
{
  "schema": "new-project.lock/v1",
  "standard": {
    "id": "wellmanifest/new-project",
    "publicationStatus": "published",
    "sourceRepository": "wellmanifest/new-project",
    "sourceRevision": "1111111111111111111111111111111111111111",
    "version": "$version"
  },
  "managedFiles": {"AGENTS.md": "$(printf 'contract\n' | sha256sum | cut -d' ' -f1)"}
}
JSON
  printf 'contract\n' > "$workspace/$name/AGENTS.md"
}

adopter current 0.2.0
adopter stale 0.1.0

mkdir -p "$workspace/team/nested"
git init -q "$workspace/team/nested"
printf 'nested\n' > "$workspace/team/nested/README.md"

# A repository that follows the standard on paper but pins nothing is the most
# dangerous state, because it looks compliant.
mkdir -p "$workspace/claimed"
git init -q "$workspace/claimed"
printf 'contract\n' > "$workspace/claimed/AGENTS.md"

observed="$(python3 "$REPORT" --workspace "$workspace" --validator-registry /nonexistent --format json)"
python3 - "$observed" <<'PY'
import json, sys
report = json.loads(sys.argv[1])
assert report["currentStandard"] == "0.2.0", report["currentStandard"]
by_name = {row["repository"]: row for row in report["adopters"]}
assert set(by_name) == {"current", "stale"}, sorted(by_name)
assert by_name["current"]["releasesBehind"] == 0, by_name["current"]
assert by_name["stale"]["releasesBehind"] == 1, by_name["stale"]
assert by_name["current"]["digestDrift"] == [], by_name["current"]
assert report["claimed"] == ["claimed"], report["claimed"]
assert by_name["stale"]["checksVsValidator"] == "unregistered"
assert by_name["current"]["baseline"]["wellman"] is False
assert "wellmanifest/worktrees" in by_name["current"]["baseline"]["baselineMissing"]
PY

observed="$(python3 "$REPORT" --workspace "$workspace" --recursive \
  --validator-registry /nonexistent --format json)"
python3 - "$observed" <<'PY'
import json, sys
report = json.loads(sys.argv[1])
assert report["recursive"] is True, report
assert "team/nested" in report["outside"], report["outside"]
observed_by_name = {row["repository"]: row for row in report["repositories"]}
assert observed_by_name["team/nested"]["state"] == "outside"
assert observed_by_name["team/nested"]["baseline"]["tickets"] is False
PY

# Editing a managed file must show as drift against the lock.
printf 'tampered\n' > "$workspace/current/AGENTS.md"
observed="$(python3 "$REPORT" --workspace "$workspace" --validator-registry /nonexistent --format json)"
python3 - "$observed" <<'PY'
import json, sys
row = {r["repository"]: r for r in json.loads(sys.argv[1])["adopters"]}["current"]
assert row["digestDrift"] == ["AGENTS.md:DRIFT"], row["digestDrift"]
PY

# The threshold turns the report into a gate.
python3 "$REPORT" --workspace "$workspace" --validator-registry /nonexistent \
  --max-releases-behind 1 > /dev/null || fail "threshold 1 must pass"
if python3 "$REPORT" --workspace "$workspace" --validator-registry /nonexistent \
  --max-releases-behind 0 > /dev/null; then
  fail "threshold 0 must fail while an adopter is a release behind"
fi

# adoption-drift mode: multi-version fixture with default (>10) and custom warning thresholds.
drift_ws="$TMP/drift-workspace"
mkdir -p "$drift_ws/new-project"
git init -q "$drift_ws/new-project"
git -C "$drift_ws/new-project" config user.email test@new-project.local
git -C "$drift_ws/new-project" config user.name new-project-test
printf '%s\n' "0.20.101" > "$drift_ws/new-project/VERSION"
git -C "$drift_ws/new-project" add VERSION
git -C "$drift_ws/new-project" commit -qm "seed"
for patch in 37 53 81 90 91 92 93 94 95 96 97 98 99 100 101; do
  git -C "$drift_ws/new-project" tag -a "v0.20.$patch" -m "0.20.$patch"
done

drift_adopter() {
  local name="$1" version="$2"
  mkdir -p "$drift_ws/$name/.governance"
  git init -q "$drift_ws/$name"
  git -C "$drift_ws/$name" remote add origin "git@github.com:maskservice/$name.git"
  cat > "$drift_ws/$name/.governance/manifest.lock.json" <<JSON
{
  "schema": "new-project.lock/v1",
  "standard": {
    "id": "wellmanifest/new-project",
    "publicationStatus": "published",
    "sourceRepository": "wellmanifest/new-project",
    "sourceRevision": "1111111111111111111111111111111111111111",
    "version": "$version"
  },
  "managedFiles": {"AGENTS.md": "$(printf 'contract\n' | sha256sum | cut -d' ' -f1)"}
}
JSON
  printf 'contract\n' > "$drift_ws/$name/AGENTS.md"
}

drift_adopter bootloader 0.20.37
drift_adopter fleet 0.20.99
drift_adopter workshop 0.20.101
printf 'modified\n' > "$drift_ws/fleet/AGENTS.md"

drift_json="$(python3 "$REPORT" --workspace "$drift_ws" --mode adoption-drift \
  --validator-registry /nonexistent --format json)"
python3 - "$drift_json" <<'PY'
import json, sys
report = json.loads(sys.argv[1])
assert report["schema"] == "wellmanifest.adoption-drift/v1", report
assert report["mode"] == "adoption-drift", report
assert report["readOnly"] is True, report
assert report["publishedVersion"] == "0.20.101", report
assert report["warnReleasesBehind"] == 10, report
by_name = {row["repository"]: row for row in report["adopters"]}
assert set(by_name) == {"bootloader", "fleet", "workshop"}, sorted(by_name)
assert by_name["bootloader"]["installedVersion"] == "0.20.37"
assert by_name["bootloader"]["publishedVersion"] == "0.20.101"
assert by_name["bootloader"]["releasesBehind"] == 14
assert by_name["bootloader"]["stale"] is True
assert any("stale: 14 releases behind" in w for w in by_name["bootloader"]["warnings"])
assert by_name["fleet"]["installedVersion"] == "0.20.99"
assert by_name["fleet"]["releasesBehind"] == 2
assert by_name["fleet"]["stale"] is False
assert by_name["fleet"]["driftedManagedFiles"] == ["AGENTS.md:DRIFT"]
assert any("managed-file-drift: 1 file(s)" in w for w in by_name["fleet"]["warnings"])
assert by_name["workshop"]["releasesBehind"] == 0
assert by_name["workshop"]["stale"] is False
assert by_name["workshop"]["warnings"] == []
assert report["summary"]["staleWarnings"] == 1
assert report["summary"]["driftedAdopters"] == 1
assert report["summary"]["driftedManagedFiles"] == 1
PY

drift_custom="$(python3 "$REPORT" --workspace "$drift_ws" --mode adoption-drift \
  --warn-releases-behind 1 --validator-registry /nonexistent --format json)"
python3 - "$drift_custom" <<'PY'
import json, sys
report = json.loads(sys.argv[1])
by_name = {row["repository"]: row for row in report["adopters"]}
assert by_name["fleet"]["stale"] is True
assert report["summary"]["staleWarnings"] == 2
PY

drift_text="$(python3 "$REPORT" --workspace "$drift_ws" --mode adoption-drift \
  --validator-registry /nonexistent)"
python3 - "$drift_text" <<'PY'
import sys
text = sys.argv[1]
assert "wellmanifest adoption-drift report" in text, text
assert "bootloader" in text and "0.20.37" in text, text
assert "WARN" in text, text
assert "stale warnings (> 10 releases behind): 1" in text, text
PY

echo "fleet-report tests: PASS"
