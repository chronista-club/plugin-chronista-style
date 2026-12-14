# 08. スクリプト・自動化の既定言語を Bun（TypeScript）first へ移行

> **Status**: Active
> **Related**: `mem_1ChxhixGtwqrxReDWyzehS`（mako 裁定の原文）、`mem_1ChxhmexfyvEg1eEuKQUht`（アクション）、design 02（ブランチのステージ）、design 06（hooks の実装言語）、design 07（repo-hygiene）
> **対象**: `skills/chronista-style/SKILL.md`, `skills/chronista-style/reference/design-judgments.md`, `skills/branch-step/SKILL.md`, `docs/design/06-hooks-ruby.md`, `docs/design/07-repo-hygiene.md`

## Abstract

`chronista-style` のスクリプト・自動化・小規模 CLI の既定言語を Ruby first から **Bun（TypeScript 単一ファイル実行）first** へ移行する。あわせて `plugin-chronista-style` 内の既存スクリプト・hook 群について、「据え置き（構造要件・既存基盤）」と「条件付きの段階移行候補」の線引きを明文化し、価値の薄い全面書き換えを防ぐ。

## なぜ Bun（TypeScript 単一ファイル実行）

- 従来の Ruby first は実運用でバージョン間の bundled gems 分離や Bundler / Homebrew 環境パスの摩擦が起きやすく、AI エージェントが標準ライブラリ内蔵の `python3` に流れがちだった
- `python3` はインデント制約でワンライナーやパイプライン合成が書きにくく、`venv` / `pip` などの歴史的負債もあり、Chronista の設計哲学（`data / calculations / actions` の分離・直線経路）に対して筋が良いとは言えない
- **Bun（単一ファイル TypeScript 実行）** は使い勝手と設計の筋を両立する:
  - 単一高速バイナリで `.ts` をトランスパイル不要・数 ms で直接実行でき、`mise` での環境管理も確立している
  - `Bun.$`（エスケープ安全なシェル統合）、`bun:sqlite`、`fetch`、`JSON`、`bun test` が 1 バイナリに標準内蔵されている
  - 構造的型付け・判別共用体・`.map().filter()` の直線チェインで `data / calculations / actions` を素直に表現でき、Claude / Codex / Gemini 全エンジンで一発完動率が高い

## 既存スクリプト・hook 群の線引き（段階移行 vs 据え置き）

今後新規に作るワンショット・グルー・小規模 CLI は **Bun（TypeScript 単一ファイル）** を既定とする。本リポジトリ内の既存資産は以下の 3 区分で扱う。

| 区分 | 対象 | 現行言語 | 方針と理由 |
|---|---|---|---|
| **据え置き（ランタイム依存ゼロが構造要件）** | `skills/branch-step/hooks/pre-push` | POSIX `sh` | **据え置き**。配布先 repo の `.git/hooks/pre-push` へコピーされるため、利用先に Bun / Ruby を要求しないことが要件（design 02 / 06） |
| **据え置き（ランタイム依存ゼロが構造要件）** | `skills/branch-step/scripts/branch-step`、`bin/git-*`、`bin/branch-step` | `bash` | **据え置き**。git subcommand として外部ランタイム依存なしで動き、回帰テストで安定稼働中 |
| **据え置き（ブートストラッパー）** | `bin/setup`、`bin/setup-windows` | `bash` | **据え置き**。`bun` 自体をインストールする入口のため `bash` 必須（すでに両スクリプトで `bun` を導入済み） |
| **当面据え置き・条件付きで段階移行候補** | `hooks/session_start.rb`、`hooks/fabrication_tripwire.rb`、`hooks/transcript.rb`、`hooks/hooks.json` | Ruby 2.6+ stdlib | **当面据え置き**。macOS 同梱の system ruby 2.6 で追加導入なしに動くことが配布上の強み（design 06）。後述の移行トリガーを満たしたときに別 PR で Bun 移行を検討する |
| **当面据え置き・条件付きで段階移行候補** | `bin/repo-hygiene` | Ruby 2.6+ stdlib | **当面据え置き**。hooks と同じく配布先の追加ランタイム依存を避け、1 秒未満の Read-only 診断として稼働中（design 07）。型安全や構造化検査を大きく広げる改修時に別 PR で Bun 移行を検討する |
| **据え置き（repo 内部の検証ハーネス）** | `scripts/{validate,sync-manifests,package}.py`、`tests/test_*.py`、`.mise.toml` | Python 3.12 | **据え置き**。「既存プロジェクトの実装言語に合わせる」枠。検証ハーネスの書き換え自体を目的にしない |

### 段階移行候補（`hooks/*.rb` / `bin/repo-hygiene`）を動かす条件

次のいずれかが満たされたときだけ、別アクション・別 PR で Bun へ移行する:

1. **配布前提の合意**: プラグインの利用前提として `bun` を明示要求してよい（macOS system ruby 依存を外す）と合意されたとき
2. **構造改修の節目**: 該当スクリプトに大きな機能追加や構造変更が必要になり、既存 Ruby 2.6 互換の制約（パターンマッチ・`filter_map` 禁止など）が足枷になったとき

移行時は design 06 の fail-open 契約（失敗を黙らせない、exit code 契約、Windows を含む起動確認）と同等のテストを先に揃えてから切り替える。

## やってはいけない

- 既定言語の変更に合わせて、安定稼働中の既存スクリプト（`hooks/*.rb`、`branch-step`、`tests/*.py` 等）を価値の薄い全面リライトに巻き込む
- `pre-push` や `git-*` サブコマンドに外部ランタイム依存（Bun / Ruby / Python）を持ち込む
- `bin/setup` / `bin/setup-windows` を `bun` 依存にする（ブートストラップの循環依存になる）
- `hooks/*.rb` の移行が完了していない段階で、macOS system ruby 2.6 の互換 CI ジョブ（`.github/workflows/validate.yml` の `hooks-system-ruby`）や `ruby -wc` 検査を外す

## Status log

- 2026-12-13: mako 裁定（`mem_1ChxhixGtwqrxReDWyzehS`）とアクション（`mem_1ChxhmexfyvEg1eEuKQUht`）を受けて Draft。`skills/chronista-style/SKILL.md`・`reference/design-judgments.md`・`skills/branch-step/SKILL.md` を Bun（TypeScript）first へ更新し、既存スクリプト・hook 群の線引きを整理（`wip/bun-first-style`）。
- 2026-12-14: PR #18 を nightly へ squash merge。Status を Active に昇格。
- 2026-12-14: v0.38.1 出荷。
