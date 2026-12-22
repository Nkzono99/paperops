from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

from paperops import __version__
from paperops.cli import main
from paperops.harness import BEGIN, END, SKILL_ROOTS
from paperops.project import load_project

from .conftest import write

SKILLS = [
    "paper-brief",
    "paper-check",
    "paper-draft",
    "paper-figure",
    "paper-predict",
    "paper-rally",
    "paper-revise",
    "paper-style",
]


def test_init_creates_project_and_harness(paper: Path, tmp_path: Path) -> None:
    for rel in (
        "paper.toml",
        "BRIEF.md",
        "STYLE.md",
        "LOG.md",
        ".gitignore",
        "manuscript/main.tex",
        "manuscript/preamble.tex",
        "manuscript/numbers.tex",
        "manuscript/refs.bib",
        "figures/common.py",
        "figures/paper.mplstyle",
        "figures/_template/make.py",
        "AGENTS.md",
        "CLAUDE.md",
    ):
        assert (paper / rel).is_file(), rel
    assert not (paper / "manuscript/preamble.ja.tex").exists()
    assert not (paper / "gitignore").exists()
    assert "XeTeXlinebreaklocale" in (paper / "manuscript/preamble.tex").read_text("utf-8")
    assert (tmp_path / "shared" / "STYLE.md").is_file()
    for root in SKILL_ROOTS:
        assert sorted(p.name for p in (paper / root).iterdir()) == SKILLS
        for name in SKILLS:
            text = (paper / root / name / "SKILL.md").read_text("utf-8")
            assert text.startswith(f"---\nname: {name}\ndescription: ")

    project = load_project(paper)
    assert project.title == "paper-test"
    assert project.lang == "ja"
    assert project.track == "submission"
    assert project.shared_style == tmp_path / "shared" / "STYLE.md"
    assert f"paperops-version: {__version__}" in (paper / "AGENTS.md").read_text("utf-8")


def test_init_records_sources_and_language(tmp_path: Path) -> None:
    first = tmp_path / "project_hole"
    second = tmp_path / "other" / "project_hole"
    first.mkdir()
    second.mkdir(parents=True)
    root = tmp_path / "paper"
    args = ["init", str(root), "--lang", "en", "--title", 'A "quoted" title', "--style", ""]
    assert (
        main([*args, "--track", "progress", "--source", str(first), "--source", str(second)]) == 0
    )

    config = tomllib.loads((root / "paper.toml").read_text("utf-8"))
    assert config["paper"] == {
        "title": 'A "quoted" title',
        "lang": "en",
        "track": "progress",
        "main": "manuscript/main.tex",
    }
    assert load_project(root).track == "progress"
    assert [s["name"] for s in config["sources"]] == ["hole", "hole-2"]
    assert config["sources"][0]["path"] == str(first)
    assert "fontspec" not in (root / "manuscript/preamble.tex").read_text("utf-8")
    assert load_project(root).shared_style is None


def test_init_keeps_existing_files_and_refuses_twice(tmp_path: Path, capsys) -> None:
    root = tmp_path / "paper"
    write(root / "manuscript/main.tex", "my own manuscript\n")
    write(root / "AGENTS.md", "# my rules\n")
    assert main(["init", str(root), "--style", ""]) == 0
    assert (root / "manuscript/main.tex").read_text("utf-8") == "my own manuscript\n"
    agents = (root / "AGENTS.md").read_text("utf-8")
    assert agents.startswith(BEGIN) and agents.rstrip().endswith("# my rules")

    assert main(["init", str(root), "--style", ""]) == 1
    assert "already a paperops project" in capsys.readouterr().err


def test_init_rejects_missing_source(tmp_path: Path, capsys) -> None:
    assert main(["init", str(tmp_path / "p"), "--source", str(tmp_path / "nope")]) == 1
    assert "not a directory" in capsys.readouterr().err
    assert not (tmp_path / "p").exists()


def test_init_rejects_unknown_track(tmp_path: Path, capsys) -> None:
    assert main(["init", str(tmp_path / "p"), "--track", "pre-draft", "--style", ""]) == 1
    assert "--track must be one of submission, progress" in capsys.readouterr().err
    assert not (tmp_path / "p").exists()


def test_track_decides_how_context_asks(paper: Path, capsys) -> None:
    config = paper / "paper.toml"
    original = config.read_text("utf-8")
    write(paper / "BRIEF.md", "状態: draft\n\n## 主張（1文）\n\n粗い壁ほど損失は大きい。\n")

    assert main(["context"]) == 0
    text = capsys.readouterr().out
    assert (
        text.splitlines()[1] == "track: submission (投稿: changes to the claim wait for the author)"
    )
    assert "get the author's approval" in text

    config.write_text(
        original.replace('track = "submission"', 'track = "progress"'), encoding="utf-8"
    )
    assert main(["context", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["track"] == "progress"
    assert any("(progress): apply the recommended option" in hint for hint in state["next"])
    assert not any("get the author's approval" in hint for hint in state["next"])

    config.write_text(re.sub(r"^track = .*\n", "", original, flags=re.M), encoding="utf-8")
    assert main(["context"]) == 0
    text = capsys.readouterr().out
    assert "track: (not set in paper.toml)" in text
    assert 'no [paper] track: settle "submission" or "progress"' in text

    config.write_text(original.replace('track = "submission"', 'track = "draft"'), encoding="utf-8")
    assert main(["context"]) == 1
    assert "track must be one of submission, progress, not 'draft'" in capsys.readouterr().err


def test_harness_explains_both_tracks(paper: Path) -> None:
    agents = (paper / "AGENTS.md").read_text("utf-8")
    assert "`paper.toml` の `[paper] track`" in agents
    assert "`submission`（投稿）" in agents and "`progress`（進捗）" in agents
    assert "「投稿前」" in agents


def test_update_refreshes_harness_and_keeps_project_files(paper: Path) -> None:
    write(paper / "BRIEF.md", "# mine\n")
    agents = paper / "AGENTS.md"
    text = agents.read_text("utf-8")
    edited = text.replace(f"paperops-version: {__version__}", "paperops-version: 0.0.1")
    agents.write_text("intro\n\n" + edited + "\n## my section\n", encoding="utf-8")
    skill = paper / ".claude/skills/paper-draft/SKILL.md"
    skill.write_text("stale", encoding="utf-8")
    write(paper / ".claude/skills/my-own/SKILL.md", "kept")

    assert main(["update"]) == 0
    text = agents.read_text("utf-8")
    assert text.startswith("intro\n\n" + BEGIN)
    assert text.rstrip().endswith("## my section")
    assert text.count(BEGIN) == 1 and text.count(END) == 1
    assert f"paperops-version: {__version__}" in text
    assert skill.read_text("utf-8").startswith("---\nname: paper-draft")
    assert (paper / ".claude/skills/my-own/SKILL.md").read_text("utf-8") == "kept"
    assert (paper / "BRIEF.md").read_text("utf-8") == "# mine\n"


def test_commands_outside_a_project_explain(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["context"]) == 1
    assert "pops init" in capsys.readouterr().err


def test_context_reads_project_state(paper: Path, tmp_path: Path, capsys) -> None:
    source = tmp_path / "project_hole"
    write(source / "runops.toml", "")
    write(source / "LOG.md", "# log\n")
    write(source / "analysis/potential/README.md", "q")
    write(source / "runs/flat/scan/_analysis/speed/README.md", "q")
    write(source / "runs/flat/scan/R1--a/manifest.toml", "")
    write(source / "runs/flat/scan/R1--a/_analysis/hidden/README.md", "q")
    write(source / "runs/_archive/old/_analysis/gone/README.md", "q")
    config = paper / "paper.toml"
    config.write_text(
        config.read_text("utf-8")
        + f'\n[[sources]]\nname = "hole"\npath = "{source}"\n'
        + '\n[[sources]]\nname = "lost"\npath = "/nonexistent/dir"\n',
        encoding="utf-8",
    )
    write(
        paper / "BRIEF.md",
        "# BRIEF\n\n状態: approved\n<!-- 状態: draft -->\n\n## 主張（1文）\n\n<!-- hint -->\n"
        "深い空洞の底は低く帯電する。\n\n## 主要な発見\n\n<!--\n### C0 hint\n- 状態: 予想\n-->\n"
        "### C1 底は 12 V 低い\n- 状態: 確認済み\n- 根拠: 図 1\n\n"
        "### C2 流束で説明できる\n- 根拠: 見積もり\n- 状態: 予想（確信度: 中）\n\n### C3 状態なし\n\n"
        "## 未決\n\n- 太陽風条件を増やすか\n- \n",
    )
    write(
        paper / "STYLE.md",
        "## 文章\n\n- 結論を先に書く。\n  - 例: a → b\n- 言い切る。\n\n## 候補\n\n- 体言止めを避ける。\n"
        "\n## 共有待ち\n\n<!-- - not counted -->\n",
    )
    write(
        paper / "manuscript/sections/results.tex",
        "\\section{結果}\n%> 結論を先に\n%> 条件は Methods へ\n本研究の条件では電位が下がる。\n\n"
        "空洞は深い。 %> これは要らない\n% ordinary comment \\pred{ignored}\n50\\% の差がある。\n"
        "流束は \\fluxRatio 倍になり、\\pred{電位の低下を説明する}。\n",
    )
    main_tex = paper / "manuscript/main.tex"
    main_tex.write_text(
        main_tex.read_text("utf-8").replace(
            "\\end{document}", "\\input{sections/results}\n\\end{document}"
        ),
        encoding="utf-8",
    )
    numbers = paper / "manuscript/numbers.tex"
    numbers.write_text(
        numbers.read_text("utf-8") + "\\newcommand{\\fluxRatio}{\\pred{0.3}}\n", encoding="utf-8"
    )
    write(paper / "figures/floor/make.py", "")
    write(
        paper / "figures/floor/figure.md",
        "状態: reviewed\n\n## メッセージ（1文）\n\n<!-- hint -->\n底は低く帯電する。\n\n"
        "## 推敲記録\n\n- R1: a → b\n- R2: c → d\n",
    )
    write(paper / "figures/bare/make.py", "")
    write(paper / "figures/floor/floor.pdf", "")

    assert main(["context", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["brief"] == {
        "exists": True,
        "status": "approved",
        "message": "深い空洞の底は低く帯電する。",
        "findings": [
            {"id": "C1", "status": "確認済み"},
            {"id": "C2", "status": "予想"},
            {"id": "C3", "status": ""},
        ],
        "open_items": 1,
        "open_item_texts": ["太陽風条件を増やすか"],
    }
    assert state["style"]["project"]["rules"] == 2
    assert state["style"]["project"]["candidates"] == 1
    assert state["style"]["project"]["pending"] == 0
    assert state["style"]["project"]["sections"] == {"文章": 2}
    assert state["style"]["project"]["chars"] > 0
    assert state["style"]["shared"]["exists"] is True
    assert not any("paper-style" in hint for hint in state["next"])

    hole, lost = state["sources"]
    assert hole["kind"] == "runops" and hole["runops"] is True and hole["log_updated"]
    assert hole["analysis"] == [
        "analysis/potential/README.md",
        "runs/flat/scan/_analysis/speed/README.md",
    ]
    assert lost["exists"] is False

    assert state["manuscript"]["paragraphs"] == 2
    assert state["figures"] == [
        {"name": "bare", "status": "draft", "message": "", "rounds": 0, "output": "missing"},
        {
            "name": "floor",
            "status": "reviewed",
            "message": "底は低く帯電する。",
            "rounds": 2,
            "output": "ok",
        },
    ]
    assert state["comments"] == [
        {
            "file": "manuscript/sections/results.tex",
            "line": 2,
            "text": "結論を先に 条件は Methods へ",
            "target": "本研究の条件では電位が下がる。",
        },
        {
            "file": "manuscript/sections/results.tex",
            "line": 6,
            "text": "これは要らない",
            "target": "空洞は深い。",
        },
    ]
    assert any("2 open review comments" in hint for hint in state["next"])
    assert state["predictions"] == {
        "marks": 2,
        "files": {"manuscript/numbers.tex": 1, "manuscript/sections/results.tex": 1},
    }

    assert main(["context"]) == 0
    text = capsys.readouterr().out
    assert "brief: approved  message: 深い空洞の底は低く帯電する。" in text
    assert "runs/flat/scan/_analysis/speed/README.md" in text
    assert "manuscript/sections/results.tex:2: 結論を先に 条件は Methods へ" in text
    assert "  findings: C1 確認済み, C2 予想, C3 (no status)" in text
    assert (
        "predictions: 2 \\pred marks (manuscript/numbers.tex 1, manuscript/sections/results.tex 1)"
        in text
    )
    assert "  - bare: (no message in figure.md)" in text
    assert "  - floor: 底は低く帯電する。" in text
    assert "style: STYLE.md: 2 rules (文章 2), 1 candidates, " in text


def test_context_asks_for_style_tidying(paper: Path, tmp_path: Path, capsys) -> None:
    """Sections past the limit and rules waiting to be shared are due for paper-style."""
    rules = "".join(f"- 規則 {n}。\n  - 例: a → b\n" for n in range(16))
    terms = "".join(f"- 語 {n} → term {n}\n" for n in range(16))
    write(
        paper / "STYLE.md",
        f"## 文章\n\n{rules}\n## 用語と表記\n\n{terms}\n## 共有待ち\n\n- [図] 色を絞る。\n",
    )
    write(
        tmp_path / "shared" / "STYLE.md",
        "## 文章\n\n- 言い切る。\n\n## 候補\n\n- 体言止めを避ける。\n",
    )
    assert main(["context", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["style"]["project"]["sections"] == {"文章": 16, "用語と表記": 16}
    assert state["style"]["shared"]["candidates"] == 1
    hint = next(h for h in state["next"] if "paper-style" in h)
    assert "1 rules waiting to be shared" in hint and "STYLE.md 文章 has 16 rules" in hint
    assert "用語と表記" not in hint

    # Splitting a section under ### headings is the remedy the skill gives, so it settles the hint.
    halves = "### 段落と文\n\n" + "- 規則。\n" * 8 + "\n### 数値\n\n" + "- 規則。\n" * 8
    write(paper / "STYLE.md", f"## 文章\n\n{halves}")
    assert main(["context", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["style"]["project"]["sections"] == {"文章": 16}
    assert state["style"]["project"]["crowded"] == {}
    assert not any("paper-style" in hint for hint in state["next"])

    write(paper / "STYLE.md", "## 文章\n\n- 規則。\n\n## 共有待ち\n\n- [図] 色を絞る。\n")
    (tmp_path / "shared" / "STYLE.md").unlink()
    assert main(["context", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert not any("paper-style" in hint for hint in state["next"])


def test_context_tells_obsops_projects_from_plain_directories(
    paper: Path, tmp_path: Path, capsys
) -> None:
    obs = tmp_path / "project_er"
    write(obs / "obsops.toml", "")
    write(obs / "analysis/README.md", "board")
    write(obs / "analysis/rm-regimes/README.md", "q")
    write(obs / "results/rm-regimes/R20261203-0001/manifest.toml", "")
    write(obs / "results/rm-regimes/R20261203-0001/out/README.md", "q")
    plain = tmp_path / "data_dir"
    write(plain / "analysis/fit/README.md", "q")
    config = paper / "paper.toml"
    config.write_text(
        config.read_text("utf-8")
        + f'\n[[sources]]\nname = "er"\npath = "{obs.as_posix()}"\n'
        + f'\n[[sources]]\nname = "data"\npath = "{plain.as_posix()}"\n',
        encoding="utf-8",
    )

    assert main(["context", "--json"]) == 0
    er, data = json.loads(capsys.readouterr().out)["sources"]
    assert (er["kind"], er["runops"]) == ("obsops", False)
    assert er["analysis"] == ["analysis/rm-regimes/README.md"]
    assert (data["kind"], data["analysis"]) == ("directory", ["analysis/fit/README.md"])

    assert main(["context"]) == 0
    text = capsys.readouterr().out
    assert f"  - er: {obs} (obsops project)" in text
    assert f"  - data: {plain} (directory)" in text


def test_context_on_fresh_project_points_to_brief(paper: Path, capsys) -> None:
    assert main(["context"]) == 0
    text = capsys.readouterr().out
    assert "message: (not written)" in text
    assert "open items in BRIEF.md: 0" in text
    assert "paper-brief" in text
    assert "comments: none open" in text
    assert "predictions: no \\pred marks" in text


def test_context_lists_only_unresolved_brief_items(paper: Path, capsys) -> None:
    write(
        paper / "BRIEF.md",
        "## 未決\n- [ ] 図を選ぶ\n- [x] 著者が承認済み\n- [X] 取り下げ\n- [ ]\n"
        "- [旧稿] 表を残すか\n<!-- - [ ] 書き方の例 -->\n  - 補足\n"
        "- 結論を確認する\n- [ ] 題を決める\n## これから要る計算\n- [ ] 計算する\n",
    )
    assert main(["context", "--json"]) == 0
    brief = json.loads(capsys.readouterr().out)["brief"]
    assert brief["open_items"] == 4
    assert brief["open_item_texts"] == [
        "図を選ぶ",
        "[旧稿] 表を残すか",
        "結論を確認する",
        "題を決める",
    ]

    assert main(["context"]) == 0
    text = capsys.readouterr().out
    assert (
        "open items in BRIEF.md: 4\n    - 図を選ぶ\n    - [旧稿] 表を残すか\n    - 結論を確認する"
        in text
    )
    assert "題を決める" not in text


def test_context_warns_when_harness_is_older(paper: Path, capsys) -> None:
    agents = paper / "AGENTS.md"
    agents.write_text(agents.read_text("utf-8").replace(__version__, "1.9.9"), encoding="utf-8")
    assert main(["context"]) == 0
    assert "pops update" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["[paper\n", '[[sources]]\nname = "x"\n'])
def test_broken_config_is_reported(paper: Path, capsys, bad: str) -> None:
    (paper / "paper.toml").write_text(bad, encoding="utf-8")
    assert main(["context"]) == 1
    assert "paper.toml" in capsys.readouterr().err
