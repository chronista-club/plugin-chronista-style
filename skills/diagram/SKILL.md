---
name: diagram
description: レポの構造（通信・データフロー・責務・配備）を調べ、あとから人が draw.io で直せる構成図を作る。図と地で情報の階層を付け、.drawio を編集用の正本、SVG を閲覧用に置き、書き出して目で確かめる。「この通信構成を図にして」「構成図を描いて」「draw.io で図を」と言われたとき、文中の小さな Mermaid では足りない図が要るときに使う。
metadata:
  version: "0.1.0"
  tags: "diagram, drawio, architecture, documentation, creo-ui"
  source: "mem_1Ci4VnncTr6uNKpu4m1XRd (採用方針), mem_1Ci4VqEaTtzpyM6JUfjEcv (実例と知見)"
---

# Diagram — 図と地に基づく、編集できる構成図

> **図は読み手が構造をたどるための道具。** 描いた人しか直せない図は、最初の変更で古くなる。

設計の本文は [design 09](../../docs/design/09-diagram-skill.md)。ここは使い方。

## いつ使うか

- 構成・経路・責務を、文章より図でたどらせたいとき。あとから人が箱や線を動かして直す前提の図
- 文中の小さな流れ図は Mermaid のままでよい（`spec-design-guide`）。全部を draw.io に寄せない

## 誰が何を持つか

| 持ち主 | 持つもの |
|---|---|
| このスキル | 調べ方、視点の選び方、図と地、配置と経路の書き方、draw.io への起こし方、書き出しと確認 |
| Creo UI（[chronista-club/creo-ui](https://github.com/chronista-club/creo-ui)） | 色・文字のトークンと共通 Phosphor アイコンの正本。ここに写しを作らない |
| 各プロジェクト | `docs/design/diagrams/` の `.drawio` 原本と閲覧用 SVG、対象固有の構成 |
| VP（あれば） | 開く・Board に映す導線。図を作ること自体は VP に依らない |

## 進め方

1. **視点を一つ決める。** 通信、データフロー、責務、配備 — 読み手が知りたい構造に合わせる。一枚に全部を載せない
2. **調べる。** 設定・コード・実測から拾い、**確認した事実 / 計画 / 未確認**を分けて控える。未配備のものを稼働中として描かない
3. **図と地を設計する。** 主役（サービスと主経路）を明瞭に、所属領域と補足を淡くする。詳細が主経路を邪魔するならページを分ける（例: Network / Operations。分け方は図の目的で決める）
4. **経路に書く。** プロトコル・ポート・向き（接続を始める側から矢印）。状態は色だけで表さず、実線 = 稼働中 / 破線 = 計画のように線種と文言でも示し、凡例を図の中に置く
5. **`.drawio` に起こす。** 箱・文字・線・アイコンが別々に選べて、関連する部品は group になっていること
6. **書き出して見る。** 下の「確かめる」を通す。XML が通るだけでは完成にしない
7. **置く。** `.drawio`（正本）と SVG（閲覧用）、出典を書いた `README.md`、アイコンを使ったなら `PHOSPHOR-LICENSE` を `docs/design/diagrams/` に。design 文書から SVG を参照する

## 図と地

| 層 | 載せるもの | 見え方 |
|---|---|---|
| 図 | サービス、主経路、名前 | 白い面・濃い文字。強調したい経路だけ accent |
| 地 | ホスト・ネットワーク・実行環境などの所属、IP、補助情報 | 淡い面・小さく薄い文字 |
| 裏 | 証明書・認証・配備手順など、主経路を支える仕組み | 別ページ、または下段のメモ欄 |

アイコンは意味の手がかりとして要所に置く。文字の代わりにはしない（アイコンだけの箱を作らない）。

## 初版を起こす — `scripts/diagram.ts`

座標つきの JSON から `.drawio` を起こす補助（Bun）。場所は**この SKILL.md があるディレクトリの `scripts/`**。

```bash
bun <この SKILL.md のディレクトリ>/scripts/diagram.ts build <spec.json> \
  --out docs/design/diagrams/<名前>.drawio --creo-ui <Creo UI の checkout>
```

- JSON の書き方は [examples/sample-network.json](examples/sample-network.json) が実例（匿名化済み。起こした結果が [sample-network.drawio](examples/sample-network.drawio) と [sample-network.svg](examples/sample-network.svg)）。`nodes` は `card` / `ground` / `text` / `rect` / `icon`、`edges` は `from` / `to` に node の id、`planned: true` で破線。書いた順が重なりの順なので、`ground` を `card` より先に書く
- 色は名前で指す（`tone`: ink / sub / quiet / accent / warn、`fill`: base / ground / emphasis / surface …）。hex を書かない。値は Creo UI の `tokens/color/themes/<theme>.json`（既定 `sora-light`）から読む
- **Creo UI の場所は決め打ちしない。** 手元の checkout を探して `--creo-ui`（または `CREO_UI_DIR`）で渡す。無ければ repo の外（scratch）に `git clone --depth 1` する。使った revision は補助の出力に出るので、図の `README.md` に控える
- JSON は初版を作るための足場で、置き場は repo の外（scratch）。**起こした後の正本は `.drawio`**。補助は既存の出力を `--force` 無しでは上書きしない — 人が draw.io で開いて直している最中かもしれない。直しは draw.io か `.drawio` への直接編集で入れる
- 参照の整合（id の重複、線のつなぎ先、アイコン名）は書き出す前に補助が止める。補助を使わずに書く・直すなら、同じ点を自分で確かめる
- Creo UI を使わないプロジェクトでは、そのプロジェクトのデザイントークンに合わせて直接 `.drawio` を書く。この補助は Creo UI の形だけを読む

## 書き出す

```bash
# 閲覧用 SVG（編集データ入り・軽量）。--theme を付けないと、見る側の明暗に追従する SVG になる
drawio --export --format svg --embed-diagram --optimize-svg --border 32 --page-index 1 \
  --output docs/design/diagrams/<名前>.svg docs/design/diagrams/<名前>.drawio

# 確認用 PNG（repo の外へ）。明暗の両方を出す
drawio --export --format png --theme light --border 32 --page-index 1 --output <scratch>/p1-light.png <図.drawio>
drawio --export --format png --theme dark  --border 32 --page-index 1 --output <scratch>/p1-dark.png  <図.drawio>
```

`--page-index` は **1 始まり**。ページごとに書き出す。確認用の PNG は commit しない。

## 確かめる

書き出した PNG を開いて、自分の目で見る。

- [ ] 文字が箱からはみ出ていない・欠けていない（日本語は欧文より幅を取る）
- [ ] 線とラベルが、箱や他のラベルに重なっていない。短い線にラベルを載せて線種が読めなくなっていない
- [ ] アイコンが全部出ている
- [ ] 明るいテーマと暗いテーマの両方で、文字・線・アイコンが読める
- [ ] 稼働中 / 計画 / 未確認が、色を消しても区別できる。凡例がある
- [ ] draw.io で開いて、箱・文字・線・アイコンを一つずつ選べる。箱を動かすと線が付いてくる
- [ ] SVG から編集データを戻せる（`drawio --export --format xml --uncompressed --output <scratch>/back.xml <図.svg>` が図の XML を返す）
- [ ] 実在の秘密情報が載っていない。公開 repo に置く図は、アドレス・ホスト名・運用の詳細を載せてよいか見直す

`verification` の「完了を言う前に証拠」はここでも同じ。見ていない図を「できた」と言わない。

## やってはいけない

- **アイコンを `;base64` の data URI で style に書く。** draw.io の style は `;` 区切りなのでそこで切れ、アイコンが黙って消える。`image=data:image/svg+xml,<URL エンコードした SVG>` にする（補助はこの形で埋める）
- **アイコンを文字と同じ濃い色で塗る。** 埋め込んだ SVG は draw.io の暗いテーマで色が変換されず、暗い地に沈む。明暗どちらでも読める中間の明るさにする（補助は `info-active` / `text.tertiary` を使う）
- **アイコンを外部 URL で参照する。** 見る場所によって欠ける。埋め込み、素材のライセンスを隣に置く
- **`--optimize-svg` 無しの SVG を commit する。** 文字の代替画像が入って 1 枚 1MB を超える
- **人が直した `.drawio` を、JSON から作り直して上書きする。** 生成は初版だけ
- **実プロジェクトの構成を、サンプルや公開の場にそのまま写す。** 例にするなら匿名化する（文書用アドレス `192.0.2.0/24`・`198.51.100.0/24`、`example.com`）
- **図ができたことを、描かれた構成ができたことと混ぜる。** 計画の経路は破線のまま、実測で確かめた時点で図を更新する

## フォント

文字は Creo UI の `tokens/typography/family.json` の先頭（現行 Gen Interface JP）を指定する。見る端末に無ければ代替フォントで表示され、幅が変わる。図の `README.md` に一言書いておく。
