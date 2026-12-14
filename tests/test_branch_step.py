"""branch-step: git next / keep / drop と pre-push hook を一時 repo で検証する。
Run with python3 -m unittest discover -s tests -v. gh は呼ばない（--print-pr）。"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/branch-step/scripts/branch-step"
HOOK = ROOT / "skills/branch-step/hooks/pre-push"
BIN = ROOT / "bin"


class BranchStepTest(unittest.TestCase):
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
        # plugin の bin/（git-next 等）が PATH に入った session から走っても同じ結果にする。
        # git は PATH 上の git-<name> を alias より先に動かすので、残すと alias を見る test が別の実体を呼ぶ。
        # bin/ 経由の振る舞いは git_bin() が明示して見る
        self.env["PATH"] = os.pathsep.join(
            d for d in self.env.get("PATH", "").split(os.pathsep)
            if d and not (Path(d) / "git-next").exists())
        (base / "home").mkdir()
        self.origin = base / "origin.git"
        self.git("init", "--bare", "-q", str(self.origin), cwd=base)
        self.work = base / "work"
        self.git("clone", "-q", str(self.origin), str(self.work), cwd=base)
        self.git("checkout", "-q", "-b", "main")
        self.commit("init")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("checkout", "-q", "-b", "nightly")
        self.git("push", "-q", "-u", "origin", "nightly")
        self.git("config", "branch-step.enabled", "true")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None, check=True):
        return subprocess.run(["git", *args], cwd=cwd or self.work, env=self.env,
                              text=True, capture_output=True, check=check)

    def git_bin(self, *args, cwd=None, check=True):
        """plugin の bin/ を PATH の先頭に入れた git。Claude Code が有効な plugin の bin/ を PATH に足すのと同じ形。"""
        env = {**self.env, "PATH": f"{BIN}{os.pathsep}{self.env['PATH']}"}
        return subprocess.run(["git", *args], cwd=cwd or self.work, env=env,
                              text=True, capture_output=True, check=check)

    def commit(self, name, path=None):
        target = self.work / (path or f"{name}.txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(name + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", name)

    def step(self, *args, check=True):
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=self.work, env=self.env,
                              text=True, capture_output=True, check=check)

    def fake_gh(self, create_exit=0, view_exit=1):
        """auth status は成功、pr create / pr view の exit を指定できる偽 gh を PATH 先頭に置く。"""
        bindir = Path(self.tmp.name) / "fakebin"
        bindir.mkdir(exist_ok=True)
        body_out = Path(self.tmp.name) / "fake_gh_body.txt"
        gh = bindir / "gh"
        gh.write_text(f"""#!/bin/sh
case "$1 $2" in
  "auth status") exit 0 ;;
  "pr create")
    echo "fake-pr-created $*"
    shift 2
    while [ $# -gt 0 ]; do
      if [ "$1" = "--body" ]; then
        printf '%s' "$2" > "{body_out}"
        break
      fi
      shift
    done
    exit {create_exit}
    ;;
  "pr view") exit {view_exit} ;;
esac
exit 1
""")
        gh.chmod(0o755)
        return {**self.env, "PATH": f"{bindir}:{self.env['PATH']}"}

    def branch(self):
        return self.git("branch", "--show-current").stdout.strip()

    def local_branches(self):
        return set(self.git("for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split())

    def remote_branches(self):
        out = self.git("ls-remote", "--heads", "origin").stdout
        return {line.split("refs/heads/")[1] for line in out.splitlines()}

    def test_scripts_parse(self):
        for path, shell in ((SCRIPT, "bash"), (HOOK, "sh")):
            subprocess.run([shell, "-n", str(path)], check=True)
        self.assertTrue(os.access(SCRIPT, os.X_OK) and os.access(HOOK, os.X_OK))

    def test_push_failure_leaves_wip_untouched(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        self.git("remote", "set-url", "origin", str(Path(self.tmp.name) / "missing.git"))
        result = self.step("next", "--memory", "mem_T", "--print-pr", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.branch(), "wip/x", "push に失敗したら rename しない")

    # --- next ---

    def test_next_promotes_spike_to_wip_and_head_follows(self):
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        self.step("next")
        self.assertEqual(self.branch(), "wip/x")
        self.assertNotIn("spike/x", self.local_branches())

    def test_next_promotes_exp_to_wip_and_removes_remote_exp(self):
        self.git("checkout", "-q", "-b", "exp/x")
        self.commit("a")
        self.git("push", "-q", "-u", "origin", "exp/x")
        self.step("next")
        self.assertEqual(self.branch(), "wip/x")
        self.assertNotIn("exp/x", self.remote_branches())

    def test_next_wip_to_review_pushes_and_prints_pr_command(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        self.git("push", "-q", "-u", "origin", "wip/x")
        result = self.step("next", "--memory", "mem_TEST123", "--print-pr")
        self.assertEqual(self.branch(), "review/x")
        self.assertIn("review/x", self.remote_branches())
        self.assertNotIn("wip/x", self.remote_branches(), "wip の backup push は消す")
        self.assertIn("gh pr create", result.stdout)
        self.assertIn("--base nightly", result.stdout)
        self.assertIn("--head review/x", result.stdout)
        printed_cmd = result.stdout.strip().removeprefix("print-pr:").strip()
        env = self.fake_gh(create_exit=0, view_exit=1)
        subprocess.run(["bash", "-c", printed_cmd], cwd=self.work, env=env, text=True, check=True)
        self.assertEqual(
            (Path(self.tmp.name) / "fake_gh_body.txt").read_text(),
            "- a\n\n---\nMemory: mem_TEST123",
        )

    def test_open_pr_places_memory_in_bottom_footer_and_normalizes_prefix(self):
        self.git("checkout", "-q", "-b", "wip/footer")
        self.commit("first commit")
        self.commit("second commit")
        env = self.fake_gh(create_exit=0, view_exit=1)
        subprocess.run(["bash", str(SCRIPT), "next", "--memory", "mem_ABC"], cwd=self.work,
                       env=env, text=True, capture_output=True, check=True)
        body_path = Path(self.tmp.name) / "fake_gh_body.txt"
        self.assertEqual(
            body_path.read_text(),
            "- first commit\n- second commit\n\n---\nMemory: mem_ABC",
        )

        # --memory に "Memory: mem_xxx" が渡されても二重 "Memory: Memory:" にしない
        self.git("checkout", "-q", "-b", "wip/prefixed", "nightly")
        self.commit("only commit")
        subprocess.run(["bash", str(SCRIPT), "next", "--memory", "Memory: mem_PREF"], cwd=self.work,
                       env=env, text=True, capture_output=True, check=True)
        self.assertEqual(
            body_path.read_text(),
            "- only commit\n\n---\nMemory: mem_PREF",
        )

    def test_next_uses_main_when_nightly_is_absent(self):
        self.git("checkout", "-q", "main")
        self.git("branch", "-q", "-D", "nightly")
        self.git("push", "-q", "origin", "--delete", "nightly")
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        result = self.step("next", "--memory", "mem_T", "--print-pr")
        self.assertIn("--base main", result.stdout)

    def test_next_to_review_requires_memory_unless_no_pr(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        result = self.step("next", "--print-pr", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("フッター", result.stderr)
        self.assertNotIn("冒頭", result.stderr)
        self.assertEqual(self.branch(), "wip/x", "門で止まったら rename しない")
        self.assertNotIn("review/x", self.remote_branches())
        self.step("next", "--no-pr")
        self.assertEqual(self.branch(), "review/x")
        self.assertIn("review/x", self.remote_branches())
        # review/ で PR 未作成の再試行でも最下部フッターの案内を出す
        env = self.fake_gh(create_exit=0, view_exit=1)
        retry_no_mem = subprocess.run(["bash", str(SCRIPT), "next"], cwd=self.work,
                                      env=env, text=True, capture_output=True, check=False)
        self.assertNotEqual(retry_no_mem.returncode, 0)
        self.assertIn("フッター", retry_no_mem.stderr)
        self.assertNotIn("冒頭", retry_no_mem.stderr)

    def test_next_refuses_review_and_hotfix(self):
        for name in ("review/x", "hotfix/y"):
            self.git("checkout", "-q", "-b", name)
            self.commit(name.replace("/", "-"))
            result = self.step("next", check=False)
            self.assertNotEqual(result.returncode, 0, name)
            self.assertEqual(self.branch(), name)

    def test_next_gate_runs_configured_test_command(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        self.git("config", "branch-step.test", "false")
        result = self.step("next", "--memory", "mem_T", "--print-pr", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.branch(), "wip/x")
        self.git("config", "branch-step.test", "true")
        self.step("next", "--memory", "mem_T", "--print-pr")
        self.assertEqual(self.branch(), "review/x")

    def test_next_gate_warns_when_code_changed_without_design(self):
        (self.work / "docs/design").mkdir(parents=True)
        self.commit("design", "docs/design/01-a.md")
        self.git("push", "-q", "origin", "nightly")
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("code", "src/a.rs")
        result = self.step("next", "--memory", "mem_T", "--print-pr")
        self.assertIn("design", result.stderr)
        self.assertEqual(self.branch(), "review/x", "警告だけで止めない")
        self.git("checkout", "-q", "-b", "wip/y", "nightly")
        self.commit("code2", "src/b.rs")
        self.commit("design2", "docs/design/02-b.md")
        result = self.step("next", "--memory", "mem_T", "--print-pr")
        self.assertNotIn("design", result.stderr)

    def test_gate_runs_in_the_worktree_of_the_branch(self):
        self.git("checkout", "-q", "-b", "wip/g")
        self.commit("FAIL", "FAIL")
        self.git("checkout", "-q", "nightly")
        self.git("config", "branch-step.test", "test ! -e FAIL")
        result = self.step("next", "g", "--no-pr", check=False)
        self.assertNotEqual(result.returncode, 0, "どこにも checkout されていないブランチの門は走れない")
        self.assertIn("wip/g", self.local_branches())
        wt = Path(self.tmp.name) / "wt-g"
        self.git("worktree", "add", "-q", str(wt), "wip/g")
        result = self.step("next", "g", "--no-pr", check=False)
        self.assertNotEqual(result.returncode, 0, "ブランチの worktree に FAIL があるので門で止まる")
        self.assertIn("wip/g", self.local_branches())
        (wt / "FAIL").unlink()
        self.git("add", "-A", cwd=wt)
        self.git("commit", "-q", "-m", "fix", cwd=wt)
        self.step("next", "g", "--no-pr")
        self.assertEqual(self.git("branch", "--show-current", cwd=wt).stdout.strip(), "review/g")

    def test_gate_refuses_dirty_worktree(self):
        self.git("checkout", "-q", "-b", "wip/d")
        self.commit("FAIL", "FAIL")
        self.git("config", "branch-step.test", "test ! -e FAIL")
        (self.work / "FAIL").unlink()
        result = self.step("next", "--no-pr", check=False)
        self.assertNotEqual(result.returncode, 0, "未 commit の状態で門を通さない")
        self.assertIn("commit", result.stderr)
        self.assertEqual(self.branch(), "wip/d")
        self.assertNotIn("review/d", self.remote_branches())

    def test_trunk_is_nightly_when_only_remote_has_it(self):
        clone = Path(self.tmp.name) / "clone"
        self.git("clone", "-q", str(self.origin), str(clone), cwd=Path(self.tmp.name))
        self.assertNotIn("nightly", self.git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=clone).stdout)
        self.git("config", "branch-step.enabled", "true", cwd=clone)  # 印は clone ごと（local config）
        self.git("switch", "-q", "-c", "wip/f", "origin/nightly", cwd=clone)
        (clone / "f.txt").write_text("f\n")
        self.git("add", "-A", cwd=clone)
        self.git("commit", "-q", "-m", "f", cwd=clone)
        result = subprocess.run(["bash", str(SCRIPT), "next", "--memory", "mem_T", "--print-pr"],
                                cwd=clone, env=self.env, text=True, capture_output=True, check=True)
        self.assertIn("--base nightly", result.stdout)

    def test_next_exp_to_wip_pushes_wip_and_sets_upstream(self):
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        self.step("keep")
        self.step("next")
        self.assertEqual(self.branch(), "wip/x")
        self.assertIn("wip/x", self.remote_branches())
        self.assertNotIn("exp/x", self.remote_branches())
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "@{upstream}").stdout.strip(), "origin/wip/x")

    def test_print_pr_pushes_and_renames_without_calling_gh(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        result = self.step("next", "--memory", "mem_T", "--print-pr")
        self.assertIn("gh pr create", result.stdout)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "@{upstream}").stdout.strip(), "origin/review/x")

    def test_next_to_review_checks_gh_before_pushing(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        bindir = Path(self.tmp.name) / "nogh"
        bindir.mkdir()
        for tool in ("git", "bash", "sh", "awk", "grep", "wc", "dirname", "cat", "sed"):
            path = subprocess.run(["which", tool], text=True, capture_output=True, check=True).stdout.strip()
            (bindir / tool).symlink_to(path)
        env = {**self.env, "PATH": str(bindir)}
        result = subprocess.run(["bash", str(SCRIPT), "next", "--memory", "mem_T"], cwd=self.work,
                                env=env, text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gh", result.stderr)
        self.assertEqual(self.branch(), "wip/x")
        self.assertNotIn("review/x", self.remote_branches(), "gh が無いなら push もしない")

    def test_pr_create_failure_prints_command_and_can_be_retried(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("a")
        env = self.fake_gh(create_exit=1)
        result = subprocess.run(["bash", str(SCRIPT), "next", "--memory", "mem_T"], cwd=self.work,
                                env=env, text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gh pr create", result.stderr, "手で打てるコマンドを出す")
        self.assertEqual(self.branch(), "review/x")
        env = self.fake_gh(create_exit=0, view_exit=1)
        result = subprocess.run(["bash", str(SCRIPT), "next", "--memory", "mem_T"], cwd=self.work,
                                env=env, text=True, capture_output=True, check=True)
        self.assertIn("fake-pr-created", result.stdout, "review/ で PR が無ければ PR 作成だけやり直せる")
        env = self.fake_gh(create_exit=0, view_exit=0)
        result = subprocess.run(["bash", str(SCRIPT), "next"], cwd=self.work,
                                env=env, text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0, "PR があるなら review/ は語り手が PR。rename も再作成もしない")

    def test_slug_must_match_exactly_and_reject_stack_form(self):
        self.git("branch", "-q", "spike/epic/a")
        self.git("branch", "-q", "wip/epic/api")
        self.git("branch", "-q", "wip/epic/ui")
        for slug in ("epic", "*", "epic/a", "Epic", "a b"):
            result = self.step("drop", slug, check=False)
            self.assertNotEqual(result.returncode, 0, slug)
            self.assertNotIn("複数のステージ", result.stderr, slug)
        self.assertIn("spike/epic/a", self.local_branches())
        self.git("checkout", "-q", "spike/epic/a")
        result = self.step("next", check=False)
        self.assertNotEqual(result.returncode, 0, "stack 形は未決なので今いるブランチでも拒否")

    def test_drop_refuses_dirty_worktree(self):
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        (self.work / "dirty.txt").write_text("x\n")
        result = self.step("drop", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("keep", result.stderr)
        self.assertEqual(self.branch(), "spike/x")

    def test_install_defaults_to_local_and_rejects_unknown_scope(self):
        self.git("config", "--unset", "branch-step.enabled")
        self.step("install")
        self.assertEqual(self.git("config", "--local", "--get", "branch-step.enabled").stdout.strip(), "true")
        self.assertNotEqual(self.git("config", "--global", "--get", "branch-step.enabled", check=False).returncode, 0)
        self.assertNotEqual(self.step("install", "--locl", check=False).returncode, 0)
        self.step("install", "--global")
        self.assertEqual(self.git("config", "--global", "--get", "branch-step.enabled").stdout.strip(), "true")

        self.git("checkout", "-q", "-b", "wip/y")
        self.commit("b")
        self.assertNotEqual(self.step("drop", check=False).returncode, 0)
        self.assertIn("wip/y", self.local_branches())

    # --- install と pre-push hook ---

    def test_install_marks_repo_and_sets_hook_without_alias(self):
        self.git("config", "--unset", "branch-step.enabled")
        self.step("install")
        self.assertEqual(self.git("config", "--get", "branch-step.enabled").stdout.strip(), "true")
        self.assertNotEqual(self.git("config", "--get", "alias.next", check=False).returncode, 0,
                            "alias は書かない（バージョン入りの絶対パスを repo に残さない）")
        hook = self.work / ".git/hooks/pre-push"
        self.assertTrue(os.access(hook, os.X_OK))
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        self.git_bin("next")
        self.assertEqual(self.branch(), "wip/x")

    def test_install_never_writes_an_alias(self):
        """alias は plugin のバージョン入りの絶対パスを repo に残す。書く経路そのものを持たない。"""
        result = self.step("install", "--alias", check=False)
        self.assertNotEqual(result.returncode, 0, "--alias は無い")
        self.step("install")
        for name in ("next", "keep", "drop", "board"):
            self.assertNotEqual(self.git("config", "--get", f"alias.{name}", check=False).returncode, 0, name)

    def test_per_command_path_prefix_is_enough_where_bin_is_not_on_path(self):
        """Codex など plugin の bin/ を PATH に足さない環境の呼び方: 命令ごとに PATH を前置する。"""
        self.assertIsNone(__import__("shutil").which("git-next", path=self.env["PATH"]))
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        missing = self.git("next", check=False)
        self.assertNotEqual(missing.returncode, 0, "前置しなければ git next は見つからない")
        run = subprocess.run(f'PATH="{BIN}:$PATH" git next', shell=True, cwd=self.work, env=self.env,
                             text=True, capture_output=True, check=True)
        self.assertEqual(self.branch(), "wip/x", run.stderr)
        after = self.git("board", check=False)
        self.assertNotEqual(after.returncode, 0, "前置は その命令だけに効く。後続の shell には残らない")

    def test_install_skips_foreign_hook_and_still_marks_repo(self):
        self.git("config", "--unset", "branch-step.enabled")
        hook = self.work / ".git/hooks/pre-push"
        hook.write_text("#!/bin/sh\nexit 0\n")
        result = self.step("install")
        self.assertEqual(hook.read_text(), "#!/bin/sh\nexit 0\n", "上書きしない")
        self.assertIn("repo", result.stderr, "案内を出す")
        self.assertEqual(self.git("config", "--get", "branch-step.enabled").stdout.strip(), "true")

    def test_install_skips_repo_managed_hookspath(self):
        (self.work / ".githooks").mkdir()
        (self.work / ".githooks/pre-push").write_text("#!/bin/sh\nexit 0\n")
        self.git("config", "core.hooksPath", ".githooks")
        result = self.step("install")
        self.assertEqual((self.work / ".githooks/pre-push").read_text(), "#!/bin/sh\nexit 0\n")
        self.assertIn(".githooks", result.stderr)

    def test_install_no_hook_only_marks_repo(self):
        self.git("config", "--unset", "branch-step.enabled")
        self.step("install", "--no-hook")
        self.assertEqual(self.git("config", "--get", "branch-step.enabled").stdout.strip(), "true")
        self.assertFalse((self.work / ".git/hooks/pre-push").exists())

    # --- PATH 上の外部 subcommand（bin/git-next 等）と導入の印 ---

    def test_bin_git_next_runs_without_any_alias(self):
        self.assertNotEqual(self.git("config", "--get", "alias.next", check=False).returncode, 0)
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        self.git_bin("next")
        self.assertEqual(self.branch(), "wip/x")

    def test_bin_git_next_survives_alias_pointing_at_a_removed_plugin_version(self):
        """plugin を更新すると古いバージョンのフォルダは消える。alias がそこを指したままでも止まらない。"""
        self.git("config", "--unset", "branch-step.enabled")
        gone = "/nonexistent/chronista-style/0.0.1/skills/branch-step/scripts/branch-step"
        self.git("config", "alias.next", f'!"{gone}" next')
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        broken = self.git("next", check=False)
        self.assertNotEqual(broken.returncode, 0, "bin/ が PATH に無ければ、古い alias は今までどおり止まる")
        self.assertEqual(self.branch(), "spike/x")
        self.git_bin("next")
        self.assertEqual(self.branch(), "wip/x", "PATH 上の git-next が alias より先に動く。古い alias は導入の印として読む")

    def test_first_run_through_bin_retires_the_old_alias(self):
        """旧 alias を残すと、bin/ が PATH に無い環境で古いバージョンが黙って動くか、消えたパスで止まる。
        bin/ 経由で一度動いたら、印に置き換えて alias を消す。"""
        self.git("config", "--unset", "branch-step.enabled")
        for name in ("next", "keep", "drop", "board"):
            self.git("config", f"alias.{name}", f'!"{SCRIPT}" {name}')
        self.git("config", "alias.co", "checkout")
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        result = self.git_bin("next")
        self.assertEqual(self.branch(), "wip/x")
        self.assertIn("alias", result.stderr, "何をしたかを告げる")
        self.assertEqual(self.git("config", "--local", "--get", "branch-step.enabled").stdout.strip(), "true")
        for name in ("next", "keep", "drop", "board"):
            self.assertNotEqual(self.git("config", "--get", f"alias.{name}", check=False).returncode, 0, name)
        self.assertEqual(self.git("config", "--get", "alias.co").stdout.strip(), "checkout", "他の alias は触らない")
        bare = self.git("board", check=False)
        self.assertNotEqual(bare.returncode, 0, "前置なしは、古い実体が動くのではなく明確に止まる")
        self.assertIn("not a git command", bare.stderr)

    def test_old_global_alias_is_retired_in_the_global_scope(self):
        self.git("config", "--unset", "branch-step.enabled")
        for name in ("next", "keep", "drop", "board"):
            self.git("config", "--global", f"alias.{name}", f'!"{SCRIPT}" {name}')
        self.git_bin("board")
        self.assertEqual(self.git("config", "--global", "--get", "branch-step.enabled").stdout.strip(), "true")
        self.assertNotEqual(self.git("config", "--local", "--get", "branch-step.enabled", check=False).returncode, 0)
        self.assertNotEqual(self.git("config", "--get", "alias.next", check=False).returncode, 0)

    def test_refuses_repo_that_never_installed_branch_step(self):
        self.git("config", "--unset", "branch-step.enabled")
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        for cmd in (["next"], ["keep"], ["drop"], ["board"], ["restack"], ["sweep"]):
            result = self.git_bin(*cmd, check=False)
            self.assertNotEqual(result.returncode, 0, cmd)
            self.assertIn("branch-step install", result.stderr, cmd)
        self.assertEqual(self.branch(), "spike/x")
        self.assertIn("spike/x", self.local_branches())

    def test_bin_commands_run_from_a_subdirectory(self):
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a", path="sub/dir/a.txt")
        self.git_bin("next", cwd=self.work / "sub/dir")
        self.assertEqual(self.branch(), "wip/x")
        board = self.git_bin("board", cwd=self.work / "sub/dir")
        self.assertIn("wip/x", board.stdout + board.stderr)

    def test_bin_ships_every_subcommand_and_the_installer(self):
        for name in ("git-next", "git-keep", "git-drop", "git-board", "git-restack", "git-sweep", "branch-step"):
            self.assertTrue(os.access(BIN / name, os.X_OK), name)
        self.git("config", "--unset", "branch-step.enabled")
        env = {**self.env, "PATH": f"{BIN}{os.pathsep}{self.env['PATH']}"}
        subprocess.run(["branch-step", "install", "--no-hook"], cwd=self.work, env=env,
                       text=True, capture_output=True, check=True)
        self.assertEqual(self.git("config", "--get", "branch-step.enabled").stdout.strip(), "true")

    def test_pre_push_rejects_spike_and_allows_others(self):
        self.step("install")
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        result = self.git("push", "origin", "spike/x", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("spike", result.stderr)
        self.assertNotIn("spike/x", self.remote_branches())
        for src in ("spike/x", "HEAD", "@", "spike/x~0", "spike/x^{commit}"):
            result = self.git("push", "origin", f"{src}:refs/heads/wip/x", check=False)
            self.assertNotEqual(result.returncode, 0, f"spike を別名で押すのも拒否 ({src})")
        self.assertNotIn("wip/x", self.remote_branches())
        self.git("checkout", "-q", "-b", "wip/y")
        self.git("push", "-q", "origin", "wip/y")
        self.assertIn("wip/y", self.remote_branches())

    def test_pre_push_allows_deleting_remote_spike(self):
        self.git("checkout", "-q", "-b", "spike/x")
        self.commit("a")
        self.git("push", "-q", "origin", "spike/x")
        self.step("install")
        self.git("push", "-q", "origin", "--delete", "spike/x")
        self.assertNotIn("spike/x", self.remote_branches())

    def test_board_lists_step_refs(self):
        self.git("branch", "-q", "spike/a")
        self.git("branch", "-q", "wip/b")
        out = self.step("board").stdout
        self.assertIn("spike/a", out)
        self.assertIn("wip/b", out)

    # --- restack ---

    def _squash_merge_into_origin_nightly(self, source_branch, message="squash parent", extra_commit_first=False):
        """別 clone 上で origin/nightly に source_branch を squash merge して push する（gh pr merge --squash 相当）。"""
        merger = Path(self.tmp.name) / f"merger-{source_branch.replace('/', '-')}"
        self.git("clone", "-q", "-b", "nightly", str(self.origin), str(merger), cwd=Path(self.tmp.name))
        if extra_commit_first:
            (merger / "other-pr.txt").write_text("other\n")
            self.git("add", "-A", cwd=merger)
            self.git("commit", "-q", "-m", "other pr", cwd=merger)
        # work から source_branch の commit を fetch して squash merge
        self.git("fetch", "-q", str(self.work), f"{source_branch}:refs/tmp/src", cwd=merger)
        self.git("merge", "-q", "--squash", "refs/tmp/src", cwd=merger)
        self.git("commit", "-q", "-m", message, cwd=merger)
        self.git("push", "-q", "origin", "nightly", cwd=merger)

    def test_restack_auto_detects_squash_merged_parent_and_replays_only_child(self):
        # 親ブランチが 2 commit で shared.txt を作り、子ブランチがその上に 1 commit 積む
        self.git("checkout", "-q", "-b", "wip/parent")
        (self.work / "shared.txt").write_text("line1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "parent 1")
        (self.work / "shared.txt").write_text("line1\nline2\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "parent 2")

        self.git("checkout", "-q", "-b", "wip/child")
        (self.work / "shared.txt").write_text("line1\nline2\nline3\n")
        (self.work / "child.txt").write_text("child\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "child 1")

        # 別 PR に続いて親ブランチが origin/nightly へ squash merge され、親ブランチ自体は消える
        self._squash_merge_into_origin_nightly("wip/parent", extra_commit_first=True)
        self.git("branch", "-q", "-D", "wip/parent")

        # 素の git rebase origin/nightly だと parent 1 で add/add 競合するが、git restack は自動で旧 base を見抜く
        self.git_bin("restack")
        self.assertEqual(self.branch(), "wip/child")
        count = int(self.git("rev-list", "--count", "origin/nightly..wip/child").stdout.strip())
        self.assertEqual(count, 1, "子ブランチ自身の 1 commit だけが載せ替わる")
        self.assertEqual((self.work / "shared.txt").read_text(), "line1\nline2\nline3\n")
        self.assertEqual((self.work / "other-pr.txt").read_text(), "other\n")
        self.assertEqual((self.work / "child.txt").read_text(), "child\n")

    def test_restack_with_explicit_from_handles_parent_modified_before_squash(self):
        self.git("checkout", "-q", "-b", "wip/parent")
        (self.work / "doc.txt").write_text("header\n\nbody1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "p1")
        (self.work / "doc.txt").write_text("header\n\nbody1\nbody2\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "p2")
        fork_sha = self.git("rev-parse", "HEAD").stdout.strip()

        # 子を p2 から切る
        self.git("checkout", "-q", "-b", "wip/child")
        (self.work / "child-only.txt").write_text("mine\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c1")

        # 親にレビュー修正 p3 が入ってから squash merge（patch-id は p2 と一致しない）
        self.git("checkout", "-q", "wip/parent")
        (self.work / "doc.txt").write_text("HEADER-FIXED\n\nbody1\nbody2\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "p3 review fix")
        self._squash_merge_into_origin_nightly("wip/parent")

        self.git("checkout", "-q", "wip/child")
        self.git("branch", "-q", "-D", "wip/parent")
        self.step("restack", "--from", fork_sha)
        count = int(self.git("rev-list", "--count", "origin/nightly..wip/child").stdout.strip())
        self.assertEqual(count, 1)
        self.assertEqual((self.work / "doc.txt").read_text(), "HEADER-FIXED\n\nbody1\nbody2\n")
        self.assertEqual((self.work / "child-only.txt").read_text(), "mine\n")

    def test_restack_fetches_origin_trunk_by_default_and_respects_no_fetch(self):
        self.git("checkout", "-q", "-b", "wip/x")
        self.commit("mine")
        # 別 clone から origin/nightly を進める（self.work の origin/nightly は古いまま）
        other = Path(self.tmp.name) / "other"
        self.git("clone", "-q", "-b", "nightly", str(self.origin), str(other), cwd=Path(self.tmp.name))
        (other / "upstream.txt").write_text("up\n")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-q", "-m", "upstream", cwd=other)
        self.git("push", "-q", "origin", "nightly", cwd=other)

        self.step("restack", "--no-fetch")
        self.assertFalse((self.work / "upstream.txt").exists(), "--no-fetch は手元の origin/nightly を使う")

        self.step("restack")
        self.assertTrue((self.work / "upstream.txt").exists(), "既定では origin/nightly を fetch してから載せ替える")
        self.assertTrue((self.work / "mine.txt").exists())

    def test_restack_runs_in_target_worktree_without_switching_lead(self):
        self.git("checkout", "-q", "-b", "wip/parent")
        self.commit("p1", "p1.txt")
        self.commit("p2", "p2.txt")
        wt_child = Path(self.tmp.name) / "wt-child"
        self.git("worktree", "add", "-q", "-b", "wip/child", str(wt_child), "wip/parent")
        (wt_child / "c1.txt").write_text("c1\n")
        self.git("add", "-A", cwd=wt_child)
        self.git("commit", "-q", "-m", "c1", cwd=wt_child)

        # lead (self.work) は nightly に戻す
        self.git("checkout", "-q", "nightly")
        self._squash_merge_into_origin_nightly("wip/parent")
        self.git("branch", "-q", "-D", "wip/parent")

        # lead 上から slug 指定で restack
        self.step("restack", "child")
        self.assertEqual(self.branch(), "nightly", "lead の checkout は切り替えない")
        count = int(self.git("rev-list", "--count", "origin/nightly..wip/child").stdout.strip())
        self.assertEqual(count, 1)
        self.assertTrue((wt_child / "c1.txt").exists())

    def test_restack_refuses_dirty_unmounted_non_ancestor_from_and_hotfix(self):
        # 1. 未 checkout ブランチは拒否
        self.git("branch", "-q", "wip/unmounted")
        res = self.step("restack", "unmounted", check=False)
        self.assertNotEqual(res.returncode, 0)

        # 2. dirty worktree は拒否
        self.git("checkout", "-q", "-b", "wip/dirty")
        self.commit("a")
        (self.work / "dirty.txt").write_text("uncommitted\n")
        res = self.step("restack", check=False)
        self.assertNotEqual(res.returncode, 0)
        (self.work / "dirty.txt").unlink()

        # 3. 祖先でない --from は拒否
        self.git("checkout", "-q", "-b", "wip/other", "nightly")
        self.commit("unrelated")
        unrelated_sha = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("checkout", "-q", "wip/dirty")
        res = self.step("restack", "--from", unrelated_sha, check=False)
        self.assertNotEqual(res.returncode, 0)

        # 4. hotfix/ は --onto 無しでは拒否（main 起点なので nightly へ載せ替えない）
        self.git("checkout", "-q", "-b", "hotfix/urgent", "main")
        self.commit("hf")
        res = self.step("restack", check=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.branch(), "hotfix/urgent")

    def test_restack_handles_multi_level_stack_and_reports_conflict_guidance(self):
        # 2段の親 (p1 -> p2) が順に squash merge された後の孫 (p3) も自動検出で載せ替わる
        self.git("checkout", "-q", "-b", "wip/p1", "nightly")
        self.commit("p1a", "s1.txt")
        self.commit("p1b", "s1b.txt")

        self.git("checkout", "-q", "-b", "wip/p2")
        self.commit("p2a", "s2.txt")
        self.commit("p2b", "s2b.txt")

        self.git("checkout", "-q", "-b", "wip/p3")
        self.commit("p3a", "s3.txt")

        self._squash_merge_into_origin_nightly("wip/p1", message="squash p1")
        # p2 を先に restack してから squash merge
        self.git("checkout", "-q", "wip/p2")
        self.step("restack")
        self._squash_merge_into_origin_nightly("wip/p2", message="squash p2")

        # p3 は p1 分岐前のまま残っていた状態から一発で origin/nightly へ restack
        self.git("checkout", "-q", "wip/p3")
        self.git("branch", "-q", "-D", "wip/p1", "wip/p2")
        self.step("restack")
        count = int(self.git("rev-list", "--count", "origin/nightly..wip/p3").stdout.strip())
        self.assertEqual(count, 1, "孫自身の 1 commit だけが残る")
        for f in ("s1.txt", "s1b.txt", "s2.txt", "s2b.txt", "s3.txt"):
            self.assertTrue((self.work / f).exists(), f)

        # 本物の競合が起きたら非 0 で止まり、rebase --abort の案内が出る
        other = Path(self.tmp.name) / "conflict-origin"
        self.git("clone", "-q", "-b", "nightly", str(self.origin), str(other), cwd=Path(self.tmp.name))
        (other / "s3.txt").write_text("conflicting-upstream\n")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-q", "-m", "conflict on trunk", cwd=other)
        self.git("push", "-q", "origin", "nightly", cwd=other)

        res = self.step("restack", check=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("rebase --abort", res.stderr)
        self.git("rebase", "--abort")

    # --- sweep ---

    def test_sweep_dry_run_lists_candidates_without_deleting(self):
        # 1. squash merge 済みの review/sq
        self.git("checkout", "-q", "-b", "wip/sq", "nightly")
        self.commit("sq1", "sq1.txt")
        self.commit("sq2", "sq2.txt")
        self.git("checkout", "-q", "nightly")
        self.git("branch", "-m", "wip/sq", "review/sq")
        self._squash_merge_into_origin_nightly("review/sq", message="squash sq")

        # 2. 進行中の wip/active と 保護対象の exp/keep, hotfix/urgent
        self.git("checkout", "-q", "-b", "wip/active", "nightly")
        self.commit("act", "act.txt")
        self.git("checkout", "-q", "-b", "exp/keep", "nightly")
        self.commit("exp", "exp.txt")
        self.git("checkout", "-q", "-b", "hotfix/urgent", "main")
        self.commit("hf", "hf.txt")
        self.git("checkout", "-q", "nightly")

        res = self.step("sweep")
        self.assertIn("review/sq", res.stdout)
        self.assertNotIn("wip/active", res.stdout)
        self.assertNotIn("exp/keep", res.stdout)
        self.assertNotIn("hotfix/urgent", res.stdout)
        # dry-run なので消えていない
        self.assertIn("review/sq", self.local_branches())

    def test_sweep_apply_removes_merged_and_gone_review_with_clean_worktree(self):
        # 1. squash merge 済み + clean linked worktree
        wt_sq = self.work / ".vp/lanes/sq"
        self.git("worktree", "add", "-q", "-b", "review/sq", str(wt_sq), "nightly")
        (wt_sq / "sq.txt").write_text("sq\n")
        self.git("add", "-A", cwd=wt_sq)
        self.git("commit", "-q", "-m", "sq", cwd=wt_sq)
        self._squash_merge_into_origin_nightly("review/sq", message="squash sq")

        # 2. remote が削除された review/gone（PR マージ後の --delete-branch 相当）
        wt_gone = self.work / ".vp/lanes/gone"
        self.git("worktree", "add", "-q", "-b", "review/gone", str(wt_gone), "nightly")
        (wt_gone / "gone.txt").write_text("gone\n")
        self.git("add", "-A", cwd=wt_gone)
        self.git("commit", "-q", "-m", "gone", cwd=wt_gone)
        self.git("push", "-q", "-u", "origin", "review/gone", cwd=wt_gone)
        self.git("push", "-q", "origin", "--delete", "review/gone")

        # 3. 保護対象: wip/active と exp/keep
        self.git("checkout", "-q", "-b", "wip/active", "nightly")
        self.commit("act", "act.txt")
        self.git("checkout", "-q", "-b", "exp/keep", "nightly")
        self.commit("exp", "exp.txt")
        self.git("checkout", "-q", "nightly")

        self.step("sweep", "--apply")
        branches = self.local_branches()
        self.assertNotIn("review/sq", branches)
        self.assertNotIn("review/gone", branches)
        self.assertFalse(wt_sq.exists(), "clean な linked worktree も畳まれる")
        self.assertFalse(wt_gone.exists())
        self.assertIn("wip/active", branches)
        self.assertIn("exp/keep", branches)

    def test_sweep_skips_dirty_worktree_even_with_apply(self):
        wt_dirty = self.work / ".vp/lanes/dirty"
        self.git("worktree", "add", "-q", "-b", "review/dirty", str(wt_dirty), "nightly")
        (wt_dirty / "d.txt").write_text("d\n")
        self.git("add", "-A", cwd=wt_dirty)
        self.git("commit", "-q", "-m", "d", cwd=wt_dirty)
        self._squash_merge_into_origin_nightly("review/dirty", message="squash dirty")
        (wt_dirty / "uncommitted.txt").write_text("wip\n")

        res = self.step("sweep", "--apply")
        self.assertIn("review/dirty", self.local_branches(), "dirty worktree は保護する")
        self.assertTrue(wt_dirty.exists())
        self.assertIn("dirty", res.stdout + res.stderr)

    def test_sweep_expired_and_all_spikes_never_touches_old_exp(self):
        old_env = {**self.env, "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z", "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z"}
        self.git("checkout", "-q", "-b", "spike/old", "nightly")
        (self.work / "old.txt").write_text("old\n")
        self.git("add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", "old"], cwd=self.work, env=old_env, check=True)

        self.git("checkout", "-q", "-b", "exp/ancient", "nightly")
        (self.work / "anc.txt").write_text("anc\n")
        self.git("add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", "anc"], cwd=self.work, env=old_env, check=True)

        self.git("checkout", "-q", "-b", "spike/fresh", "nightly")
        self.commit("fresh", "fresh.txt")
        self.git("checkout", "-q", "nightly")

        # 既定 --days 30: spike/old のみ回収、spike/fresh と exp/ancient は残る
        self.step("sweep", "--apply", "--no-fetch")
        branches = self.local_branches()
        self.assertNotIn("spike/old", branches)
        self.assertIn("spike/fresh", branches)
        self.assertIn("exp/ancient", branches)

        # --all-spikes なら新しい spike/fresh も回収、exp/ancient は絶対に保護
        self.step("sweep", "--apply", "--all-spikes", "--no-fetch")
        branches = self.local_branches()
        self.assertNotIn("spike/fresh", branches)
        self.assertIn("exp/ancient", branches)

    def test_sweep_json_output_is_valid_and_structured(self):
        import json
        self.git("checkout", "-q", "-b", "review/j", "nightly")
        self.commit("j", "j.txt")
        self.git("checkout", "-q", "nightly")
        self._squash_merge_into_origin_nightly("review/j", message="squash j")

        res = self.git_bin("sweep", "--json")
        data = json.loads(res.stdout)
        self.assertEqual(data["trunk"], "nightly")
        self.assertFalse(data["applied"])
        names = [c["branch"] for c in data["candidates"]]
        self.assertIn("review/j", names)


if __name__ == "__main__":
    unittest.main()
