"""repo-hygiene: Read-only な Living Doc・配置・worktree の軽量衛生診断を検証する。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin/repo-hygiene"


class RepoHygieneTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "HOME": str(base / "home"),
            "GIT_CONFIG_GLOBAL": str(base / "home/.gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        (base / "home").mkdir()
        self.repo = base / "sample-repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "nightly")
        (self.repo / "src").mkdir()
        (self.repo / "src/app.rb").write_text("puts :ok\n")
        (self.repo / "AGENTS.md").write_text("# Agents\n\nSee [design](docs/design/01-core.md).\n")
        (self.repo / "docs/design").mkdir(parents=True)
        (self.repo / "docs/design/01-core.md").write_text(
            "# 01. Core\n\n> **Status**: Active\n> **対象**: `src/app.rb`, `src/*.rb`\n"
        )
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None, env=None):
        return subprocess.run(
            ["git", *args], cwd=cwd or self.repo, env=env or self.env,
            text=True, capture_output=True, check=True,
        )

    def run_hygiene(self, *args, check=True):
        return subprocess.run(
            [str(BIN), str(self.repo), *args], env=self.env,
            text=True, capture_output=True, check=check,
        )

    def test_bin_is_executable_and_clean_repo_reports_zero_findings(self):
        self.assertTrue(os.access(BIN, os.X_OK))
        # 正当な .vp/lanes と .vp/sub-files.kdl と .vp/lanes 配下の worktree は指摘しない
        (self.repo / ".vp/lanes").mkdir(parents=True)
        (self.repo / ".vp/sub-files.kdl").write_text('base-ref "nightly"\n')
        self.git("worktree", "add", "-q", "-b", "wip/ok", str(self.repo / ".vp/lanes/ok"), "nightly")

        res = self.run_hygiene("--json", "--strict")
        data = json.loads(res.stdout)
        self.assertEqual(data["summary"]["total"], 0, data["findings"])
        self.assertEqual(data["findings"], [])

        # linked worktree (.vp/lanes/ok) の中から実行しても自分自身を misplaced_worktree に誤検知しない
        in_wt = subprocess.run(
            [str(BIN), str(self.repo / ".vp/lanes/ok"), "--json", "--strict"],
            env=self.env, text=True, capture_output=True, check=True,
        )
        in_wt_data = json.loads(in_wt.stdout)
        self.assertEqual(in_wt_data["summary"]["total"], 0, in_wt_data["findings"])

    def test_flags_archive_dir_and_non_standard_or_deprecated_status(self):
        (self.repo / "docs/archive").mkdir(parents=True)
        (self.repo / "docs/archive/00-old.md").write_text("# old\n")
        (self.repo / "docs/design/02-dep.md").write_text("# 02\n\n> **Status**: Deprecated\n")
        (self.repo / "docs/design/03-weird.md").write_text("# 03\n\n> **Status**: 実装済み\n")
        (self.repo / "docs/spec").mkdir(parents=True)
        (self.repo / "docs/spec/01-nostatus.md").write_text("# 01\n\nNo status header here.\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "bad docs")

        res = self.run_hygiene("--json")
        data = json.loads(res.stdout)
        codes = {f["code"] for f in data["findings"]}
        self.assertIn("archive_dir", codes)
        self.assertIn("deprecated_doc", codes)
        self.assertIn("invalid_status", codes)
        self.assertIn("missing_status", codes)

    def test_flags_stale_draft_but_not_fresh_draft(self):
        old_env = {**self.env, "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z", "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z"}
        (self.repo / "docs/design/02-stale.md").write_text("# 02\n\n> **Status**: Draft\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "old draft", env=old_env)

        (self.repo / "docs/design/03-fresh.md").write_text("# 03\n\n> **Status**: Draft\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "fresh draft")

        res = self.run_hygiene("--json", "--stale-days", "14")
        data = json.loads(res.stdout)
        stale = [f for f in data["findings"] if f["code"] == "stale_draft"]
        self.assertEqual([f["path"] for f in stale], ["docs/design/02-stale.md"])

    def test_flags_broken_doc_target_and_agents_md_links(self):
        (self.repo / "docs/design/02-broken.md").write_text(
            "# 02\n\n> **Status**: Active\n> **対象**: `src/missing.rb`, `src/app.rb`\n"
        )
        (self.repo / "AGENTS.md").write_text(
            "# Agents\n\n- [ok](docs/design/01-core.md)\n- [bad](docs/design/99-nope.md)\n- [web](https://example.com)\n"
        )
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "broken refs")

        res = self.run_hygiene("--json")
        data = json.loads(res.stdout)
        codes = {(f["code"], f["detail"]) for f in data["findings"]}
        self.assertTrue(any(c == "broken_target_path" and "src/missing.rb" in d for c, d in codes), codes)
        self.assertTrue(any(c == "broken_local_ref" and "docs/design/99-nope.md" in d for c, d in codes), codes)

    def test_flags_scratch_clutter_in_dot_vp_and_repo_root(self):
        (self.repo / ".vp/lanes").mkdir(parents=True)
        (self.repo / ".vp/sub-files.kdl").write_text('base-ref "nightly"\n')
        (self.repo / ".vp/release-077.log").write_text("log\n")
        (self.repo / ".vp-scratch").mkdir()
        (self.repo / "debug.log").write_text("boom\n")

        res = self.run_hygiene("--json")
        data = json.loads(res.stdout)
        paths = {f["path"] for f in data["findings"] if f["code"] in ("vp_clutter", "repo_scratch")}
        self.assertIn(".vp/release-077.log", paths)
        self.assertIn(".vp-scratch", paths)
        self.assertIn("debug.log", paths)
        self.assertNotIn(".vp/lanes", paths)
        self.assertNotIn(".vp/sub-files.kdl", paths)

    def test_flags_worktree_outside_canonical_box(self):
        bad_wt = Path(self.tmp.name) / "sample-repo--stray"
        self.git("worktree", "add", "-q", "-b", "wip/stray", str(bad_wt), "nightly")
        good_wt = self.repo / ".worktrees/local"
        self.git("worktree", "add", "-q", "-b", "wip/local", str(good_wt), "nightly")

        res = self.run_hygiene("--json")
        data = json.loads(res.stdout)
        misplaced = [f for f in data["findings"] if f["code"] == "misplaced_worktree"]
        self.assertEqual(len(misplaced), 1, misplaced)
        self.assertIn("sample-repo--stray", misplaced[0]["path"])

    def test_strict_mode_exits_nonzero_when_findings_exist(self):
        (self.repo / ".vp").mkdir()
        (self.repo / ".vp/junk.log").write_text("x\n")
        non_strict = self.run_hygiene("--json", check=False)
        self.assertEqual(non_strict.returncode, 0)
        strict = self.run_hygiene("--json", "--strict", check=False)
        self.assertNotEqual(strict.returncode, 0)


if __name__ == "__main__":
    unittest.main()
