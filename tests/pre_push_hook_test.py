"""The managed pre-push hook refuses direct pushes to the declared target branch (GOV-PUSH-001)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from change_lease_safety_test import lease

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "template/files/pre-push.template.sh"


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check, env=env)


class PrePushHookTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="pre-push-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.repo = self.tmp / "repo"
        git(self.tmp, "init", "-q", "-b", "main", str(self.repo))
        hooks = self.repo / ".githooks"
        hooks.mkdir()
        shutil.copy2(HOOK, hooks / "pre-push")
        (hooks / "pre-push").chmod(0o755)
        git(self.repo, "config", "core.hooksPath", ".githooks")
        git(self.repo, "remote", "add", "origin", str(self.remote))
        (self.repo / "README.md").write_text("x\n")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-q", "-m", "init")
        self.seed = git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def reset_delivery(self) -> None:
        """Return the fixture to an unmerged, freshly allocated delivery."""
        primary = getattr(self, "primary", self.repo)
        if self.repo != primary and self.repo.exists():
            git(primary, "worktree", "remove", "-f", str(self.repo), check=False)
        git(primary, "branch", "-D", "ticket/001-example", check=False)
        git(self.remote, "branch", "-D", "ticket/001-example", check=False)
        git(primary, "reset", "--hard", "-q", self.seed, check=False)
        self.repo = primary
        self.install_writer()

    def advance_delivery(self) -> str:
        """Commit ticket work so the branch tip is not yet part of the target."""
        (self.repo / "README.md").write_text("ticket work\n")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-q", "-m", "ticket work")
        return git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def retire_delivery(self) -> None:
        """Model a finished, released delivery: worktree removed and lease released."""
        git(self.primary, "worktree", "remove", "-f", str(self.repo))
        self.writer_lease.update(phase="released", headSha="a" * 40)
        self.save_lease()

    def test_merged_ticket_ref_is_deletable_after_the_delivery_is_retired(self) -> None:
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            with self.subTest(source=str(source)):
                self.reset_delivery()
                for base in (self.repo, self.primary):
                    shutil.copy2(source, base / ".githooks/pre-push")
                    (base / ".githooks/pre-push").chmod(0o755)
                tip = self.advance_delivery()
                git(self.repo, "push", "origin", "ticket/001-example")
                merged = self.primary / "merged.txt"
                merged.write_text("merged\n")
                git(self.primary, "add", "merged.txt")
                git(self.primary, "commit", "-q", "-m", "merge delivery")
                git(self.primary, "merge", "-q", "--no-ff", "-m", "merge ticket", "ticket/001-example")
                self.assertTrue(git(self.primary, "merge-base", "--is-ancestor", tip,
                                    "refs/heads/main", check=False).returncode == 0)
                self.retire_delivery()
                result = git(self.primary, "push", "origin", ":ticket/001-example", check=False)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(git(self.remote, "rev-parse", "--verify",
                                     "refs/heads/ticket/001-example", check=False).stdout.strip(), "")

    def test_unmerged_ticket_ref_delete_is_refused_without_a_live_writer(self) -> None:
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            with self.subTest(source=str(source)):
                self.reset_delivery()
                for base in (self.repo, self.primary):
                    shutil.copy2(source, base / ".githooks/pre-push")
                    (base / ".githooks/pre-push").chmod(0o755)
                self.advance_delivery()
                git(self.repo, "push", "origin", "ticket/001-example")
                before = git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout.strip()
                self.retire_delivery()
                result = git(self.primary, "push", "origin", ":ticket/001-example", check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("GOV-CHANGE-LEASE-004", result.stdout + result.stderr)
                self.assertEqual(git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout.strip(), before)

    def install_writer(self, branch="ticket/001-example"):
        self.primary = self.repo
        self.writer_env = patch.dict(os.environ, {
            "NEW_PROJECT_WRITER_ACTOR": "agent:fixture",
            "NEW_PROJECT_WRITER_SESSION": "session-fixture",
            "NEW_PROJECT_LEASE_REVISION": "1", "NEW_PROJECT_FENCING_TOKEN": "1"})
        self.writer_env.start()
        self.addCleanup(self.writer_env.stop)
        self.repo = self.primary / ".worktrees/ticket-001--example"
        git(self.primary, "worktree", "add", "-q", "-b", branch, str(self.repo))
        for base in (self.primary, self.repo):
            managed = base / ".governance"
            managed.mkdir(exist_ok=True)
            shutil.copy2(ROOT / "scripts/change_lease_check.py", managed / "change_lease_check.py")
            shutil.copy2(ROOT / "subprojects/change-lease/change-lease.schema.json", managed / "change-lease.schema.json")
        (self.repo / ".githooks").mkdir(exist_ok=True)
        shutil.copy2(HOOK, self.repo / ".githooks/pre-push")
        (self.repo / ".githooks/pre-push").chmod(0o755)
        self.lease_path = self.primary / ".subactor/leases/ticket-001--example.json"
        self.lease_path.parent.mkdir(parents=True, exist_ok=True)
        self.writer_lease = lease()
        self.writer_lease.update(branchRef="refs/heads/" + branch, worktreeId="ticket-001--example",
            repositoryRef="local/" + hashlib.sha256(str(self.primary.resolve()).encode()).hexdigest())
        self.save_lease()

    def save_lease(self):
        self.lease_path.write_text(json.dumps(self.writer_lease))

    def test_other_session_push_and_force_push_leave_remote_unchanged(self):
        self.install_writer()
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            for base in (self.repo, self.primary):
                shutil.copy2(source, base / ".githooks/pre-push")
                (base / ".githooks/pre-push").chmod(0o755)
            git(self.repo, "push", "origin", "ticket/001-example")
            before = git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout
            (self.repo / "README.md").write_text(before)
            git(self.repo, "add", "README.md")
            git(self.repo, "commit", "--allow-empty", "-m", "another change")
            with patch.dict(os.environ, {"NEW_PROJECT_WRITER_SESSION": "second-session"}):
                for base in (self.repo, self.primary):
                    for force in ([], ["--force"]):
                        result = git(base, "push", *force, "origin", "ticket/001-example", check=False)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("GOV-CHANGE-LEASE-002", result.stdout + result.stderr)
                        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout, before)
            git(self.primary, "push", "--force", "origin", "ticket/001-example")

    def test_forced_rewrite_and_delete_require_the_writer(self):
        self.install_writer()
        git(self.repo, "push", "origin", "ticket/001-example")
        before = git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout
        (self.repo / "README.md").write_text("rewritten history")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "--amend", "-m", "rewritten seed")
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            shutil.copy2(source, self.repo / ".githooks/pre-push")
            with patch.dict(os.environ, {"NEW_PROJECT_WRITER_SESSION": "second-session"}):
                for args in (("--force", "origin", "ticket/001-example"),
                             ("origin", ":ticket/001-example")):
                    result = git(self.repo, "push", *args, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("GOV-CHANGE-LEASE-002", result.stdout + result.stderr)
                    self.assertEqual(git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout, before)
        git(self.repo, "push", "--force", "origin", "ticket/001-example")
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout,
                         git(self.repo, "rev-parse", "HEAD").stdout)

    def test_all_refs_and_profile_exceptions_are_fenced(self):
        self.install_writer()
        for name in ("local-audit", "main-only-files", "main-only-planfile"):
            self.profile(name)
            with patch.dict(os.environ, {"NEW_PROJECT_WRITER_SESSION": "another-session"}):
                result = git(self.repo, "push", "origin", "main", "ticket/001-example", check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("GOV-CHANGE-LEASE-002", result.stdout + result.stderr)
                self.assertEqual(git(self.remote, "show-ref", check=False).stdout, "")
        result = git(self.primary, "push", "origin", "main:ticket/002-unowned", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GOV-CHANGE-LEASE-001", result.stdout + result.stderr)

    def test_both_commit_hooks_fence_amends(self):
        self.install_writer()
        ticket = self.repo / "project/ticket-001"
        ticket.mkdir(parents=True)
        (ticket / "README.md").write_text("- **Status**: IN_PROGRESS\n")
        (self.repo / ".governance/worktree_guard.py").write_text("raise SystemExit(0)\n")
        for source in (ROOT / ".githooks/pre-commit", ROOT / "template/files/pre-commit.template.sh"):
            shutil.copy2(source, self.repo / ".githooks/pre-commit")
            (self.repo / ".githooks/pre-commit").chmod(0o755)
            (self.repo / "README.md").write_text(str(source))
            git(self.repo, "add", "README.md", "project/ticket-001/README.md")
            git(self.repo, "commit", "-m", "ticket-001 owner")
            (self.repo / "README.md").write_text(str(source) + " amend")
            git(self.repo, "add", "README.md")
            before = git(self.repo, "rev-parse", "HEAD").stdout
            with patch.dict(os.environ, {"NEW_PROJECT_WRITER_SESSION": "other-session"}):
                for args in (("commit", "-m", "ticket-001 other"), ("commit", "--amend", "--no-edit")):
                    result = git(self.repo, *args, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("GOV-CHANGE-LEASE-002", result.stdout + result.stderr)
                    self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout, before)
            git(self.repo, "commit", "--amend", "--no-edit")

    def test_missing_checker_blocks_commits_and_amends_without_changing_head(self):
        self.install_writer()
        ticket = self.repo / "project/ticket-001"
        ticket.mkdir(parents=True)
        (ticket / "README.md").write_text("- **Status**: IN_PROGRESS\n")
        (self.repo / ".governance/worktree_guard.py").write_text("raise SystemExit(0)\n")
        (self.repo / ".governance/change_lease_check.py").unlink()
        before = git(self.repo, "rev-parse", "HEAD").stdout
        for source in (ROOT / ".githooks/pre-commit", ROOT / "template/files/pre-commit.template.sh"):
            shutil.copy2(source, self.repo / ".githooks/pre-commit")
            (self.repo / ".githooks/pre-commit").chmod(0o755)
            (self.repo / "README.md").write_text(str(source))
            git(self.repo, "add", "README.md", "project/ticket-001/README.md")
            for args in (("commit", "-m", "ticket-001 missing checker"),
                         ("commit", "--amend", "--no-edit")):
                result = git(self.repo, *args, check=False)
                self.assertNotEqual(result.returncode, 0, str(source))
                self.assertIn("GOV-CHANGE-LEASE-001", result.stdout + result.stderr)
                self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout, before)

    def test_missing_checker_blocks_ticket_push_without_changing_remote(self):
        self.install_writer()
        (self.repo / ".governance/change_lease_check.py").unlink()
        before = git(self.remote, "show-ref", check=False).stdout
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            shutil.copy2(source, self.repo / ".githooks/pre-push")
            (self.repo / ".githooks/pre-push").chmod(0o755)
            result = git(self.repo, "push", "origin", "ticket/001-example", check=False)
            self.assertNotEqual(result.returncode, 0, str(source))
            self.assertIn("GOV-CHANGE-LEASE-001", result.stdout + result.stderr)
            self.assertEqual(git(self.remote, "show-ref", check=False).stdout, before)

    def test_real_hub_checker_fallback_allows_owner_commit_and_push(self):
        self.install_writer()
        scripts = self.repo / "scripts"
        scripts.mkdir()
        (self.repo / ".governance/change_lease_check.py").rename(scripts / "change_lease_check.py")
        shutil.copy2(self.repo / ".governance/change-lease.schema.json", scripts / "change-lease.schema.json")
        ticket = self.repo / "project/ticket-001"
        ticket.mkdir(parents=True)
        (ticket / "README.md").write_text("- **Status**: IN_PROGRESS\n")
        (self.repo / ".governance/worktree_guard.py").write_text("raise SystemExit(0)\n")
        for commit_hook, push_hook in (
                (ROOT / ".githooks/pre-commit", ROOT / ".githooks/pre-push"),
                (ROOT / "template/files/pre-commit.template.sh", HOOK)):
            for source, name in ((commit_hook, "pre-commit"), (push_hook, "pre-push")):
                shutil.copy2(source, self.repo / ".githooks" / name)
                (self.repo / ".githooks" / name).chmod(0o755)
            (self.repo / "README.md").write_text(str(commit_hook))
            git(self.repo, "add", "README.md", "project/ticket-001/README.md")
            git(self.repo, "commit", "-m", "ticket-001 real hub checker")
            git(self.repo, "push", "origin", "ticket/001-example")
            self.assertEqual(git(self.remote, "rev-parse", "refs/heads/ticket/001-example").stdout,
                             git(self.repo, "rev-parse", "HEAD").stdout)

    def manifest(self, branches: list[str]) -> None:
        (self.repo / ".governance").mkdir(exist_ok=True)
        (self.repo / ".governance/manifest.json").write_text(
            json.dumps({"schema": "new-project.governance/v2", "delivery": {"targetBranches": branches}}))

    def profile(self, name: str) -> None:
        (self.repo / ".governance").mkdir(exist_ok=True)
        (self.repo / ".governance/repository_policy.py").write_text(
            "import sys\nif '--profile' in sys.argv:\n    print(%r)\n" % name)

    def test_direct_push_to_main_is_refused(self) -> None:
        result = git(self.repo, "push", "origin", "main", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GOV-PUSH-001", result.stderr)
        self.assertEqual(git(self.remote, "branch", "--list", "main").stdout.strip(), "")

    def test_ticket_branch_push_is_allowed(self) -> None:
        self.install_writer()

        result = git(self.repo, "push", "origin", "ticket/001-example", check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_refspec_onto_main_from_another_branch_is_refused(self) -> None:
        git(self.repo, "switch", "-q", "-c", "ticket/002-example")
        result = git(self.repo, "push", "origin", "HEAD:main", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GOV-PUSH-001", result.stderr)

    def test_declared_target_branch_is_used(self) -> None:
        self.manifest(["master"])
        git(self.repo, "add", ".governance")
        git(self.repo, "commit", "-q", "-m", "manifest")
        self.assertEqual(git(self.repo, "push", "origin", "main", check=False).returncode, 0)
        result = git(self.repo, "push", "origin", "main:master", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("'master'", result.stderr)

    def test_main_only_profiles_push_to_main_by_design(self) -> None:
        for name in ("main-only-planfile", "main-only-files", "local-audit"):
            with self.subTest(profile=name):
                self.profile(name)
                result = git(self.repo, "push", "--force", "origin", "main", check=False)
                self.assertEqual(result.returncode, 0, result.stderr)


    def test_invalid_target_policy_never_pushes_custom_branch(self):
        git(self.repo, "branch", "stable")
        invalid = ["{ invalid", '{"delivery": null}', '{"delivery":{"targetBranches":null}}',
                   '{"delivery":{"targetBranches":[]}}', '{"delivery":{"targetBranches":[1]}}',
                   '{"delivery":{"targetBranches":[""]}}']
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            shutil.copy2(source, self.repo / ".githooks/pre-push")
            for value in invalid:
                with self.subTest(source=source, manifest=value):
                    self.manifest(["stable"])
                    (self.repo / ".governance/manifest.json").write_text(value)
                    result = git(self.repo, "push", "origin", "stable", check=False)
                    self.assertNotEqual(result.returncode, 0, result.stderr)
                    self.assertIn("GOV-PUSH-001", result.stderr)
                    self.assertEqual(git(self.remote, "show-ref", check=False).stdout, "")

    def test_prefixed_ticket_source_and_destination_require_writer(self):
        for source in (HOOK, ROOT / ".githooks/pre-push"):
            shutil.copy2(source, self.repo / ".githooks/pre-push")
            for ref in ("feature/ticket-001-unowned", "feature/ticket/001-unowned"):
                git(self.repo, "branch", ref, check=False)
                for spec in (ref, "main:" + ref):
                    with self.subTest(source=source, spec=spec):
                        result = git(self.repo, "push", "origin", spec, check=False)
                        self.assertNotEqual(result.returncode, 0, result.stderr)
                        self.assertIn("GOV-CHANGE-LEASE-001", result.stderr)
                        self.assertEqual(git(self.remote, "show-ref", check=False).stdout, "")

    def test_prefixed_ticket_commit_is_fenced_before_profile_exception(self):
        git(self.repo, "checkout", "-q", "-b", "feature/ticket-001-unowned")
        self.profile("local-audit")
        before = git(self.repo, "rev-parse", "HEAD").stdout
        for source in (ROOT / ".githooks/pre-commit", ROOT / "template/files/pre-commit.template.sh"):
            shutil.copy2(source, self.repo / ".githooks/pre-commit")
            (self.repo / ".githooks/pre-commit").chmod(0o755)
            result = git(self.repo, "commit", "--allow-empty", "-m", "unowned prefix", check=False)
            self.assertNotEqual(result.returncode, 0, str(source))
            self.assertIn("GOV-CHANGE-LEASE-001", result.stderr)
            self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout, before)

    def test_embedded_ticket_substrings_do_not_fence_ordinary_pushes(self):
        for hook_index, source in enumerate((HOOK, ROOT / ".githooks/pre-push")):
            shutil.copy2(source, self.repo / ".githooks/pre-push")
            for index, branch in enumerate(("noticket-001", "feature/noticket-001", "plain-ticket-001")):
                local = f"{branch}-source-{hook_index}"
                git(self.repo, "branch", local)
                for spec, destination in (
                    (f"{local}:ordinary-{hook_index}-{index}", f"ordinary-{hook_index}-{index}"),
                    (f"main:{branch}-destination-{hook_index}", f"{branch}-destination-{hook_index}"),
                ):
                    with self.subTest(source=source, spec=spec):
                        result = git(self.repo, "push", "origin", spec, check=False)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/" + destination).stdout,
                                         git(self.repo, "rev-parse", "HEAD").stdout)

    def test_embedded_ticket_substrings_are_not_native_commit_bindings(self):
        before = git(self.repo, "rev-parse", "HEAD").stdout
        for index, source in enumerate((ROOT / ".githooks/pre-commit", ROOT / "template/files/pre-commit.template.sh")):
            shutil.copy2(source, self.repo / ".githooks/pre-commit")
            (self.repo / ".githooks/pre-commit").chmod(0o755)
            for branch in ("noticket-001", "feature/noticket-001", "plain-ticket-001"):
                git(self.repo, "checkout", "-q", "-b", f"{branch}-{index}")
                (self.repo / "README.md").write_text(f"ordinary branch {branch}\n")
                git(self.repo, "add", "README.md")
                result = git(self.repo, "commit", "-m", "ordinary branch has no native ticket", check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("GOV-AGENT-HOST-001", result.stderr)
                self.assertNotIn("GOV-CHANGE-LEASE-001", result.stderr)
                self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout, before)

    def test_local_audit_adopter_does_not_fence_embedded_ticket_substrings(self):
        self.profile("local-audit")
        shutil.copy2(ROOT / "template/files/pre-commit.template.sh", self.repo / ".githooks/pre-commit")
        (self.repo / ".githooks/pre-commit").chmod(0o755)
        for branch in ("noticket-001", "feature/noticket-001", "plain-ticket-001"):
            git(self.repo, "checkout", "-q", "-b", branch)
            (self.repo / "README.md").write_text(f"local audit ordinary branch {branch}\n")
            git(self.repo, "add", "README.md")
            result = git(self.repo, "commit", "-m", "ordinary local audit change", check=False)
            self.assertEqual(result.returncode, 0, result.stderr)



if __name__ == "__main__":
    unittest.main()
