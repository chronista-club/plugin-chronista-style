# 05. codeflow のステップ構成

> **Status**: Active
> **Related**: `mem_1CgYPcydRMs1DE88VjS4FL`（アクションと裁定）、design 02（ブランチのステージ）、design 04（PR のマージ判断）
> **対象**: `skills/codeflow/SKILL.md`, `skills/parallel-dev/SKILL.md`, `skills/spec-design-guide/SKILL.md`, `skills/branch-step/SKILL.md`, `skills/chronista-style/SKILL.md`

## Abstract

codeflow の流れを、文書と操作が**実際に起きる時点**に並べ直す。

```
Spark → Conception → GO → Spec → Design → Implementation → Guide → PR → Release（条件付き）→ Learning
```

branch-step のステージ（0 思いついた → 1 spike → 2 wip → 3 review → 4 nightly → 5 main → 6 学び）と対応する。GO = spike → wip の瞬間、PR = wip → review → nightly、Release = nightly → main。

## 何を動かしたか

| 前 | 後 | 理由 |
|---|---|---|
| `SDG → Branch & PR → Implementation` | `Spec → Design → Implementation → Guide → PR` | 「Branch & PR」は時点の違う二つ（ブランチは実装の前、PR は後）を一つにしていた。guide には流れ上の居場所が無かった |
| Branch が独立のステップ | GO に吸収 | spike は Conception 中に切られ、GO で wip に昇格する。ブランチの誕生はステップではなく GO の瞬間の一手 |
| SDG 一つ | Spec / Design / Guide | 書ける時点が違う。spec / design はコードの前、guide は動いたものを見てから |
| アクションを閉じる・design を Active にするのは Release | PR のマージ時 | Release は条件付き。release しないプロジェクトでは閉じる手順と Active 化が消えていた。Release は Status log にバージョンを一行 |
| slug は生まれてから不変 | wip 以降不変 | spike の名前は仮。GO で実装内容と合わなければ付け替える（mako 裁定） |
| 「Issue 連携」が SDG 配下 | GO 配下 | 起票の瞬間は GO |
| 「1 振る舞い 1 単位」が SDG | Implementation の頭 | それはテストリストの話 |

## 語彙

同じ PR で揃えた語: 版 → **バージョン**、背骨 / 尻尾 → **共通手順 / 後工程**（release）、段 → **ステージ**（`<stage>/<slug>`）、起票 memory → **アクション**（creo-memories の todo。ツール名は `create_todo` / `complete_todo` のまま）。設計哲学の **actions**（Grokking Simplicity）とは別の語なので、タスクの方はカタカナで書く。

## やってはいけない

- ステップに番号を振らない。流れは依存の矢印だけで語る（番号は過去に全廃した）
- 「PR のマージ条件」の見出しを変えない。design 04 がアンカーで参照している
- 閉じる手順を条件付きのステップ（Release）に置かない。必ず通るステップ（PR）に置く
- Spec と Design を一つに戻さない。同じ一座りで書くことは多いが、How は What の後という依存を名前で残す

## Status log

- 2026-10-30: Conception（mako「Implementation ってここでいいの？」「PR のあとってこと？」「Spec → Design → Implementation → Guide でもいいかもね」）と GO「今までの観点盛り込んで GO」を受けて Draft。codeflow / spec-design-guide / branch-step / chronista-style / README / design 02 を `wip/codeflow-steps` で同じ PR に。
- 2026-10-30: PR #9 を squash merge（nightly `2db47ea`）。mako「マージして」。Status を Active に。
- 2026-12-02: creo-memories Purge 完走の振り返り（`mem_1ChaZvDQXDZp6ZehQ6pViX`）を受け、認可・課金・退会など不可逆な状態遷移を含む変更では Conception 〜 Spec 時点で 150〜200 行の Quint 状態機械モデルを先行して書き不変条件を合意してから実装に展開する **Spec-First Formal** の規律を Spec に追加（codeflow 4.5.0）。
- 2026-12-14: Ladyland × creo-ui 開発の振り返りと 3 層メンタルモデル合意（`mem_1ChzdPggY4X8UdXvdmxt4D` / `mem_1Chzasmi6PSadpyC65ff1E`、アクション `mem_1ChzhAfANF11Zsi564Bn2V`）を受け、Prose Last / 参照ハブ原則に沿って一問一答 Conception（VP `board` 同期参照）・複数 PR/repo 横断 GO の Thread コックピット分岐・Headless Cutover・自動検証出荷と実機検収キューの非同期分離を `codeflow`（4.8.0）へ、Sibling Repo Worktree + gitignore 内 Symlink 隔離を `parallel-dev`（0.4.0）へ反映。Creo / VP の詳細手順や回避策は各プラグイン側正本へ委譲し未接続時フォールバックを明記。
- 2026-12-20: creo-memories Focus 8 開発の実機赤入れ振り返り（`mem_1CiCRzgspXuYkxV1sbJ24N`）を受け、GUI の見た目や時間を含めた触り心地が変わる変更では GO の前（サーバ起動・`app:swap`・本実装の前）に単一 HTML のインタラクティブ Blueprint で赤入れ・触り心地の合意を取る **UI-First Blueprint** を Conception に追加（codeflow 4.9.0、VP `board` の `html` レシピは `vantage-point` スキルへ委譲）。
- 2026-12-21: 依存更新方針の Conception・裁定（`mem_1CiDSrFfR4qKp6hgRRGv8E`）を受け、trunk（`nightly`）マージ節目で依存更新を検知（内製は cooldown 0 日即時最新、外部は標準 3 日 cooldown）し、形式検証・CI がすべて通るものは `chore(deps)` PR から trunk マージまで自動完走、失敗や設計・移行判断が要るものは原因と判断事項付きの Open PR として残す **依存鮮度トリアージ（Deps Triage）** を PR ステップに追加（codeflow 4.10.0、具体コマンドと除外対象は各プロジェクト側に委譲）。
- 2026-12-31: 裁定（`mem_1CiZQkKr7YCRUUfhnRGXEm`）を受け、`Learning` の「節目のセルフチェック」に、エピック完了（`close_thread` 後）やリリース後などコードが静止している暇な時に `creo-memories` 接続済みなら `calibrate` を一言提案する案内（自動実行はしない）を追加（codeflow 4.10.1）。
