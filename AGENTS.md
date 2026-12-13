# AGENTS.md

ユーザーとは日本語でやりとりする。

paperops は、AI エージェントと論文を 1 本書くための最小限のハーネスである。設計上の約束は [SPEC.md](SPEC.md) に
あり、変更はそれに合わせる。2.0 は 1.x の作り直しで、1.x の code は tag `v1.0.0` に残っている。

## 構成

```text
src/paperops/
├── cli.py         pops: init, update, context, outline, build, annotations
├── project.py     paper.toml の読み込み
├── scaffold.py    init と update
├── harness.py     AGENTS.md の管理 block、skill の配置
├── context/       pops context の集約、ノートと source の読み取り、表示
├── tex/           TeX の読み込み、%> コメント、骨子の抽出
├── build.py       PDF の build と log の要約
├── annotations.py PDF のハイライトと注釈を %> コメントにして原稿へ入れる（任意の依存 [pdf]）
├── skills/        論文 project に配る skill（paper-brief, -draft, -figure, -revise, -predict, -check）
└── _scaffold/     論文 project の雛形
tests/             pytest
docs/              skill の手順を決めたときの背景（設計の考え方、原著の読解、講評と著者の代読を測った結果）。配布しない
vscode/paperops-review/   任意の VS Code 拡張（並行添削の 3 方向マージ）。PyPI の配布物には入らない
```

論文 project に配るもの（`skills/`、`_scaffold/`、`harness.py` の block）と、この repository を開発するための
もの（この file、`SPEC.md`、`docs/`）を分けて考える。

## 確認

```bash
uv sync --dev
uv run ruff format src tests
uv run ruff check src tests
uv run pytest
```

build の test は `xelatex` と `bibtex` があるときだけ、図の helper の test は matplotlib（dev の依存）が
あるときだけ動く。京大スパコンでは、test は計算ノードで実行する。
VS Code 拡張を変えたときは、`vscode/paperops-review/` で `npm ci` と `npm test` を実行する（CI の `vscode-extension` job と同じ）。

## 変更するとき

- **SPEC の予算を守る。** コマンドは 6 個まで、skill は 6 個まで、実行時の依存は標準 library のみ
  （`pops annotations` の pdfplumber だけは任意の依存 `[pdf]`）。いまはコマンドも skill も 6 個で、上限に達している。
  1.x は機能を足し続けて使えなくなった。足す前に、既存の skill の 1 項目で済まないかを確かめる。
- **実際の執筆で起きた摩擦から直す。** 想定で仕組みを足さず、論文 project で繰り返し起きた問題を、
  skill の文章か CLI の小さな変更で直す。
- **skill と block は「何をするか」と理由で書く。** 禁止の列挙にせず、同じ方針を 2 か所に書かない。
  方針は `harness.py` の block、手順は skill に置く。skill は Claude Code と Codex の両方が読むので、
  frontmatter は `name` と `description` だけにする。
- **skill の手順と数値は、執筆と実験で決めてある。** 手順が何をするかを変える前に、その背景を `docs/` で読む。
  `paper-check` の講評（通すのに必要なものと良くする案に分け、前者だけで終える。判定は待たない）は
  `docs/review-baseline.md`、著者の代わりに読む手順は `docs/author-proxy-baseline.md`、結果とモデルの詳しさは
  `docs/writing-intent.md` と `docs/results-and-model-readings.md` にある。言い回しの整理では手順を変えない。
- **block には、毎回の判断に要ることだけを書く。** block は session のたびに全文が読み込まれる。commit・push の
  ように利用先が決める方針は、無いときの既定だけを書く（基準は
  [hubops の「指示に何を書くか」](https://github.com/Nkzono99/hubops/blob/main/docs/development.md)）。
- **CLI が読む書式（SPEC §4）を変えたら、雛形・skill・test を同時に直す。** `tests/test_harness.py` が、予算、
  block と skill が code の書式で挙げる `pops <command>` と `paper-<name>` の実在、skill が挙げる `figures/...` が
  雛形にあること、雛形の書式を検査する。
- **利用者に見える変更は `README.md` と `CHANGELOG.md` に反映する。**
  README の画像は `.github/assets/make_readme_art.py` が生成する（matplotlib が要る）。文言を変えたら
  script を直して SVG を作り直す。

## Git

- commit message は日本語で、変更の理由を書く。意味のある単位で commit する。
- push と release は、ユーザーが明示したときだけ行う。release は `main` の commit に tag `vX.Y.Z` を付け、
  GitHub Release を公開すると PyPI（`paper-harness-cli`）に出る。版は `pyproject.toml`、`src/paperops/__init__.py`
  （管理 block に入る版）、`uv.lock`、`CHANGELOG.md` の見出しにあり、workflow が tag と照合するのは `pyproject.toml` だけ。
