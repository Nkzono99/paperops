from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from paperops.annotations import (
    Annotation,
    SyncTeX,
    apply,
    norm_pdf,
    norm_tex,
    place,
    read_annotations,
    read_synctex,
)

from .conftest import write


def ann(
    quote: str = "", note: str = "", page: int = 1, kind: str = "Highlight", **kw
) -> Annotation:
    return Annotation(
        page, kind, quote, note, kw.get("top", 100.0), 110.0, "k", kw.get("context", "")
    )


@pytest.fixture
def tex(tmp_path: Path) -> Path:
    main = write(
        tmp_path / "manuscript" / "main.tex",
        "\\documentclass{article}\n\\begin{document}\n\\input{sections/intro}\n\\end{document}\n",
    )
    write(
        tmp_path / "manuscript" / "sections" / "intro.tex",
        "\\section{はじめに}\n"
        "月面は太陽風に直接さらされ、帯電する \\citep{Manka1973}。\n"
        "昼側では表面はふつう数~V の正の電位に帯電する。 % 既存のコメント\n"
        "\n"
        "Steady solutions of the sheath fall into two types.\n"
        "The well can form beyond the quasi-neutral region.\n",
    )
    return main


def test_normalization_keeps_letters_only() -> None:
    assert norm_pdf("数(cid:63061) V の正の電位") == "数vの正の電位"
    assert norm_tex("数~V の正の \\citep{Manka1973} 電位 $T_*$") == "数vの正の電位t"
    assert norm_pdf("ﬁeld  solar-\nwind") == "fieldsolarwind"


def test_sentence_highlight_goes_to_the_line_end(tex: Path) -> None:
    [p] = place(
        [ann("月面は太陽風に直接さらされ、帯電する (Manka, (cid:1))", "出典は？")], tex, SyncTeX()
    )
    assert (p.file.name, p.lineno, p.inline, p.how) == ("intro.tex", 2, True, "text")
    assert p.comment == "[p.1] 「月面は太陽風に直接さらされ、帯電する (Manka, )」 出典は？"


def test_highlight_over_two_sentences_goes_above_the_first(tex: Path) -> None:
    quote = "Steady solutions of the sheath fall into two types. The well can form beyond"
    [p] = place([ann(quote, "split?")], tex, SyncTeX())
    assert (p.lineno, p.inline) == (5, False)
    assert p.comment.startswith('[p.1] "Steady solutions')


def test_unmatched_highlight_is_not_placed(tex: Path) -> None:
    [p] = place([ann("まったく別の文章がここにある")], tex, SyncTeX())
    assert not p.how


def test_note_beside_a_line_matches_that_line(tex: Path) -> None:
    [p] = place(
        [ann(note="根拠", kind="Text", context="昼側では表面はふつう数 V の正の")], tex, SyncTeX()
    )
    assert (p.lineno, p.how, p.comment) == (3, "position", "[p.1] 根拠")


def test_note_without_text_uses_synctex(tex: Path) -> None:
    intro = (tex.parent / "sections" / "intro.tex").resolve()
    sync = SyncTeX({1: [(100.0, intro, 2), (130.0, intro, 5)]})
    [p] = place([ann(note="ここ", kind="Text", top=120.0)], tex, sync)
    assert (p.lineno, p.how) == (5, "position")


def test_apply_writes_once_and_keeps_existing_comments(tex: Path) -> None:
    intro = tex.parent / "sections" / "intro.tex"
    notes = [
        ann("昼側では表面はふつう数 V の正の電位に帯電する", "値は？"),
        ann("月面は太陽風に直接さらされ", ""),
    ]
    apply(place(notes, tex, SyncTeX()))
    again = place(notes, tex, SyncTeX())
    apply(again)
    assert all(p.skipped for p in again)
    lines = intro.read_text(encoding="utf-8").splitlines()
    assert lines[1].endswith("%> [p.1] 「月面は太陽風に直接さらされ」")
    # the line already had a TeX comment, so the review comment goes on a line above it
    assert lines[2] == "%> [p.1] 「昼側では表面はふつう数 V の正の電位に帯電する」 値は？"
    assert lines[3].endswith("% 既存のコメント")


def test_read_synctex(tmp_path: Path) -> None:
    source = write(tmp_path / "sections" / "a.tex", "x\n")
    body = (
        "SyncTeX Version:1\nInput:1:./sections/a.tex\nUnit:1\nMagnification:1000\nContent:\n"
        "{1\n[1,3:4736286,7000000:100,200,0\nh1,4:4736286,8000000:100,200,0\n}1\n"
    )
    path = tmp_path / "main.synctex.gz"
    path.write_bytes(gzip.compress(body.encode()))
    sync = read_synctex(path, tmp_path)
    assert sync.lines_on(1) == {(source.resolve(), 3), (source.resolve(), 4)}
    assert sync.nearest(1, 0.0) == (source.resolve(), 3)


def test_read_annotations_from_a_pdf(tmp_path: Path) -> None:
    matplotlib = pytest.importorskip("matplotlib")
    pytest.importorskip("pdfplumber")
    pypdf = pytest.importorskip("pypdf")
    import pdfplumber
    from pypdf.annotations import Highlight, Text
    from pypdf.generic import ArrayObject, FloatObject, NameObject, TextStringObject

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plain = tmp_path / "plain.pdf"
    fig = plt.figure(figsize=(4, 2))
    fig.text(0.1, 0.6, "The well can form beyond the region.", fontsize=10)
    fig.savefig(plain)
    plt.close(fig)
    with pdfplumber.open(plain) as pdf:
        page = pdf.pages[0]
        chars = [c for c in page.chars if c["text"].strip()]
        height = page.height
    x0, x1 = chars[0]["x0"], chars[3]["x1"]  # "The " .. first letters of "well"
    x1 = max(c["x1"] for c in chars if c["text"] == "l")
    top, bottom = chars[0]["top"], chars[0]["bottom"]
    quad = [x0, height - top, x1, height - top, x0, height - bottom, x1, height - bottom]
    writer = pypdf.PdfWriter()
    writer.append(pypdf.PdfReader(plain))
    highlight = Highlight(
        rect=(x0, height - bottom, x1, height - top),
        quad_points=ArrayObject([FloatObject(v) for v in quad]),
    )
    highlight[NameObject("/Contents")] = TextStringObject("言い換え")
    writer.add_annotation(page_number=0, annotation=highlight)
    note = Text(rect=(5, height - bottom, 15, height - top), text="sticky")
    writer.add_annotation(page_number=0, annotation=note)
    marked = tmp_path / "marked.pdf"
    writer.write(marked)

    got = read_annotations(marked)
    assert [(a.kind, a.note) for a in got] == [("Highlight", "言い換え"), ("Text", "sticky")]
    assert got[0].quote.startswith("The well")
    assert got[1].quote == "" and got[1].context.startswith("The well can form")
