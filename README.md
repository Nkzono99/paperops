<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Nkzono99/paperops/main/.github/assets/hero-dark.svg">
  <img alt="paperops: 論文を、エージェントと書く。数個の添削で、好みの文章へ。results.tex の例として、著者の添削コメント「結論を先に。条件は Methods へ」に従って文が書き換えられ、STYLE.md に規則「段落は結論の文で始める」が追加されている。" src="https://raw.githubusercontent.com/Nkzono99/paperops/main/.github/assets/hero-light.svg" width="100%">
</picture>

<p>
  <a href="https://pypi.org/project/paper-harness-cli/"><img src="https://img.shields.io/pypi/v/paper-harness-cli?color=3f51b5&label=pypi" alt="PyPI"></a>
  <a href="https://pypi.org/project/paper-harness-cli/"><img src="https://img.shields.io/pypi/pyversions/paper-harness-cli?color=5b6b8c" alt="Python"></a>
  <a href="https://github.com/Nkzono99/paperops/actions/workflows/ci.yml"><img src="https://github.com/Nkzono99/paperops/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

paperops は、AI エージェントと論文を 1 本書くためのツールです。エージェントが主張の設計から
図・本文・PDF までを作り、著者は主張の承認と数個の添削で方向を決めます。添削から読み取った好みは
規則として残り、次の草稿と次の論文に効きます。人が打つコマンドは `pops init` だけです。

## 会話から草稿まで

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Nkzono99/paperops/main/.github/assets/conversation-dark.svg">
  <img alt="依頼「案 A で進めて。図と本文を最後まで作って、PDF を見せて。」に対し、エージェントが 12 ページの草稿を作り、図 3 枚を描画結果を見て直し、初見の読者が受け取った主張が BRIEF と一致したことを報告する。右側に、その裏で進む作業が並ぶ: BRIEF.md、figures/、numbers.tex、sections/、pops build、paper-check。" src="https://raw.githubusercontent.com/Nkzono99/paperops/main/.github/assets/conversation-light.svg" width="100%">
</picture>

## はじめる

```bash
uv tool install paper-harness-cli
pops init paper-rough-pipe --source ~/work/project_pipe_flow
cd paper-rough-pipe
```

できた directory で Codex や Claude Code などのエージェントを起動し、書きたい論文について話しかけてください。

- `--source`: 結果の出どころ（runops project や obsops project の root など）。複数指定や後から追加もできます。
- `--lang en`: 英語で書き始めるときに付けます。
- `--track progress`: 投稿前の進捗を論文の形でまとめる区分です。推奨案はエージェントが反映して報告します。既定の `submission` では、主張に関わる変更は著者が決めます（`paper.toml` で変更可）。

## 頼めること

著者の手間は、**主張の承認**、**図の確認**、**草稿への添削**の 3 か所に集まります。

| やりたいこと | 頼み方の例 |
|---|---|
| 主張を決める | project_pipe_flow の結果で論文を書きたい。主張の候補を出して |
| 通して書かせる | 案 A で進めて。図と本文を最後まで作って、PDF を見せて |
| 結果が無い所を予想で書く | 粗さ 2% の計算はまだ無いが、予想で最後まで書いて、要る計算を並べて |
| 答え合わせをする | roughness-scan の再計算が終わった。予想と比べて、原稿に反映して |
| 骨子を見る | 各段落の第 1 文だけ並べて見せて |
| 図を直す | 図 2 は主役の線が埋もれている。直して、他の図も同じ基準で見直して |
| 添削を反映する | `%>` でコメントを入れた。反映して、好みは STYLE に残して |
| 添削を往復する | GitHub でコメントを付けていくので、2 時間待って対応して |
| たまった規則を整理する | STYLE を整理して。書き方の規則は共有に上げて |
| 伝わるか確かめる | 初見の読者に読ませて、何を言う論文に見えるか確かめて |
| レビューさせる | この PDF をレビューして。通すのに必要な点と、良くする案を分けて |
| 公開データを用意する | 図を再現できるデータを Zenodo 向けにまとめて |
| 英語版を作る・更新する | 日本語稿が固まったので英語版を作って ／ paperops を最新にして |

## 仕組み

エージェントに任せた原稿は、結果を同じ重みで並べて主張が見えなくなったり、追加の検証が際限なく増えたりしがちです。
paperops は次の 4 つで防ぎます（詳細は [SPEC](https://github.com/Nkzono99/paperops/blob/main/SPEC.md)）。

| 段階 | すること |
|---|---|
| **主張を固定する** | 書く前に `BRIEF.md` で主張 1 文・主要な発見・「載せないもの」・段落骨子を決め、著者が承認します。 |
| **予想で先に書き、計算を絞る** | 未取得の結果は根拠つきで `\pred{}` の印を付けて完成形で書き、流れを先に確かめます。証拠が揃ったら、主張を覆しうる検証だけを「これから要る計算」に残して発表を優先します。 |
| **図を設計し、見て直す** | 描く前に `figure.md` でメッセージ 1 文と載せないものを決め、掲載寸法の描画結果と初見の読者の読み取りで推敲します。 |
| **初見の読者で確かめる** | 主張を知らない別のエージェントに PDF だけを読ませて `BRIEF.md` と比べ、数値・出典・記号を照合します。講評では「通すのに必要な点」と「良くする案」を分けて終わらせます。 |

## 添削のしかた

TeX に `%>` で始まるコメントを書きます。段落の上に書くとその段落全体に、行末に書くとその文に付きます（会話で伝えても同じです）。

```tex
%> 結論を先に。条件は Methods へ
本研究で用いた条件の範囲において、粗面管の圧力損失は増加する傾向が見られた（図 2）。
```

エージェントは指摘箇所を直したうえで、同じ好みを原稿全体へ広げ、規則として残します。書き方の好みは共有 STYLE に置かれ、ほかの論文の草稿にも効きます。その論文の用語・記号・図の色は `STYLE.md` に置かれます。学んだ規則は毎回報告されるので、違っていれば「その規則は違う」と直せます。

- **PDF で添削する（任意）**: `pops build` の PDF に、PDF ビューアでハイライトと注釈を付けて保存し、`pops annotations <PDF>` で
  TeX の対応する行へ `%> [p.5] 「ハイライトした文」 注釈` として入れます。一文の中のハイライトは行末に、複数の文にまたがるものは
  段落の上に置きます。照合はハイライトした文字で行い、`pops build` が書く SyncTeX で注釈のページに絞ります。ハイライトの無い付箋は、
  横にある行の文字か SyncTeX の位置で置きます。PDF を読むのに pdfplumber が要ります（`pip install 'paper-harness-cli[pdf]'`）。
- **対訳を見ながら添削する（任意）**: 日本語稿と英語版（`manuscript/en/`）があれば、添削アプリ [Transplate](https://github.com/Nkzono99/transplate) で
  文ごとに対訳を見ながら添削できます。文を選んで書いたコメントは、その言語の TeX の段落の上に、選んだ文の引用付きの `%>` 行として保存されます。
  アプリから commit・push すれば、エージェントはそのまま反映できます。Windows 版のほか、iPad・iPhone の Safari で開く web 版があり、
  GitHub の repository の原稿を読んで添削できます（[Transplate のガイド](https://github.com/Nkzono99/transplate/blob/main/docs/guide.md)）。
- **push して往復する（任意）**: Transplate や GitHub から数件ずつコメントを push していくときは、「2 時間ラリーして」のように頼むと、エージェントが remote を見て待ち、届くたびに直して push し返します（`paper-rally`）。直した回ごとに commit が 1 つできるので、差分で直り方を確かめてから次のコメントを書けます。
- **並行して添削する（任意）**: エージェントの修正中に自分でも書き込むときは、VS Code 拡張 [Paperops Review](https://github.com/Nkzono99/paperops/tree/main/vscode/paperops-review) を使うと変更を 3 方向マージできます。
- **改稿から学ぶ**: 「この節の改稿から次の論文にも使えることを拾って」と頼むと、直接の書き換えや講評の採否から再利用できる判断を抽出します。

## project の中身

```text
paper-rough-pipe/
├── paper.toml              論文の区分・source・言語・build の設定
├── BRIEF.md                何を言う論文か（主張 1 文、発見、載せないもの、段落骨子、未決）
├── STYLE.md                この論文の用語・記号・図の色と、この論文だけの書き方
├── manuscript/
│   ├── main.tex
│   ├── sections/
│   ├── numbers.tex         本文に出す数値と出典
│   └── refs.bib
├── figures/
│   ├── paper.mplstyle      全ての図に共通の見た目
│   └── pressure-loss/
│       ├── figure.md       図の設計（メッセージ、載せないもの）と推敲の記録
│       ├── make.py
│       └── pressure-loss.pdf
├── LOG.md                  決めたことと理由
├── build/                  PDF（Git の対象外）
└── AGENTS.md, .agents/skills/, .claude/skills/
```

- **共有 STYLE**: 論文をまたぐ書き方の好みは `~/.config/paperops/STYLE.md` に溜まります（`pops init --style FILE` で変更可）。添削が続いて規則が増えたら、`pops context` が整理を促し、`paper-style` が同じ規則をまとめて、論文の `STYLE.md` に残った好みを共有へ移します。Git の管理下に置くと、整理の前後を差分で確かめられます。
- **Git 履歴**: 草稿や添削の区切りごとにローカルで commit します（push・release は依頼時のみ）。repository や hub に別の方針があれば、それに従います。

## 1.x から移る

2.0 は作り直しで、1.x の `_paperops/` や `pops change` などはありません。1.x の project は `paper-harness-cli==1.0.0` のまま使えます。
移すときは、新しい directory で `pops init` し、原稿の TeX と図を `manuscript/` と `figures/` に置いてから、「既存の原稿から BRIEF を起こして」と頼んでください。

## 変更と fork

作者の研究基盤として開発しているため、Pull Request は受け付けていません。変えたいところがあれば fork して、自由に直して使ってください（Apache-2.0）。不具合の報告は issue で受け付けます。

## 詳しく見る

- **設計と開発**: [SPEC](https://github.com/Nkzono99/paperops/blob/main/SPEC.md) · [変更履歴](https://github.com/Nkzono99/paperops/blob/main/CHANGELOG.md) · [開発の手引き](https://github.com/Nkzono99/paperops/blob/main/AGENTS.md)
- **手引き**: [既定の書き方](https://github.com/Nkzono99/paperops/blob/main/src/paperops/skills/paper-draft/references/writing-defaults.md) · [結果とモデル説明](https://github.com/Nkzono99/paperops/blob/main/src/paperops/skills/paper-draft/references/results-and-model.md) · [図の公開データ（Zenodo 等）](https://github.com/Nkzono99/paperops/blob/main/src/paperops/skills/paper-figure/references/open-data.md) · [Paperops Review（VS Code 拡張）](https://github.com/Nkzono99/paperops/tree/main/vscode/paperops-review) · [Transplate（対訳で添削するアプリ）](https://github.com/Nkzono99/transplate)
- **背景と記録**: [原著 12 本の読解](https://github.com/Nkzono99/paperops/blob/main/docs/results-and-model-readings.md) · [添削からの具体例](https://github.com/Nkzono99/paperops/blob/main/docs/lessons-from-style.md) · [講評をどこで終えるか](https://github.com/Nkzono99/paperops/blob/main/docs/review-baseline.md) · [著者の指摘を先に拾えるか](https://github.com/Nkzono99/paperops/blob/main/docs/author-proxy-baseline.md) · [講評をどこで終えるか](https://github.com/Nkzono99/paperops/blob/main/docs/review-baseline.md)
