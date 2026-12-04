"""Exercise publication Git behavior without network, Pages, or model calls."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/publish-news-release.sh"


class PublicationBaseTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.remote = self.root / "remote.git"
        self.writer = self.root / "writer"
        self.env = os.environ.copy()
        self.env.update({
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.org",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.org",
            "RUNNER_TEMP": str(self.root),
        })
        self.git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.git(self.root, "clone", str(self.remote), str(self.writer))
        public = self.writer / "data/public"
        public.mkdir(parents=True)
        for name in ("items.ndjson", "status.json", "digests.json"):
            (public / name).write_text("initial\n", encoding="utf-8")
        self.git(self.writer, "add", ".")
        self.git(self.writer, "commit", "-m", "initial")
        self.git(self.writer, "push", "origin", "main")
        self.event_sha = self.git(self.writer, "rev-parse", "HEAD")

        # Stub only external services and the separate catalog validator.
        # All checkout, commit, fetch, rebase and push operations are real Git.
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        for name, body in {
            "gh": 'if [[ "$1 $2" == "run list" ]]; then echo false; fi\n'
                  'if [[ "$1 $2" == "workflow run" ]]; then touch "$RUNNER_TEMP/pages"; fi\n',
            "python": 'touch "$RUNNER_TEMP/validated"\n',
        }.items():
            executable = bin_dir / name
            executable.write_text("#!/usr/bin/env bash\nset -e\n" + body, encoding="utf-8")
            executable.chmod(0o755)
        self.env["PATH"] = str(bin_dir) + os.pathsep + self.env["PATH"]

    def git(self, cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, env=self.env, check=True,
            text=True, capture_output=True,
        ).stdout.strip()

    def advance(self, path, value):
        (self.writer / path).write_text(value, encoding="utf-8")
        self.git(self.writer, "add", path)
        self.git(self.writer, "commit", "-m", "concurrent change")
        self.git(self.writer, "push", "origin", "main")

    def checkout(self, sha):
        worktree = self.root / "publisher"
        self.git(self.root, "clone", str(self.remote), str(worktree))
        self.git(worktree, "checkout", "--detach", sha)
        return worktree

    def publish(self, worktree):
        release = self.root / "release"
        release.mkdir()
        hashes = []
        for name in ("items.ndjson", "status.json", "digests.json"):
            content = (worktree / "data/public" / name).read_bytes()
            if name == "items.ndjson":
                content += b"new item\n"
            (release / name).write_bytes(content)
            hashes.append(f"{hashlib.sha256(content).hexdigest()}  {name}\n")
        (release / "SHA256SUMS").write_text("".join(hashes), encoding="utf-8")
        return subprocess.run(
            ["bash", str(SCRIPT), str(release)], cwd=worktree, env=self.env,
            text=True, capture_output=True,
        )

    def remote_file(self, path):
        return self.git(self.remote, "show", f"main:{path}")

    def test_queued_run_publishes_from_current_main_not_event_sha(self):
        self.advance("data/public/items.ndjson", "initial\nprevious run\n")
        base = self.git(self.writer, "rev-parse", "HEAD")
        self.assertNotEqual(base, self.event_sha)
        result = self.publish(self.checkout(base))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.remote_file("data/public/items.ndjson"),
                         "initial\nprevious run\nnew item")
        self.assertTrue((self.root / "validated").exists())
        self.assertTrue((self.root / "pages").exists())

    def test_stale_release_cannot_mix_with_concurrent_public_change(self):
        self.advance("data/public/digests.json", "reviewed edition\n")
        head = self.git(self.remote, "rev-parse", "main")
        result = self.publish(self.checkout(self.event_sha))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Public release base changed", result.stdout)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), head)
        self.assertEqual(self.remote_file("data/public/digests.json"), "reviewed edition")
        self.assertFalse((self.root / "validated").exists())
        self.assertFalse((self.root / "pages").exists())

    def test_code_only_advance_can_rebase_and_publish(self):
        self.advance("README.md", "updated docs\n")
        result = self.publish(self.checkout(self.event_sha))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.remote_file("README.md"), "updated docs")
        self.assertEqual(self.remote_file("data/public/items.ndjson"), "initial\nnew item")

    def test_workflow_binds_publish_to_collection_checkout(self):
        workflow = (ROOT / ".github/workflows/news-cycle.yml").read_text(encoding="utf-8")
        collect, publish = workflow.split("\n  publish:\n", 1)
        self.assertIn("base_sha: ${{ steps.checkout.outputs.commit }}", collect)
        self.assertIn("id: checkout\n        with:\n          ref: refs/heads/main", collect)
        self.assertIn("ref: ${{ needs.collect.outputs.base_sha }}", publish)


if __name__ == "__main__":
    unittest.main()
