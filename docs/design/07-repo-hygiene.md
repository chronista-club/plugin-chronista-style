# 07. リポジトリデータの整理整頓 — 1A / 2B / 真の Living Doc / 責務境界

> **Status**: Active
> **Related**: `mem_1Chw6agX3xjHVDdRndQ7Lm`（設計裁定の原文）、`mem_1Chw6cVijDd5BLgBKcru2v`（アクション）、design 02（ブランチのステージ）
> **対象**: `bin/git-sweep`, `bin/repo-hygiene`, `skills/branch-step/scripts/branch-step`, `skills/chronista-style/SKILL.md`, `skills/parallel-dev/SKILL.md`, `skills/spec-design-guide/SKILL.md`, `skills/sdg/SKILL.md`, `skills/codeflow/SKILL.md`, `skills/release/SKILL.md`, `tests/test_repo_hygiene.py`, `tests/test_branch_step.py`

## Abstract

リポジトリに蓄積する作業データを寿命の異なる 4 層（揮発物・作業場・知識文書・外部記憶接点）に分け、「散らからない置き場規約」と「畳む・点検する出口」を `chronista-style` と `vantage-point` の責務境界に沿って整備する。

## Architecture

### 責務の境界線

- **`chronista-style`（単一 repo・VP 非依存）**: 置き場規約（1A / 2B）、真の Living Doc（`Draft | Active` のみ、アーカイブを working tree に残さない）、`git sweep`（ブランチと worktree の安全回収）、`repo-hygiene`（1 秒未満の Read-only 衛生診断、`--json` 出力）
- **`vantage-point`（`.vp/` 所有・物理回収・横断表示）**: `.vp/` を `lanes/` と `sub-files.kdl` に純化、XDG スクラッチ領域（`~/.local/state/vp/scratch/<repo>/`）の TTL 自動 GC、`.vp/lanes/` の軽量 worktree 管理、複数 repo 横断の可視化（`git board` / `git sweep --json` / `repo-hygiene --json` を呼んで描くだけ。規約の二重実装をしない）
- **`creo-memories`**: Why の永続先および PR マージ済み todo / 削除済み docs パス参照の照合接点

### 3 つの確定方針

1. **1A（揮発物は repo 外へ）**: ログ・スクショ・計測結果・一時メモは repo 外（VP 環境は `~/.local/state/vp/scratch/<repo>/`、非 VP は `/tmp/<repo>/`）に置く。repo 内や `.vp/` 直下へ一時物を置かない。
2. **2B（worktree の物理箱統一）**: `~/repos/` 直下には repo 本体だけを置く。VP あり環境は小タスクの軽量 worktree も大タスクの VP lane も `<repo>/.vp/lanes/<slug>` に一本化し、非 VP 環境は `<repo>/.worktrees/<slug>` とする。
3. **真の Living Doc（アーカイブを main レポに残さない）**: working tree の `docs/` には今生きている鏡（`Draft | Active` の 2 値）だけを置く。役目を終えた文書は `Deprecated` や `docs/archive/` として残さず `git rm` で削除し、古い情報は git のコミットログ（削除 commit に理由・後継を 1 行記載）と creo-memories から辿る。削除した連番は永久欠番。

## Implementation

- **`bin/git-sweep`**（実体は `skills/branch-step/scripts/branch-step` の `cmd_sweep`、bash）:
  - 既定は dry-run（Read-only）。`--apply` 指定時のみ削除と `git worktree prune` を実行。
  - 既存の `detect_squash_base` を再利用し、squash マージ済みの `review/*`・`wip/*` も `gh` なしで正確に検出する。さらに remote 消失済み（`[gone]`）の `review/*`、期限切れ `spike/*`（`--days` 既定 30 日、`--all-spikes`）を対象とする。
  - `exp/*`・`hotfix/*`・dirty worktree・現在自分がいる linked worktree は常に保護してスキップする。
  - `--json` で構造化出力し、VP 等の横断ビューから呼んで描ける。
- **`bin/repo-hygiene`**（Ruby 2.6+ stdlib のみ、1 秒未満、Read-only）:
  - 検査項目: `docs/archive/` 残存、`docs/{spec,design,guide}/*.md` の Status 2 値（`Draft | Active`）逸脱・ヘッダ欠損・放置 `Draft`（既定 14 日）、`対象:` パスおよび `AGENTS.md` / `CLAUDE.md` のローカル参照切れ、`.vp/` の規約外ファイル・repo 内未追跡ログ、`.vp/lanes/`・`.worktrees/` 外の規約外 worktree・prunable worktree。
  - `--json`（VP 連携用）と `--strict`（指摘ありで exit 1）を提供。既定は非ブロッキング（exit 0）で `release` スキルの現在地確認やオンデマンド点検から呼べる。

## やってはいけない

- 独立した「大掃除スキル」を増やして普段の開発フローから切り離す（誰も呼ばず死蔵する）。既存の出口（`git sweep`）と節目（`release` の `repo-hygiene`）に溶かす。
- `repo-hygiene` に自動修正（ファイル削除・書き換え）を混ぜる。診断（Calculation）と編集（Action）を分離し、書き換えは人の GO の後にのみ行う。
- VP 側に `chronista-style` の規約（Status 語彙・対象判定など）を二重実装する。VP は `git sweep --json` と `repo-hygiene --json` を呼んで描くだけにする。

## Status log

- 2026-12-12: Conception 裁定（`mem_1Chw6agX3xjHVDdRndQ7Lm`）に基づき作成・実装。`git sweep` と `repo-hygiene` を TDD で追加し、関連スキル 7 本を刷新。
- 2026-12-12: v0.38.0 出荷。
- 2026-12-13: スタイルの既定言語を Bun（TypeScript）first へ移行（design 08）。`bin/repo-hygiene` は配布先の追加ランタイム依存を避けるため当面 Ruby 2.6+ のまま据え置き、大きな機能拡張時に Bun 移行を検討する線引きに。
