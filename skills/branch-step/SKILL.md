---
name: branch-step
description: ブランチ名は「今どのステージにいるか」だけを語る。ステージ = prefix（spike / exp / wip / review）、slug は wip 以降不変。git next / keep / drop / restack / sweep でステージを進め・載せ替え・回収し、spike はローカル専用。ブランチを切る・進める・PR を開く・畳むとき、ブランチ名で迷ったときに使う。
metadata:
  version: "1.3.2"
  tags: "git, branch, workflow, parallel-dev, kanban"
  source: "mem_1CfZvzMGQyyyQJLqyZMyR8 (設計と裁定), mem_1CfZz3aDDKfmVm7uRs6w9Z (図), mem_1ChaZvsLJYyCFvuyFAMCB9 (restack), mem_1Chw6agX3xjHVDdRndQ7Lm (sweep)"
---

# Branch Step — ステージ = prefix、slug は wip 以降不変

> **名前は看板ではなくカンバンの列。** 一つの仕事に一つの slug。変わるのは今いるステージだけ。

設計の本文は [design 02](../../docs/design/02-branch-step-naming.md)。ここは使い方。

## ステージと語り手

| ステージ | 何をしている | 名前 | 語り手 |
|---|---|---|---|
| 0 | 思いついた。コード無し | ブランチなし | memory |
| 1 | 探っている。捨ててよい | `spike/<slug>` | ブランチ（**ローカル専用**） |
| 2 | 作っている | `wip/<slug>` | ブランチ |
| 3 | 見せている。PR が開いている | `review/<slug>` | ブランチ + PR |
| 4 | nightly に積まれた | ブランチは消える | nightly（`git branch --contains`）。`gh pr merge --squash --delete-branch` → `git sweep --apply` で worktree と残骸ブランチを回収 |
| 5 | main に出た | `vX.Y.Z` | main + tag（`git describe`）。nightly → main は `release` スキル（merge commit `--no-ff`）。**release は trunk を checkout している lead で行う**。lane からは出さない |
| 6 | 学びを残した | ブランチなし | memory |

別列: `exp/<slug>` = 生かしておく実験。掃除と停滞検知の対象外、閉じるのは本人だけ。
例外: `hotfix/<slug>` = main 起点の一列。main へ PR、tag、main を nightly へ back-merge。

slug はアクションの Branch slug と同じ（`[a-z0-9-]+`、完全一致で探す）。worktree のディレクトリ名も slug。
slug が不変なのは `wip/` 以降。`spike/` の名前は仮で、GO で `wip/` にするとき実装内容に合わなければ適切な slug に付け替える（spike はローカル専用なので `git branch -m spike/<old> wip/<new>` で済む。worktree があれば `git worktree move`）。アクションの Meta に書く slug もこの時点で決める。stack 形（`<stage>/<epic>/<part>`）は未決なので script は扱わない。
起点は全列 nightly なので名前に載せない。type（feat / fix）は commit message の仕事で、ブランチ名には載せない。

## 操作は五つ

```bash
git next [<slug>] [--memory mem_xxx] [--title "…"] [--no-pr] [--print-pr]
git keep [<slug>]
git drop [<slug>]
git restack [<slug>] [--from <old-base>] [--onto <ref>] [--no-fetch]
git sweep [--apply] [--days <N>] [--all-spikes] [--no-fetch] [--json]
git board
```

- **`git next` = 昇格**。`spike/` → `wip/`、`exp/` → `wip/`（どちらも GO の瞬間）、`wip/` → `review/`。slug を付け替えるなら `git next` ではなく `git branch -m`（spike はローカル専用なのでそれだけ。exp からなら remote の古い名前も消す）。
  review に入る時だけ **push して PR を開く**（base は trunk = `nightly`。local に無くても origin にあれば nightly、どちらにも無ければ `main`。body 最下部の `---` フッターに `Memory: <id>`）。
  順序は **push が先、rename が後**。push が失敗しても local の名前は変わらない。`wip/` の backup push があれば消して `review/` で押し直す。`review/` から先は rename しない — 直しは PR の中で回す。
  `--print-pr` は `gh` を呼ばず PR コマンドを印字する（push と rename は行う。本物の dry-run ではない）。
  `gh pr create` に失敗してもブランチは `review/` のまま残り、手で打つコマンドが出る。もう一度 `git next --memory` すれば PR 作成だけやり直す
- **`git keep`**: `spike/` → `exp/`。ここで初めて外に出る（初 push。失敗したら `spike/` に名前を戻す）
- **`git drop`**: `spike/` を削除。無言でよい。`wip/` 以降は消さない。未 commit の変更があれば止まる（捨てるなら stash、残すなら commit して `git keep`）
- **`git restack` = 最新 trunk 上への載せ替え**（Stacked PR の親 squash merge 後、および通常の trunk 追従）。既定で `origin/<trunk>` を fetch し、そのブランチが checkout されている worktree の中で `git rebase --onto <onto> <old-base>` を走らせる（lead の checkout は切り替えない）。
  親ブランチが 2 commit 以上あって `gh pr merge --squash` で 1 commit に潰れていても、累積 diff の `git patch-id --stable` を trunk 側の各 commit と突き合わせることで squash 済みの親区間（多段 stack も含む）を自動で見抜き、自分の差分だけを載せ替える。親ブランチ側に分岐後のレビュー修正が入って patch-id が変わったときは `--from <旧base>` で明示できる。push は自動では行わない（`review/` ならテスト確認後に `git push --force-with-lease`）
- **`git sweep` = 完了ブランチ・期限切れ spike・worktree の安全回収**。既定は **dry-run**（一覧表示のみで消さない）。`--apply` を付けたときだけ削除と `git worktree prune` を実行する。
  対象は「trunk にマージ済み / squash マージ済みの `review/*`・`wip/*`」「remote 消失済み（`[gone]`）の `review/*`」「`--days <N>`（既定 30 日）以上前の `spike/*`（`--all-spikes` で全 spike）」と、それらに紐づく clean な linked worktree。`exp/*`・`hotfix/*`・未 commit 変更のある dirty worktree・現在自分がいる linked worktree は常に保護してスキップする。`--json` で構造化出力でき、VP 等の横断ビューからそのまま呼んで描ける
- slug を省くと今いるブランチ。trunk 上や別のブランチからは slug を指定する。`git drop` を linked worktree の中で使うと、その worktree は detached になる（あとで `git worktree remove`）

### wip → review の門

- `git config branch-step.test '<cmd>'` があればそれを走らせ、exit 0 でなければ進めない。未設定なら「未設定」と告げて通す。テストは**そのブランチが checkout されている worktree の中**で走る。どこにも checkout されていない、または未 commit の変更があれば止まる（検査した中身と push する中身を同じにする）。git が `!` alias の子に渡す `GIT_DIR` / `GIT_PREFIX` 等は script の先頭で剥がすので、テストが一時 repo を作って git を呼んでも本物の repo には触れない
- PR を開くなら `gh` の存在と認証を push より前に確かめる（PR の無い `review/` を残さない）
- trunk との diff に `docs/` 以外の変更があり `docs/design/` に変更が無ければ**警告**（止めない。設計に触れたかは機械では決めきれない）。`verification` の「設計に触れた変更なら design が同じブランチ」はここで思い出す

## 呼び方 — plugin の `bin/` が PATH に入っているか

`git next` / `keep` / `drop` / `board` と `branch-step` の実体は、この plugin の `bin/` にある。

- **Claude Code**: 有効な plugin の `bin/` を Bash の PATH に足すので、そのまま `git next` と打てる
- **PATH に足さない環境（Codex など）**: `bin/` が PATH に無く alias も無ければ、`git next` は `'next' is not a git command` で止まる。旧 `install` の alias が残っていると、古いバージョンが動くか、消えたバージョンを指して失敗する。どちらの場合も、**命令ごとに**今の plugin の `bin/` を PATH の先頭に置いて呼ぶ

```bash
# <plugin の root> = この SKILL.md があるディレクトリの ../..（<root>/skills/branch-step/SKILL.md の <root>）
PATH="<plugin の root>/bin:$PATH" git next --memory mem_xxx
PATH="<plugin の root>/bin:$PATH" branch-step install
```

- root は**今読んでいるこの SKILL.md の場所**から求める。plugin の cache を探して一番新しいバージョンを選ぶ、パスを覚えておく、はしない（有効なバージョンと一致する保証が無い）
- 前置はその命令だけに効く。`export` しても次の shell 呼び出しには残らないものとして、毎回付ける
- plugin を更新した後は、新しい session でこの SKILL を読み直す。古い session が覚えている root は、更新で消えていることがある

## 導入

```bash
# repo ごとに一度（印も hook も今の repo だけ）
branch-step install
# 印だけ入れる（hook は repo 側で管理する repo）
branch-step install --no-hook
```

- `git next` / `keep` / `drop` / `board` は plugin の `bin/` にある（`git-next` 等）。git は PATH 上の `git-<name>` を subcommand として実行し、Claude Code は有効な plugin の `bin/` を PATH に足す。**plugin を更新するだけで新しい方が動く。`install` のやり直しは要らない**
- `install` は「この repo は branch-step を使う」印（`git config branch-step.enabled true`）を今の repo に書く。印の無い repo では `git next` 等は断る。旧 `install` が書いた alias が残っている repo は導入済みとして扱うので、移行のためのやり直しも要らない（PATH 上の命令が alias より先に動く）。`bin/` 経由で一度動くと、旧 alias を外して印に置き換える（alias が残ると、`bin/` を PATH に足さない環境で古いバージョンが黙って動くため）
- `--global` は印を全 repo に付ける。規約に乗っていない repo でも `git next` がブランチを動かすようになるので、agent は mako に確認してから
- 今いる repo の pre-push（`git rev-parse --git-path hooks`。`core.hooksPath` を尊重）に [hook](hooks/pre-push) を置く。`refs/heads/spike/*` の push を拒否する（`spike/x:wip/x` や `HEAD:wip/x` の別名も拒否、削除は通す）。`<sha>:refs/heads/…` のように sha を直に指す push は止められない（仕様。`spike/x~0:` のような revision 式は止める）。repo ごとに一度 `install` を走らせる
- **既存の別 pre-push がある repo**（`core.hooksPath = .githooks` で dispatcher を持つ等）では、hook は上書きせず案内だけ出して exit 0（印は入る）。spike の拒否が要るなら `hooks/pre-push` を dispatcher に vendor する（例: `.githooks/pre-push.d/10-branch-step`）。vendor した hook は plugin の更新で自動では追従しない

## 一覧が board

```bash
git board
```

`git for-each-ref` をステージの列で並べるだけ。`origin/review/*` = レビュー担当の受信箱、`wip/*` で committerdate が古いもの = 停滞、`spike/*` やマージ済み `review/*` の回収は `git sweep`（`exp/*` は対象外）:

```bash
git sweep              # 回収候補の下見（dry-run）
git sweep --apply      # clean な worktree ごと安全回収
```

`git push --all` は spike が 1 本でもあると hook が push 全体を止める。押すならブランチを指定する。VP は `git board` / `git sweep --json` の結果を描くだけ。

## やらないこと

- `review/` → `wip/` の rename（PR を draft に戻す）
- `train/<epic>`、expand / migrate / contract の三拍、VP lane 名の変更 — 案のまま design の「未決」に
- release の共通手順（nightly → main の merge commit と tag）— `release` スキルが固定点

## 言語について

bash で書いた（style の既定は Bun / TypeScript）。git subcommand と pre-push hook は runtime 依存を持ち込まないことが要件。構文は `tests/test_branch_step.py` の `test_scripts_parse` が見る。
