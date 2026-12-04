#!/usr/bin/env bash

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Work-admission queries own their private non-Git fixtures, alongside the
# related overlap checks. Keep all queries within the existing stage budget.
(
  work_start_fixture_root="$(mktemp -d "${TMPDIR:-/tmp}/new-project-work-start-test.XXXXXX")"
  trap 'rm -rf "$work_start_fixture_root"' EXIT INT TERM
  work_start_fixture_root="$(cd "$work_start_fixture_root" && pwd -P)"
  export TMPDIR="$work_start_fixture_root"
  export GIT_CEILING_DIRECTORIES="$work_start_fixture_root${GIT_CEILING_DIRECTORIES:+:$GIT_CEILING_DIRECTORIES}"
  python3 "$repo_root/tests/work_start_test.py"
)
cache="$repo_root/.subactor/cache"
if [[ -L "$repo_root/.subactor" || -L "$cache" ]]; then
  echo 'FAIL: overlap fixture cache must not be symlinked' >&2
  exit 1
fi
mkdir -p "$cache"
export TMPDIR="$cache"
fixture="$(mktemp -d "$cache/new-project-worktree-overlap.XXXXXX")"
cleanup() {
  rm -rf "$fixture"
}
trap cleanup EXIT INT TERM

# Installer regressions own their user configuration and never use the real home.
export HOME="$fixture/home"
export XDG_DATA_HOME="$fixture/xdg/data"
export XDG_STATE_HOME="$fixture/xdg/state"
export XDG_CONFIG_HOME="$fixture/xdg/config"
mkdir -p "$HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" "$XDG_CONFIG_HOME"

checker="$repo_root/scripts/worktree_overlap_check.py"
python3 "$repo_root/tests/worktree-pending-merge.test.py"
python3 "$repo_root/tests/worktree-default-base.test.py"
guard="$repo_root/scripts/worktree_guard.py"
workspace="$fixture/workspace"
primary="$workspace/sample"
linked="$primary/.worktrees/ticket-010--sample-a"
linked_b="$primary/.worktrees/ticket-011--sample-b"

mkdir -p "$workspace/.worktrees"
git init --quiet --initial-branch=main "$primary"
git -C "$primary" config user.email overlap-test@example.invalid
git -C "$primary" config user.name overlap-test
printf '%s\n' sample > "$primary/README.md"
printf '%s\n' src > "$primary/app.py"
printf '%s\n' /.worktrees/ /.subactor/ > "$primary/.gitignore"
mkdir -p "$primary/governance"
cp "$repo_root/governance/manifest.hub.json" "$primary/governance/manifest.hub.json"
cp "$repo_root/governance/ticket-activity.json" "$primary/governance/ticket-activity.json"
git -C "$primary" add README.md app.py .gitignore governance
git -C "$primary" commit --quiet -m initial
git -C "$primary" remote add origin git@github.com:example/sample.git
git -C "$primary" worktree add --quiet -b ticket/010-sample-a "$linked"
git -C "$primary" worktree add --quiet -b ticket/011-sample-b "$linked_b"

# All linked checkouts share one Git worktree registry. Count registry reads so
# this fixture catches a regression back to one `git worktree list` per path.
real_git="$(command -v git)"
mkdir -p "$fixture/bin"
cat > "$fixture/bin/git" <<EOF
#!/usr/bin/env bash
if [[ "\$*" == *"worktree list --porcelain"* ]]; then
  printf '%s\n' "\$((\$(cat "$fixture/worktree-list-count" 2>/dev/null || printf '0') + 1))" > "$fixture/worktree-list-count"
fi
exec "$real_git" "\$@"
EOF
chmod 700 "$fixture/bin/git"
printf '0\n' > "$fixture/worktree-list-count"
export PATH="$fixture/bin:$PATH"

# Same file dirtied in two worktrees — this is the merge-conflict precursor.
printf '%s\n' left > "$linked/app.py"
printf '%s\n' right > "$linked_b/app.py"

if python3 "$checker" --workspace-root "$workspace" --format json \
  > "$fixture/overlap.json"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
test "$(cat "$fixture/worktree-list-count")" -eq 1
python3 - "$fixture/overlap.json" "$linked" "$linked_b" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["schema"] == "new-project.worktree-overlap-report/v1"
assert report["status"] == "failed"
assert report["summary"]["errors"] >= 1
assert report["inventory"]["schema"] == "wellmanifest.worktrees/v5"
assert report["inventory"]["readOnly"] is True
codes = {finding["code"] for finding in report["findings"]}
assert "GOV-WORKTREE-OVERLAP-001" in codes
finding = next(
    item for item in report["findings"] if item["code"] == "GOV-WORKTREE-OVERLAP-001"
)
assert "app.py" in finding["evidence"]["overlappingPaths"]
assert {finding["evidence"]["left"], finding["evidence"]["right"]} == {
    sys.argv[2],
    sys.argv[3],
}
by_path = {item["path"]: item for item in report["inventory"]["entries"]}
assert by_path[sys.argv[2]]["classification"] == "canonical-v5"
assert by_path[sys.argv[3]]["classification"] == "canonical-v5"
PY

# Distinct files in two worktrees must pass the path check.
git -C "$linked" checkout -- app.py
git -C "$linked_b" checkout -- app.py
printf '%s\n' only-a > "$linked/left-only.txt"
printf '%s\n' only-b > "$linked_b/right-only.txt"
python3 "$checker" --workspace-root "$workspace" --format json > "$fixture/disjoint.json"
python3 - "$fixture/disjoint.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "passed", report
assert report["summary"]["errors"] == 0
assert report["summary"]["checkouts"] >= 3
PY

# Reproducible Python bytecode is runtime noise at both the repository root and
# below managed directories. The same nested cache path in two worktrees must
# not become a false source overlap.
mkdir -p "$linked/.governance/__pycache__" "$linked_b/.governance/__pycache__"
printf '%s\n' cache-a > "$linked/.governance/__pycache__/governance_check.cpython-313.pyc"
printf '%s\n' cache-b > "$linked_b/.governance/__pycache__/governance_check.cpython-313.pyc"
python3 "$checker" --workspace-root "$workspace" --format json > "$fixture/nested-cache.json"
python3 - "$fixture/nested-cache.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "passed", report["findings"]
PY

# Intent overlap without conflictsWith.
mkdir -p "$linked/project/ticket-010" "$linked_b/project/ticket-011"
cat > "$linked/project/ticket-010/README.md" <<'MD'
- **Status**: IN_PROGRESS
MD
cat > "$linked_b/project/ticket-011/README.md" <<'MD'
- **Status**: IN_PROGRESS
MD
printf '%s\n' '{"ticket":"ticket-010","allowedPaths":["src/**","app.py"],"conflictsWith":[],"workstream":"application"}' \
  > "$linked/project/ticket-010/intent.json"
printf '%s\n' '{"ticket":"ticket-011","allowedPaths":["app.py","docs/**"],"conflictsWith":[],"workstream":"application"}' \
  > "$linked_b/project/ticket-011/intent.json"

if python3 "$checker" --workspace-root "$workspace" --format json \
  > "$fixture/intent.json"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
python3 - "$fixture/intent.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert "GOV-WORKTREE-OVERLAP-002" in {item["code"] for item in report["findings"]}
PY

# Declared conflictsWith serializes the same scope.
python3 - "$linked_b/project/ticket-011/intent.json" <<'PY'
import json
from pathlib import Path
path = Path(__import__("sys").argv[1] if False else "")
PY
python3 -c '
import json
from pathlib import Path
path = Path("'"$linked_b"'/project/ticket-011/intent.json")
data = json.loads(path.read_text())
data["conflictsWith"] = ["ticket-010"]
path.write_text(json.dumps(data))
'
python3 "$checker" --workspace-root "$workspace" --format json > "$fixture/declared.json"
python3 - "$fixture/declared.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert "GOV-WORKTREE-OVERLAP-002" not in {item["code"] for item in report["findings"]}
assert report["status"] == "passed", report
PY

# Guard runner (once) uses the hub yaml when present.
if python3 -c "import yaml" >/dev/null 2>&1; then
  python3 "$guard" --root "$repo_root" --once --format json > "$fixture/guard.json" || true
  python3 - "$fixture/guard.json" <<'PY'
import json
import sys
from pathlib import Path
raw = Path(sys.argv[1]).read_text(encoding="utf-8").strip()
# The hub itself may already have overlapping new-project worktrees.
assert raw, "guard produced no output"
PY
fi

if python3 "$checker" --workspace-root "$fixture/missing" \
  > "$fixture/missing.out" 2>&1; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
grep -q '^GOV-WORKTREE-OVERLAP-003 ERROR:' "$fixture/missing.out"

# A primary still on the legacy Wellman scaffold manifest has no ticket
# contract until its first adoption merges (#692). Its linked adoption worktree
# must be auditable; a declared but malformed ticket contract still fails closed.
scaffold="$fixture/scaffold-workspace/viewer"
mkdir -p "$scaffold/.governance" "$scaffold/project"
git init --quiet --initial-branch=main "$scaffold"
git -C "$scaffold" config user.email overlap-test@example.invalid
git -C "$scaffold" config user.name overlap-test
printf '%s\n' '{"schema":"wellmanifest.manifest/v1","standard":{"id":"profile:baseline","version":"0.20.37"}}' \
  > "$scaffold/.governance/manifest.json"
printf '%s\n' /.worktrees/ > "$scaffold/.gitignore"
printf '%s\n' scaffold > "$scaffold/project/README.md"
git -C "$scaffold" add .gitignore .governance project
git -C "$scaffold" commit --quiet -m scaffold
git -C "$scaffold" remote add origin git@github.com:example/scaffold.git
git -C "$scaffold" worktree add --quiet -b ticket/017-adopt "$scaffold/.worktrees/ticket-017--adopt"
python3 "$checker" --workspace-root "$fixture/scaffold-workspace" --identity-of "$scaffold" \
  --focus-checkout "$scaffold/.worktrees/ticket-017--adopt" --format json > "$fixture/scaffold.json"
python3 - "$fixture/scaffold.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "passed", report["findings"]
assert not [item for item in report["findings"] if item["code"] == "GOV-WORKTREE-OVERLAP-003"]
PY
printf '%s\n' '{"schema":"wellmanifest.manifest/v1","ticket":{}}' > "$scaffold/.governance/manifest.json"
if python3 "$checker" --workspace-root "$fixture/scaffold-workspace" --identity-of "$scaffold" \
  > "$fixture/scaffold-malformed.out" 2>&1; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
grep -q '^GOV-WORKTREE-OVERLAP-003 ERROR:' "$fixture/scaffold-malformed.out"

# A merged-but-still-IN_PROGRESS ticket directory is present in every sibling
# worktree. Only the checkout whose branch is that ticket's branch is writing
# it, so a third worktree carrying stale copies must not be paired.
linked_c="$primary/.worktrees/ticket-012--sample-c"
git -C "$primary" worktree add --quiet -b ticket/012-sample-c "$linked_c"
python3 -c '
import json
from pathlib import Path
path = Path("'"$linked_b"'/project/ticket-011/intent.json")
data = json.loads(path.read_text())
data["conflictsWith"] = []
path.write_text(json.dumps(data))
'
mkdir -p "$linked_c/project"
cp -r "$linked/project/ticket-010" "$linked_c/project/ticket-010"
cp -r "$linked_b/project/ticket-011" "$linked_c/project/ticket-011"

# A stale IN_PROGRESS directory with no matching branch and no checkout
# changing its own ticket directory is unclaimed historical state. It must not
# reserve every worktree and multiply unrelated scope findings.
for checkout in "$linked" "$linked_b" "$linked_c"; do
  mkdir -p "$checkout/project/ticket-009"
  cat > "$checkout/project/ticket-009/README.md" <<'EOF'
# Stale ticket
- **Status**: IN_PROGRESS
EOF
  cat > "$checkout/project/ticket-009/intent.json" <<'EOF'
{"workstream":"stale","allowedPaths":["shared.txt"],"conflictsWith":[]}
EOF
done

if python3 "$checker" --workspace-root "$workspace" --format json \
  > "$fixture/attribution.json"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
python3 - "$fixture/attribution.json" "$linked" "$linked_b" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
scoped = [item for item in report["findings"] if item["code"] == "GOV-WORKTREE-OVERLAP-002"]
assert len(scoped) == 1, [item["evidence"] for item in scoped]
evidence = scoped[0]["evidence"]
assert {evidence["left"], evidence["right"]} == {sys.argv[2], sys.argv[3]}, evidence
assert sorted(evidence["tickets"]) == ["ticket-010", "ticket-011"], evidence
PY

# --report writes the JSON verdict where a scheduled scan can leave it.
cp "$repo_root/worktree-guard.yaml" "$workspace/worktree-guard.yaml"
python3 "$guard" --root "$workspace" --config "$workspace/worktree-guard.yaml" \
  --checker "$checker" --once --format json \
  --report "$fixture/state/report.json" >/dev/null || true
python3 - "$fixture/state/report.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["schema"] == "new-project.worktree-overlap-report/v1"
assert report["status"] in {"passed", "failed"}
PY

# The pyqual snippet is the contract between the runner and the installer.
python3 "$guard" --print-pyqual-stage > "$fixture/pyqual-snippet.json"
python3 - "$fixture/pyqual-snippet.json" <<'PY'
import json
import sys

snippet = json.load(open(sys.argv[1], encoding="utf-8"))
assert snippet["custom_tools"][0]["name"] == "worktree_guard"
assert snippet["custom_tools"][0]["allow_failure"] is False
assert snippet["stages"][0]["tool"] == "worktree_guard"
assert snippet["stages"][0]["optional"] is False
PY

# Installer: workspace units, plus a safe and idempotent pyqual insert.
if command -v systemd-escape >/dev/null 2>&1 && python3 -c "import yaml" >/dev/null 2>&1; then
  cat > "$fixture/pyqual.yaml" <<'YAML'
pipeline:
  name: fixture

  custom_tools:
    - name: existing
      binary: true
      command: true

  stages:
    - name: existing
      tool: existing
YAML
  XDG_DATA_HOME="$fixture/xdg/data" \
  XDG_STATE_HOME="$fixture/xdg/state" \
  XDG_CONFIG_HOME="$fixture/xdg/config" \
    "$repo_root/scripts/install-worktree-guard.sh" \
      --source "$repo_root" --workspace "$workspace" \
      --pyqual "$fixture/pyqual.yaml" --interval 300 > "$fixture/install.out"
test -f "$fixture/xdg/config/systemd/user/worktree-guard@.service"
test -f "$fixture/xdg/config/systemd/user/worktree-guard@.timer"
test -f "$fixture/xdg/config/systemd/user/worktree-guard@.path"
test -f "$fixture/xdg/data/worktree-guard/ticket_activity.py"
test -f "$fixture/xdg/data/worktree-guard/worktree_path_check.py"
  grep -q '^OnUnitActiveSec=300s$' "$fixture/xdg/config/systemd/user/worktree-guard@.timer"
  grep -q '^PathModified=%f/worktrees$' "$fixture/xdg/config/systemd/user/worktree-guard@.path"
  grep -q '^PathModified=%f/.worktrees$' "$fixture/xdg/config/systemd/user/worktree-guard@.path"
  python3 - "$fixture/pyqual.yaml" <<'PY'
import sys

import yaml

config = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
tools = [item["name"] for item in config["pipeline"]["custom_tools"]]
stages = [item["name"] for item in config["pipeline"]["stages"]]
assert tools == ["worktree_guard", "existing"], tools
assert stages == ["worktree-overlap", "existing"], stages
PY
  cp "$fixture/pyqual.yaml" "$fixture/pyqual.once.yaml"
  XDG_DATA_HOME="$fixture/xdg/data" \
  XDG_STATE_HOME="$fixture/xdg/state" \
  XDG_CONFIG_HOME="$fixture/xdg/config" \
    "$repo_root/scripts/install-worktree-guard.sh" \
      --source "$repo_root" --pyqual "$fixture/pyqual.yaml" > /dev/null
  cmp "$fixture/pyqual.once.yaml" "$fixture/pyqual.yaml"
fi

# A repository gate answers only for its own repository. A second, unrelated
# repository in the same workspace must not block it.
other="$workspace/other"
git init --quiet --initial-branch=main "$other"
git -C "$other" config user.email overlap-test@example.invalid
git -C "$other" config user.name overlap-test
printf '%s\n' other > "$other/other.py"
printf '%s\n' /.worktrees/ /.subactor/ > "$other/.gitignore"
git -C "$other" add other.py .gitignore
git -C "$other" commit --quiet -m initial
git -C "$other" remote add origin git@github.com:example/other.git
other_linked="$other/.worktrees/ticket-020--other-a"
git -C "$other" worktree add --quiet -b ticket/020-other-a "$other_linked"
printf '%s\n' dirty-here > "$other/other.py"
printf '%s\n' dirty-there > "$other_linked/other.py"

# Unscoped: both repositories are reported.
python3 "$checker" --workspace-root "$workspace" --format json \
  > "$fixture/two-repos.json" || true
# Scoped to "other": the sample repository's findings disappear.
python3 "$checker" --workspace-root "$workspace" --identity-of "$other" \
  --format json > "$fixture/scoped.json" || true
python3 - "$fixture/two-repos.json" "$fixture/scoped.json" <<'PY'
import json
import sys

wide = json.load(open(sys.argv[1], encoding="utf-8"))
scoped = json.load(open(sys.argv[2], encoding="utf-8"))
identities = {item["evidence"]["identity"] for item in wide["findings"]}
assert identities == {
    "remote:github.com/example/sample",
    "remote:github.com/example/other",
}, identities
assert wide["scope"] == "workspace", wide["scope"]
assert scoped["scope"] == "remote:github.com/example/other", scoped["scope"]
assert {item["evidence"]["identity"] for item in scoped["findings"]} == {
    "remote:github.com/example/other"
}, scoped["findings"]
# Discovery is still workspace-wide; only reporting is narrowed.
assert scoped["summary"]["checkouts"] == wide["summary"]["checkouts"]
PY

# A local commit gate answers only for conflicts involving the checkout being
# committed. Existing conflicts between two sibling worktrees remain visible
# to repository/workspace audits but cannot deadlock an unrelated third writer.
python3 "$checker" --workspace-root "$workspace" --identity-of "$primary" \
  --focus-checkout "$primary" --format json > "$fixture/focused-primary.json"
python3 - "$fixture/focused-primary.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "passed", report["findings"]
assert report["summary"]["checkouts"] >= 3
PY

# A repository gate must not fail on a sibling repository's ticket-activity
# policy drift: an unreadable activity registry in "other" stays visible to
# workspace scans but cannot block the gated repository's pre-commit.
mkdir -p "$other/governance"
cp "$repo_root/governance/manifest.hub.json" "$other/governance/manifest.hub.json"
cp "$repo_root/governance/ticket-activity.json" "$other/governance/ticket-activity.json"
git -C "$other" add governance
git -C "$other" commit --quiet -m governance
git_dir_other="$(git -C "$other" rev-parse --path-format=absolute --git-common-dir)"
mkdir -p "$git_dir_other/new-project"
printf '%s' 'not-json' > "$git_dir_other/new-project/terminal-receipts.json"
mkdir -p "$other/project/ticket-030"
cat > "$other/project/ticket-030/README.md" <<'MD'
- **Status**: IN_PROGRESS
MD
python3 "$checker" --workspace-root "$workspace" --identity-of "$primary" \
  --focus-checkout "$primary" --format json > "$fixture/activity-scoped.json"
python3 - "$fixture/activity-scoped.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "passed", report["findings"]
PY
if python3 "$checker" --workspace-root "$workspace" --format json \
  > "$fixture/activity-wide.json"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
python3 - "$fixture/activity-wide.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
codes = {item["code"] for item in report["findings"]}
assert "GOV-TICKET-ACTIVITY-001" in codes, codes
PY

# The runner picks repository scope on its own when --root is a checkout.
python3 "$guard" --root "$other" --config "$repo_root/worktree-guard.yaml" \
  --checker "$checker" --once --format json > "$fixture/auto-scope.json" || true
python3 - "$fixture/auto-scope.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["scope"] == "remote:github.com/example/other", report["scope"]
PY

# git exports GIT_DIR (and friends) into hooks. Inherited, they override
# `git -C <path>` and point every subprocess back at the committing repository,
# which collapses the workspace to one checkout and passes the gate. The
# checker must run git with those variables removed.
printf '%s\n' poisoned > "$linked/app.py"
printf '%s\n' poisoned-other > "$linked_b/app.py"
# pipefail would abort on the checker's intentional exit 1, so the count is
# taken from a pipeline allowed to report failure.
clean_count="$(python3 "$checker" --workspace-root "$workspace" --format json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["summary"]["checkouts"])' || true)"
test -n "$clean_count"
poisoned_report="$fixture/poisoned.json"
if GIT_DIR="$primary/.git" GIT_WORK_TREE="$primary" GIT_INDEX_FILE="$primary/.git/index" \
   python3 "$checker" --workspace-root "$workspace" --format json > "$poisoned_report"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
python3 - "$poisoned_report" "$clean_count" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["summary"]["checkouts"] == int(sys.argv[2]), (
    report["summary"]["checkouts"],
    sys.argv[2],
)
assert "GOV-WORKTREE-OVERLAP-001" in {item["code"] for item in report["findings"]}
PY
git -C "$linked" checkout -- app.py
git -C "$linked_b" checkout -- app.py

# --wire-hook must reach the directory git actually reads, and the resulting
# hook must refuse a commit that overlaps a sibling worktree.
hookrepo="$fixture/hookspace/hooked"
git init --quiet --initial-branch=main "$hookrepo"
git -C "$hookrepo" config user.email overlap-test@example.invalid
git -C "$hookrepo" config user.name overlap-test
git -C "$hookrepo" config core.hooksPath .githooks
printf '%s\n' base > "$hookrepo/shared.txt"
printf '%s\n' /.worktrees/ /.subactor/ > "$hookrepo/.gitignore"
git -C "$hookrepo" add shared.txt .gitignore
git -C "$hookrepo" commit --quiet -m initial
git -C "$hookrepo" remote add origin git@github.com:example/hooked.git
hooklinked="$hookrepo/.worktrees/ticket-030--hooked-a"
git -C "$hookrepo" worktree add --quiet -b ticket/030-hooked-a "$hooklinked"
mkdir -p "$hookrepo/.githooks"
printf '%s\n' '#!/usr/bin/env bash' 'set -euo pipefail' 'exit 0' \
  > "$hookrepo/.githooks/pre-commit"
chmod 0755 "$hookrepo/.githooks/pre-commit"
"$repo_root/scripts/install-worktree-guard.sh" --source "$repo_root" \
  --target "$hookrepo" --wire-hook > "$fixture/hookinstall.out"
test -x "$hookrepo/.githooks/pre-commit"
test -x "$hookrepo/.githooks/pre-commit-worktree-guard"
test -x "$hookrepo/.governance/ticket_activity.py"
test -x "$hookrepo/.governance/worktree_path_check.py"
test "$(tail -n 1 "$hookrepo/.githooks/pre-commit")" = 'exit 0'
test "$(grep -n 'pre-commit-worktree-guard' "$hookrepo/.githooks/pre-commit" | cut -d: -f1)" \
  -lt "$(grep -n '^exit 0$' "$hookrepo/.githooks/pre-commit" | cut -d: -f1)"

printf '%s\n' here > "$hookrepo/shared.txt"
printf '%s\n' there > "$hooklinked/shared.txt"
git -C "$hookrepo" add shared.txt
if git -C "$hookrepo" commit -m "overlapping" > "$fixture/blocked.out" 2>&1; then
  echo "pre-commit accepted an overlapping commit" >&2
  cat "$fixture/blocked.out" >&2
  exit 1
fi
if ! grep -q 'GOV-WORKTREE-OVERLAP-FAIL' "$fixture/blocked.out"; then
  echo "pre-commit failed without the expected overlap diagnostic" >&2
  cat "$fixture/blocked.out" >&2
  exit 1
fi

git -C "$hooklinked" checkout --quiet -- shared.txt
# Hook output goes to stderr; keep a passing suite quiet.
git -C "$hookrepo" commit --quiet -m "no longer overlapping" > /dev/null 2>&1

# Wiring twice must not duplicate the call.
"$repo_root/scripts/install-worktree-guard.sh" --source "$repo_root" \
  --target "$hookrepo" --wire-hook > /dev/null
test "$(grep -c pre-commit-worktree-guard "$hookrepo/.githooks/pre-commit")" -eq 1

# Before ticket-096, the installer emitted this exact legacy suffix: the
# generated guard call exists, but follows terminal success and is unreachable.
# Re-running the installer must migrate that known shape, not stop at the
# idempotency check and report a false success.
printf '%s\n' \
  '#!/usr/bin/env bash' \
  'set -euo pipefail' \
  'exit 0' \
  '' \
  '# worktree overlap guard (wellmanifest/new-project) - keep this last' \
  '"$(dirname "${BASH_SOURCE[0]}")/pre-commit-worktree-guard"' \
  > "$hookrepo/.githooks/pre-commit"
"$repo_root/scripts/install-worktree-guard.sh" --source "$repo_root" \
  --target "$hookrepo" --wire-hook > "$fixture/legacy-repair.out"
grep -q 'repaired unreachable pre-commit guard call' "$fixture/legacy-repair.out"
test "$(grep -c pre-commit-worktree-guard "$hookrepo/.githooks/pre-commit")" -eq 1
test "$(tail -n 1 "$hookrepo/.githooks/pre-commit")" = 'exit 0'
test "$(grep -n 'pre-commit-worktree-guard' "$hookrepo/.githooks/pre-commit" | cut -d: -f1)" \
  -lt "$(grep -n '^exit 0$' "$hookrepo/.githooks/pre-commit" | cut -d: -f1)"

# Touching the same path is only a proxy for conflicting. The verdict comes
# from a real in-memory merge, so branches editing different regions of one
# file pass, a stacked branch never conflicts with its own ancestor, and a
# merged leftover checkout is not a writer at all.
mspace="$fixture/mergespace"
mrepo="$mspace/app"
git init --quiet --initial-branch=main "$mrepo"
git -C "$mrepo" config user.email overlap-test@example.invalid
git -C "$mrepo" config user.name overlap-test
printf 'top\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\nbottom\n' > "$mrepo/wide.txt"
printf '%s\n' /.worktrees/ /.subactor/ > "$mrepo/.gitignore"
git -C "$mrepo" add wide.txt .gitignore
git -C "$mrepo" commit --quiet -m initial
git -C "$mrepo" remote add origin git@github.com:example/app.git
base="$(git -C "$mrepo" rev-parse HEAD)"

far_a="$mrepo/.worktrees/ticket-040--far-a"
far_b="$mrepo/.worktrees/ticket-041--far-b"
git -C "$mrepo" worktree add --quiet -b ticket/040-far-a "$far_a"
git -C "$mrepo" worktree add --quiet -b ticket/041-far-b "$far_b"

# Same file, opposite ends: git merges this without help.
python3 - "$far_a/wide.txt" head <<'PY'
import sys
path, where = sys.argv[1], sys.argv[2]
lines = open(path).read().split("\n")
lines[0] = "top changed by A"
open(path, "w").write("\n".join(lines))
PY
python3 - "$far_b/wide.txt" <<'PY'
import sys
path = sys.argv[1]
lines = open(path).read().split("\n")
lines[20] = "bottom changed by B"
open(path, "w").write("\n".join(lines))
PY
git -C "$far_a" commit --quiet -am "A edits the top"
git -C "$far_b" commit --quiet -am "B edits the bottom"

python3 "$checker" --workspace-root "$mspace" --format json > "$fixture/regions.json"
python3 - "$fixture/regions.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "passed", report["findings"]
PY

# Same lines: this is a real conflict and must fail.
printf 'top rewritten by A\n' > "$far_a/wide.txt"
printf 'top rewritten by B differently\n' > "$far_b/wide.txt"
git -C "$far_a" commit --quiet -am "A rewrites"
git -C "$far_b" commit --quiet -am "B rewrites"
if python3 "$checker" --workspace-root "$mspace" --format json > "$fixture/samelines.json"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
python3 - "$fixture/samelines.json" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
finding = next(
    item for item in report["findings"] if item["code"] == "GOV-WORKTREE-OVERLAP-001"
)
assert finding["evidence"]["overlappingPaths"] == ["wide.txt"], finding["evidence"]
PY

# A stacked branch cannot conflict with its own ancestor.
git -C "$far_b" reset --hard --quiet "$base"
stacked="$mrepo/.worktrees/ticket-042--stacked"
git -C "$mrepo" worktree add --quiet -b ticket/042-stacked "$stacked" ticket/040-far-a
printf 'top rewritten by A\nplus one more line\n' > "$stacked/wide.txt"
git -C "$stacked" commit --quiet -am "stacked on top of A"
python3 "$checker" --workspace-root "$mspace" --format json > "$fixture/stacked.json"
python3 - "$fixture/stacked.json" "$far_a" "$stacked" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
pairs = {
    frozenset((item["evidence"]["left"], item["evidence"]["right"]))
    for item in report["findings"]
    if item["code"] == "GOV-WORKTREE-OVERLAP-001"
}
assert frozenset((sys.argv[2], sys.argv[3])) not in pairs, report["findings"]
PY

# A merged, clean leftover is not a writer and must not be paired at all.
leftover="$mrepo/.worktrees/ticket-043--leftover"
git -C "$mrepo" worktree add --quiet -b ticket/043-leftover "$leftover" main
python3 "$checker" --workspace-root "$mspace" --format json > "$fixture/leftover.json"
python3 - "$fixture/leftover.json" "$leftover" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["summary"]["pendingCheckouts"] < report["summary"]["checkouts"]
for item in report["findings"]:
    evidence = item["evidence"]
    assert sys.argv[2] not in (evidence.get("left"), evidence.get("right")), evidence
PY

echo 'worktree overlap guard: PASS'

# A detached recovery inventory at the writer's HEAD is not a second source
# writer. Preserve its carrier data and registration; do not require cleanup.
snapshot_space="$fixture/snapshot-space"
snapshot_repo="$snapshot_space/app"
git init --quiet --initial-branch=main "$snapshot_repo"
git -C "$snapshot_repo" config user.email overlap-test@example.invalid
git -C "$snapshot_repo" config user.name overlap-test
printf 'initial\n' > "$snapshot_repo/app.py"
printf '/.worktrees/\n/.subactor/\n' > "$snapshot_repo/.gitignore"
git -C "$snapshot_repo" add .
git -C "$snapshot_repo" commit --quiet -m initial
git -C "$snapshot_repo" remote add origin git@github.com:example/snapshot-app.git
writer="$snapshot_repo/.worktrees/ticket-060--writer"
inventory="$snapshot_space/.worktrees/.quarantine/snapshot"
git -C "$snapshot_repo" worktree add --quiet -b ticket/060-writer "$writer"
printf 'shared implementation\n' > "$writer/app.py"
git -C "$writer" commit --quiet -am implementation
git -C "$snapshot_repo" worktree add --quiet --detach "$inventory" ticket/060-writer
mkdir -p "$inventory/project/ticket-061"
printf 'Unclassified preserved carrier\n' > "$inventory/project/ticket-061/README.md"
printf 'shared implementation\nnew work\n' > "$writer/app.py"
python3 "$checker" --workspace-root "$snapshot_space" --format json > "$fixture/inert-snapshot.json"
python3 - "$fixture/inert-snapshot.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
assert r['summary']['checkouts'] == 3, r
assert r['summary']['identitiesWithMultipleWorktrees'] == ['remote:github.com/example/snapshot-app'], r
assert r['status']=='passed', r['findings']
PY
test -f "$inventory/project/ticket-061/README.md"
test "$(git -C "$inventory" status --porcelain | wc -l)" -eq 1

# Genuine uncommitted changes on both sides remain a conflict.
printf 'independent unfinished work\n' > "$inventory/app.py"
if python3 "$checker" --workspace-root "$snapshot_space" --format json > "$fixture/two-dirty-writers.json"; then
  echo 'two real writers were accepted' >&2; exit 1
fi
python3 - "$fixture/two-dirty-writers.json" <<'PY'
import json,sys
report=json.load(open(sys.argv[1]))
assert any(x['code']=='GOV-WORKTREE-OVERLAP-001' and 'app.py' in x['evidence']['overlappingPaths'] for x in report['findings'])
PY
git -C "$inventory" checkout -- app.py
git -C "$writer" commit --quiet -am continuation
printf 'new descendant work\n' >> "$writer/app.py"
python3 "$checker" --workspace-root "$snapshot_space" --format json > "$fixture/ancestor-snapshot.json"

# Dirt on the older side competing with a descendant's new commit is real.
git -C "$writer" checkout -- app.py
printf 'different ancestor edit\n' > "$inventory/app.py"
if python3 "$checker" --workspace-root "$snapshot_space" --format json > "$fixture/ancestor-dirty.json"; then
  echo 'older dirty writer against a descendant delta was accepted' >&2; exit 1
fi
printf 'snapshot contribution regressions: PASS\n'

# Local repositories before remote creation still have one shared Git identity.
# The fixture retains competing dirty ancestor/descendant work from above.
git -C "$snapshot_repo" remote remove origin
if python3 "$checker" --workspace-root "$snapshot_space" --format json > "$fixture/local-only-conflict.json"; then
  echo 'local worktrees without origin escaped overlap detection' >&2; exit 1
fi
python3 - "$fixture/local-only-conflict.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
assert len(r['summary']['identitiesWithMultipleWorktrees']) == 1, r
assert any(x['code']=='GOV-WORKTREE-OVERLAP-001' for x in r['findings']), r
PY
printf 'local-only worktree identity: PASS\n'

# Performance & complexity invariants: single git status per inspected checkout
# and zero git merge-tree calls when shared-default contributions are disjoint.
python3 - "$checker" "$writer" <<'PY'
import importlib.util
from pathlib import Path
import sys

checker_path = Path(sys.argv[1])
writer_path = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("woc_perf", checker_path)
woc = importlib.util.module_from_spec(spec)
sys.modules["woc_perf"] = woc
spec.loader.exec_module(woc)

real_run_git = woc.run_git
status_calls = 0

def counting_run_git(path, *args):
    global status_calls
    if args and args[0] == "status":
        status_calls += 1
    return real_run_git(path, *args)

woc.run_git = counting_run_git
woc.inspect_checkout(writer_path, woc.DEFAULT_IGNORE)
assert status_calls == 1, f"expected 1 git status call per checkout, got {status_calls}"

first = woc.Checkout(
    path=writer_path,
    common_git_dir=writer_path / ".git",
    identity="remote:github.com/example/repo",
    head="a" * 40,
    branch="ticket/001-a",
    dirty=False,
    pending=True,
    dirty_paths=(),
    changed_paths=("src/a.py",),
    tickets=(),
    activity_errors=(),
)
second = woc.Checkout(
    path=writer_path,
    common_git_dir=writer_path / ".git",
    identity="remote:github.com/example/repo",
    head="b" * 40,
    branch="ticket/002-b",
    dirty=False,
    pending=True,
    dirty_paths=(),
    changed_paths=("src/b.py",),
    tickets=(),
    activity_errors=(),
)
woc.merge_base = lambda *_args: None
woc.changes_against_shared_default = lambda *_args: ({"src/a.py"}, {"src/b.py"}, True)

def forbid_merge_tree(*_args, **_kwargs):
    raise AssertionError("disjoint shared-default checkouts must not invoke git merge-tree")

woc.merge_tree_conflicts = forbid_merge_tree
assert woc.contested_paths(first, second, ()) == ()
PY
printf 'single-status and disjoint merge-tree short-circuit: PASS\n'

# A path can remain in repository A's registry after its directory is replaced
# by an independent clone B. Re-resolve that path, discover B's own registered
# checkout outside the initial workspace scan, and retain both conflict reports.
# Keep this topology in a fresh workspace: the preceding assertions create an
# unrelated repository, whose registry must not affect this exact read count.
stale_workspace="$fixture/stale-workspace"
stale_primary="$stale_workspace/sample"
stale_linked="$stale_primary/.worktrees/ticket-010--sample-a"
stale_linked_b="$stale_primary/.worktrees/ticket-011--sample-b"
mkdir -p "$stale_workspace/.worktrees"
git clone --quiet "$primary" "$stale_primary"
git -C "$stale_primary" config user.email overlap-test@example.invalid
git -C "$stale_primary" config user.name overlap-test
git -C "$stale_primary" remote set-url origin git@github.com:example/sample.git
git -C "$stale_primary" worktree add --quiet -b ticket/010-sample-a "$stale_linked"
git -C "$stale_primary" worktree add --quiet -b ticket/011-sample-b "$stale_linked_b"
printf 'stale-left\n' > "$stale_linked/app.py"
git -C "$stale_linked_b" checkout -- app.py
moved="$fixture/moved-stale-linked"
mv "$stale_linked" "$moved"
git clone --quiet "$stale_primary" "$stale_linked"
git -C "$stale_linked" remote set-url origin git@github.com:example/sample.git
git -C "$stale_linked" config user.email overlap-test@example.invalid
git -C "$stale_linked" config user.name overlap-test
outside="$fixture/registered-outside-workspace"
git -C "$stale_linked" worktree add --quiet -b ticket/012-independent-owned "$outside"
printf 'stale-linked\n' > "$stale_linked/app.py"
printf 'outside-registered\n' > "$outside/app.py"
printf '0\n' > "$fixture/worktree-list-count"

if python3 "$checker" --workspace-root "$stale_workspace" --format json \
  > "$fixture/independent-stale.json"; then
  status=0
else
  status=$?
fi
test "$status" -eq 1
test "$(cat "$fixture/worktree-list-count")" -eq 2
python3 - "$fixture/independent-stale.json" "$stale_linked" "$outside" <<'PY'
import json
import sys

report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["status"] == "failed"
assert report["summary"]["checkouts"] >= 4
finding = next(
    item for item in report["findings"] if item["code"] == "GOV-WORKTREE-OVERLAP-001"
)
assert "app.py" in finding["evidence"]["overlappingPaths"]
assert {finding["evidence"]["left"], finding["evidence"]["right"]} == {
    sys.argv[2],
    sys.argv[3],
}
PY
