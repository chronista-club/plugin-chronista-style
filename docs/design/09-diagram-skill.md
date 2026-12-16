# 09. diagram — 図と地に基づく、編集できる構成図スキル

> **Status**: Active
> **Related**: `mem_1Ci4VnncTr6uNKpu4m1XRd`（採用方針）、`mem_1Ci4VofdYTg5B4B1rVNzP9`（アクション）、`mem_1Ci4VqEaTtzpyM6JUfjEcv`（実例と知見の引き継ぎ）、design 08（Bun first）
> **対象**: `skills/diagram/SKILL.md`, `skills/diagram/scripts/diagram.ts`, `skills/diagram/examples/`, `tests/test_diagram.py`, `skills/spec-design-guide/SKILL.md`

## Abstract

Creo Memories の live 構成図で一度うまくいった作り方（構造を調べる → 図と地で階層を付ける → draw.io の編集できる図に起こす → 書き出して見る）を、どのレポでも使える `diagram` スキルにする。スキルが持つのは作法と、初版を起こす最小限の補助だけ。色・文字・アイコンの正本は Creo UI、図そのものは各プロジェクトが持つ。

## 責務の分担

| 持ち主 | 持つもの |
|---|---|
| `chronista-style` / `diagram` | 調べ方、視点の選択、図と地、配置と経路ラベル、draw.io への起こし方、書き出しと目視確認 |
| Creo UI | 色・文字のトークンと共通 Phosphor アイコンの正本 |
| 各プロジェクト | `docs/design/diagrams/` の `.drawio` 原本・閲覧用 SVG・対象固有の構成 |
| VP | 開く・Board に映す導線。生成は VP に依らない |

Mermaid は残す。文中の小さな図は `spec-design-guide` のまま Mermaid、あとから人が直す構成図だけ `diagram` へ。

## 成果物の形

- **`.drawio` が編集用の正本。** 箱・文字・線・アイコンは別々の `mxCell`。部品を持つもの（card / ground）は `group` にまとめ、線は group につなぐ（箱を動かすと線が付いてくる）
- **SVG は閲覧用。** `--embed-diagram --optimize-svg` で編集データを内包したまま軽くし、`--theme` を付けずに見る側の明暗へ追従させる
- **アイコンは埋め込む。** `image=data:image/svg+xml,<URL エンコードした SVG>`。外部 URL を持たず、ライセンス（`PHOSPHOR-LICENSE`）を隣に置く

## 生成補助 `scripts/diagram.ts`

Bun の単一ファイル（design 08 の既定）。`build <spec.json> --out <図.drawio> --creo-ui <dir>` の一つだけを持つ。

- **入力は座標つきの JSON。** 配置を決めるのはモデルで、補助は draw.io の XML の形と、踏んだ地雷（アイコンの埋め方、明暗両用のアイコン色、改行の `&#10;`）を引き受ける。自動レイアウトは持たない
- **色は名前で受ける。** `tone` / `fill` の名前を Creo UI のトークン（`tokens/color/themes/<theme>.json`）に引き、OKLCH を sRGB の hex に直す（draw.io の style は OKLCH を読めない）。文字の書体は `tokens/typography/family.json` の先頭（Gen Interface JP）、アイコンは `icons/catalog.json` に載っている名前だけ
- **等幅は UDEV Gothic 35NFLG。** card の `meta`・線のラベル・`mono: true` の text に使う。Creo UI の family トークンは root の一本だけで等幅の名前を持たない（スタックの 2 番目は `UDEV Gothic 35NF`）ので、この名前だけは補助の定数に置く（mako 裁定 2026-12-16「Gen Interface JP / UDEV Gothic 35NFLG (mono)で」）。Creo UI に等幅のトークンができたらそちらを読む
- **最終フォールバックはシステムフォント。** 本文はトークンの先頭書体に `system-ui, sans-serif`、等幅は `ui-monospace, monospace` を続ける。指定書体のない端末でも読めるようにし、同一の字幅までは保証しない。
- **Creo UI の場所は引数で受ける。** `--creo-ui` か `CREO_UI_DIR`。機械ごとの場所を決め打ちせず、無ければ取得方法を告げて止まる。Creo UI は公開 repo なので、どの環境でも `git clone` で揃う
- **入力の形と参照の整合は書く前に確かめる。** JSON の形、色の名前（知らない名前や hex）、id の重複・線のつなぎ先・アイコン名を model の段階で検査し、どこが違うかを一行で告げて止める。要る入力（ライセンスを含む）を読み切ってから書き、途中で落ちて図だけが残る状態を作らない。draw.io は壊れた参照を黙って捨てるので、出来上がった XML を後から解析して探すより手前で止める方が直線的
- **既存の出力を上書きしない。** `--force` 無しでは書かない。JSON は初版の足場で、起こした後の正本は `.drawio`（人が draw.io で直す）

出来上がった `.drawio` を後から検査する道具は作らない。構文は draw.io の書き出しそのものが、見た目は書き出した PNG を人とモデルが見ることが検査になる。

### なぜ JSON の仕様ファイルか

- 図ごとに生成スクリプトを書く形（元の実例）は、座標・文言・絶対パスが一本のスクリプトに混ざり、他のレポへ持ち出せなかった
- 補助を library として import させる形は、plugin の置き場所（cache のパス）が図の側に漏れる
- JSON を渡す CLI なら、補助の場所は呼ぶ瞬間だけ分かればよく、図の側に何も残らない。KDL first の既定とは異なるが、Bun が標準で読める形を選んだ（初版の足場で、保存する正本ではない）

## 検証したこと

2026-12-16、draw.io 32.8.8 / Creo UI `66deb79` / macOS。

- 匿名化サンプル（2 ページ、123 cell / アイコン 14）を補助で起こし、PNG を明暗 2 テーマ × 2 ページで書き出して目視。文字欠け・重なり・アイコン欠落なし
- 暗いテーマでアイコンが沈む問題を再現し、アイコンの色を `info-active` / `text.tertiary` に変えて解消を確認
- `--optimize-svg` で SVG が 1,420KB → 90KB。Quick Look（WebKit）で文字とアイコンの表示、明暗追従を確認
- SVG から `drawio --export --format xml` で編集データ（cell の id・parent・style）が戻ることを確認

- スキル本文と `examples/`・`scripts/` だけを渡した別のエージェントが、Creo UI のトークンとアイコンの流れを 1 ページの図にできた（文字欠け・重なりの直し 0 回）。そのとき型定義を読まないと分からなかった項目（ページの大きさ、card の内部寸法、線の `exit` / `entry` / `points`、未確認の描き方、README に書くこと）は SKILL.md の「JSON の項目」ほかに足した
- レビューで再現された欠陥（知らない色名が `undefined` のまま通る、ライセンスの読み込み前に図を書く、形の違う JSON で素の stack trace、弱い assertion）を、再現するテストを先に足してから直した

2026-12-16、利用者が draw.io の GUI 編集操作を確認済み。システムフォントへのフォールバックは macOS / draw.io 32.8.8 で、サンプルの指定書体名を存在しない名前にしたコピーを PNG 出力し、1 ページ目の日本語・等幅ラベルに文字欠け・重なりがないことを確認。SVG 出力にも本文・等幅のフォールバック指定が保持される。

未確認: 別マシンでのフォント fallback、Windows / Linux の draw.io、Creo UI を使わないプロジェクトでの運用。

## やってはいけない

- スキル側に色や文字の値、アイコンの写しを持つ（正本が二つになる）
- 補助に自動レイアウトや図の種類ごとのテンプレートを足す（配置の判断はモデルと人の仕事。補助が育つほど図が画一になる）
- 出来上がった `.drawio` を解析する検査器を手書きする（draw.io の書き出しと目視が検査。正規表現で XML を読み始めたら止まる）
- 同梱サンプルに実プロジェクトの構成を写す（公開 repo。文書用アドレスと `example.com` で匿名化する）
- `tests/test_diagram.py` を Creo UI の checkout に依存させる（CI に無い。テストは読む範囲だけの写しを一時ディレクトリに作る）

## Status log

- 2026-12-16: v0.39.0 に diagram スキルとシステムフォントへのフォールバックを同梱。
- 2026-12-16: mako「Systemフォントに最終的にfallbackがいいと思う」を反映。本文・等幅のフォールバックを生成補助とサンプルに追加。
- 2026-12-16: PR #21 を nightly に squash merge（`55ed32d`）し Active。GUI の編集操作と別端末のフォント表示は実機確認待ち。
- 2026-12-16: 書体を Gen Interface JP / UDEV Gothic 35NFLG（等幅）の二つに決定（mako）。
- 2026-12-16: `agent@creo-memories` からの handoff（`mem_1Ci4VqEaTtzpyM6JUfjEcv`）を受けて Draft。スキル本文・生成補助・匿名化サンプル・回帰テストを追加（`wip/diagram`）。
