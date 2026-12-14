---
name: parallel-dev
description: 並列開発の作業単位を決めるとき、スコープが混ざったとき、worktree / VP lane / stacked PR のどれを使うか迷ったときに使用。「隔離・出荷」2層モデルで道具を選ぶ判断スキル。
metadata:
  version: "0.4.0"
  tags: "parallel, worktree, vantage-point, stacked-pr, workflow"
---

# 隔離・出荷 — 並列開発2層モデル

## Core principle

**並列開発で本当に要るのは「実行の隔離」だけ。**

ビルド・テストが互いを壊さずに走ること — これが並列性の本体で、worktree が解く。
書き込みの帰属（どの変更がどの branch か）は、専用ブランチ + ハンク単位のコミットで足りる。

## 2層モデル

| 層 | 道具 | 解く問題 |
|---|---|---|
| **隔離** | worktree（小タスク = session worktree / 大タスク = **VP lane**） | テスト・ビルドが独立に走る |
| **出荷** | GitHub native stack（`gh stack`） | 依存 PR の列車。bottom merge で server-side cascading rebase |

worktree は「作業ディレクトリごと分ける」ので、隔離は構造的に保証される。
1つの作業コピーに複数スコープを同居させる方式は、テストが混合状態に対して走るため採らない。

ブランチの名前は隔離の道具に依らず同じ: `<stage>/<slug>`（`spike/` `wip/` `review/`）。session worktree でも VP lane でもブランチは `wip/<slug>`、ディレクトリ名も slug。ステージの意味と `git next` / `keep` / `drop` / `restack` / `sweep` は `branch-step`。

## 物理配置の規約（`~/repos/` を汚さない）

- **`~/repos/` 直下には repo の本体だけを置く**。隣接ディレクトリに `*-wt` / `*-worktrees` / `*--<slug>` を生やさない
- **VP あり環境**: 小タスク（agent spawn を伴わない軽量 worktree）も大タスク（VP lane）も、物理的な箱は **`<repo>/.vp/lanes/<slug>`** に一本化する（`.vp/` は `lanes/` と `sub-files.kdl` のみに保つ）
- **非 VP 環境**: フォールバックは **`<repo>/.worktrees/<slug>`**（gitignore 済み）の 1 箇所に固定する
- 検証ログ・スクショ・計測出力などの揮発物は repo の外（VP 環境は `~/.local/state/vp/scratch/<repo>/`、非 VP は `/tmp/<repo>/`）に逃がす

## 判断ルール

1. **小タスク（1セッションで完結）**
   → 軽量 worktree（VP あり環境なら `git worktree add -b wip/<slug> .vp/lanes/<slug> origin/nightly` 等で `.vp/lanes/<slug>` に置く。非 VP 環境は `.worktrees/<slug>`）。agent spawn はしない。

2. **大タスク（並列 orchestration・独立したビルド/テストが必要）**
   → 最初から VP lane（`vp flow handoff <name> --task-spec <file|->`）。
   VP が worktree を native 所有する（B方針）。

3. **メイン作業中に別スコープの修正が混ざった**（「ここでこのバグ直しちゃえ」）
   → 手は止めない。そのまま直し、コミット時に `git add -p` でハンク単位に割って
   別ブランチへ。混ざりを咎めず、後から割る。

4. **修正の検証・出荷を委譲したい**
   → `wip/<slug>` を渡して `vp flow handoff` で performer へ。performer は自分の
   worktree で test → `git next` で `review/` に上げて PR。自分は主線タスクに留まる。

5. **依存関係のある複数 PR を出す**
   → native stack で積む。親 PR が trunk（`nightly`）へ squash merge された後、手元の子ブランチを最新 trunk 上へ載せ替えるときは `git restack`（`branch-step`）を使う。

6. **ローカル相対パス依存を持つ隣接 repo が他セッションで dirty（複数 repo 横断開発）**
   → **Sibling Repo Worktree + gitignore 内 Symlink 隔離** を使う。隣接 repo 側で規約配置の隔離 worktree（`.vp/lanes/<slug>` または `.worktrees/<slug>`）を切り、呼び出し元 worktree の gitignore 内（相対パス解決先）に置いた symlink だけをその隔離 worktree に向ける。隣接 repo のルート作業ツリーを汚さず、PR マージ前でも複数 repo 横断のビルド・テスト検証を隔離できる。完了後は両方とも `git sweep --apply` で回収する。

## アンチパターン

- ❌ 小タスクを VP lane で起こす（Stand 二重起動・port 消費・`.vp/lanes/` 肥大）
- ❌ 大タスクを単一作業コピーで並列化する（実行隔離がない）
- ❌ 1つの作業コピーに複数スコープを同居させ、そこでのテスト結果を
  スコープ単体の正しさの根拠にする（単体の保証は worktree か CI の per-PR ビルドで取る）
- ❌ worktree を切ったまま放置して乱立させる、または `~/repos/` 直下に `*-wt` / `--slug` を生やす（作業コピーと build の成果物が増え、どれが生きているか分からなくなる。完了したら `git sweep --apply` で畳む）
