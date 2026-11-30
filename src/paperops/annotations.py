"""Turn PDF annotations (highlights and notes) into ``%>`` review comments in the TeX source.

The author reads the built PDF, highlights text and writes notes in any PDF viewer, and saves the
PDF. ``pops annotations PDF`` reads those annotations and places each one in the source:

* text-markup annotations (highlight, underline, ...) are matched by the marked text against the
  source lines; the PDF of a CJK font often loses digits and math, so only letters are compared;
* the SyncTeX file of the last build (``build/<job>.synctex.gz``) narrows the search to the lines
  typeset on the annotated page, and places notes without marked text by their height on the page.

A comment on one source line is appended to that line (``... %> note``, a sentence comment);
one that spans several lines goes on its own line above the first (a paragraph comment).
"""

from __future__ import annotations

import gzip
import hashlib
import re
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass, field
from pathlib import Path

from paperops.project import PaperopsError
from paperops.tex import Line, expand

MARKUP = {"Highlight", "Underline", "Squiggly", "StrikeOut"}
NOTES = {"Text", "FreeText"}
SENTENCE = 0.6  # share of the marked text's character n-grams that the matched lines must hold
EXTEND = 0.15  # share a neighbouring line must add to join a highlight that spans sentences
QUOTE_LIMIT = 40


@dataclass(frozen=True)
class Annotation:
    page: int  # 1-based
    kind: str
    quote: str  # the marked text as the PDF gives it ("" for a note)
    note: str  # the author's text
    top: float  # from the top of the page, in PDF points
    bottom: float
    key: str
    context: str = ""  # for a note: the PDF text line it sits beside


@dataclass
class Placement:
    annotation: Annotation
    file: Path | None = None
    lineno: int = 0  # 1-based line in ``file``
    inline: bool = False  # append to the line instead of a line above it
    how: str = ""  # "text", "position", or "" when not placed
    comment: str = ""
    skipped: bool = False  # the same comment is already in the file


# ---------------------------------------------------------------- reading the PDF


def read_annotations(pdf_path: Path) -> list[Annotation]:
    try:
        import pdfplumber
    except ImportError as exc:  # optional dependency
        raise PaperopsError(
            "reading PDF annotations needs pdfplumber: install paper-harness-cli[pdf] "
            "(uv tool install --reinstall 'paper-harness-cli[pdf] @ <path>')"
        ) from exc
    out: list[Annotation] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for annot in page.annots:
                data = annot.get("data") or {}
                kind = _name(data.get("Subtype"))
                if kind not in MARKUP | NOTES:
                    continue
                note = _text(annot.get("contents") or data.get("Contents"))
                boxes = _quads(data.get("QuadPoints"), page.height) or [
                    (annot["x0"], annot["top"], annot["x1"], annot["bottom"])
                ]
                quote = _marked_text(page.chars, boxes) if kind in MARKUP else ""
                if not (quote or note):
                    continue
                top = min(b[1] for b in boxes)
                bottom = max(b[3] for b in boxes)
                context = "" if quote else _line_beside(page.chars, (top + bottom) / 2)
                key = (
                    _text(data.get("NM"))
                    or hashlib.sha1(
                        f"{page.page_number}:{top:.1f}:{kind}:{quote}:{note}".encode()
                    ).hexdigest()[:12]
                )
                out.append(
                    Annotation(page.page_number, kind, quote, note, top, bottom, key, context)
                )
    return out


def _name(value: object) -> str:
    return str(getattr(value, "name", value) or "").lstrip("/")


def _text(value: object) -> str:
    if isinstance(value, bytes):
        for codec in ("utf-16", "utf-8", "latin-1"):
            try:
                value = value.decode(codec)
                break
            except UnicodeDecodeError:
                continue
    return " ".join(str(value or "").split())


def _quads(points: object, height: float) -> list[tuple[float, float, float, float]]:
    """QuadPoints (PDF space, origin at the bottom) as (x0, top, x1, bottom) boxes."""
    if not isinstance(points, list | tuple) or len(points) < 8:
        return []
    boxes = []
    for i in range(0, len(points) - 7, 8):
        xs = [float(points[i + j]) for j in (0, 2, 4, 6)]
        ys = [float(points[i + j]) for j in (1, 3, 5, 7)]
        boxes.append((min(xs), height - max(ys), max(xs), height - min(ys)))
    return boxes


def _marked_text(chars: list[dict], boxes: list[tuple[float, float, float, float]]) -> str:
    picked = []
    for ch in chars:
        cx = (ch["x0"] + ch["x1"]) / 2
        cy = (ch["top"] + ch["bottom"]) / 2
        if any(x0 - 1 <= cx <= x1 + 1 and t - 1 <= cy <= b + 1 for x0, t, x1, b in boxes):
            picked.append(ch)
    return _join(picked)


def _join(chars: list[dict]) -> str:
    """Glyphs to text. PDFs carry no space glyphs, so put a space at a gap or a line break
    between two Latin glyphs (none between CJK glyphs)."""
    out: list[str] = []
    prev = None
    for ch in chars:
        text = _CID.sub("", ch["text"])
        if not text:
            continue
        if prev is not None:
            new_row = abs(ch["top"] - prev["top"]) > 0.5 * (prev["bottom"] - prev["top"])
            gap = ch["x0"] - prev["x1"] > 0.2 * (prev["bottom"] - prev["top"])
            latin = prev["text"][-1:].isascii() and text[:1].isascii()
            if (new_row and latin and not out[-1].endswith("-")) or (gap and not new_row):
                out.append(" ")
        out.append(text)
        prev = ch
    return " ".join("".join(out).split())


def _line_beside(chars: list[dict], y: float) -> str:
    """The text line at height ``y`` (or the nearest one): where a note without marked text sits."""
    if not chars:
        return ""
    row = min(
        chars,
        key=lambda c: (
            0 if c["top"] <= y <= c["bottom"] else min(abs(c["top"] - y), abs(c["bottom"] - y))
        ),
    )
    mid = (row["top"] + row["bottom"]) / 2
    same = [c for c in chars if c["top"] - 1 <= mid <= c["bottom"] + 1]
    return _join(sorted(same, key=lambda c: c["x0"]))


# ---------------------------------------------------------------- matching text

_CID = re.compile(r"\(cid:\d+\)")
_DROP_WITH_ARG = re.compile(
    r"\\(?:cite[a-z]*|ref|eqref|appref|label|includegraphics|bibliography\w*)\*?"
    r"(?:\[[^\]]*\])*\{[^}]*\}"
)
_COMMAND = re.compile(r"\\[A-Za-z@]+\*?")


def norm_pdf(text: str) -> str:
    text = unicodedata.normalize("NFKC", _CID.sub("", text))
    return "".join(ch for ch in text if ch.isalpha()).lower()


def norm_tex(text: str) -> str:
    text = _COMMAND.sub("", _DROP_WITH_ARG.sub("", text))
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if ch.isalpha()).lower()


def _grams(text: str, n: int) -> set[str]:
    if len(text) < n:
        return {text} if text else set()
    return {text[i : i + n] for i in range(len(text) - n + 1)}


# ---------------------------------------------------------------- SyncTeX


@dataclass
class SyncTeX:
    """Source lines typeset on each page, with their heights (PDF points from the top)."""

    pages: dict[int, list[tuple[float, Path, int]]] = field(default_factory=dict)

    def lines_on(self, page: int) -> set[tuple[Path, int]]:
        return {(path, line) for _, path, line in self.pages.get(page, [])}

    def nearest(self, page: int, y: float) -> tuple[Path, int] | None:
        records = self.pages.get(page)
        if not records:
            return None
        ys = [r[0] for r in records]
        i = bisect_left(ys, y)  # the first record at or below y: the line the note sits on
        _, path, line = records[min(i, len(records) - 1)]
        return path, line


_INPUT = re.compile(r"^Input:(\d+):(.*)$")
_RECORD = re.compile(r"^[\[(hvxkg$](\d+),(\d+)(?::(-?\d+),(-?\d+))?")


def read_synctex(path: Path, workdir: Path) -> SyncTeX:
    sync = SyncTeX()
    if not path.is_file():
        return sync
    inputs: dict[str, Path] = {}
    unit, mag, page = 1.0, 1000.0, 0
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if m := _INPUT.match(line):
                p = Path(m.group(2))
                inputs[m.group(1)] = (p if p.is_absolute() else workdir / p).resolve()
            elif line.startswith("Unit:"):
                unit = float(line[5:] or 1)
            elif line.startswith("Magnification:"):
                mag = float(line[14:] or 1000)
            elif line.startswith("{") and line[1:].isdigit():
                page = int(line[1:])
            elif page and (m := _RECORD.match(line)) and m.group(3) is not None:
                source = inputs.get(m.group(1))
                if source is None:
                    continue
                # SyncTeX positions are scaled points from the TeX origin (1 inch from the corner)
                y = int(m.group(4)) * unit * mag / 1000 / 65536 * 72 / 72.27 + 72
                sync.pages.setdefault(page, []).append((y, source, int(m.group(2))))
    for records in sync.pages.values():
        records.sort(key=lambda r: r[0])
    return sync


# ---------------------------------------------------------------- placing


def place(
    annotations: list[Annotation], main: Path, sync: SyncTeX, lang: str = "ja"
) -> list[Placement]:
    source = [ln for ln in expand(main) if ln.text.strip()]
    normed = [norm_tex(ln.text) for ln in source]
    index = {(ln.file.resolve(), ln.lineno): i for i, ln in enumerate(source)}
    out = []
    for ann in annotations:
        result = Placement(ann)
        quote = norm_pdf(ann.quote)
        if quote:
            _place_by_text(result, quote, source, normed, index, sync)
        elif ann.context and len(norm_pdf(ann.context)) >= 6:
            # a note beside a line: match that line's text (SyncTeX gives the end of a macro
            # argument, e.g. the closing brace of a caption, for every line inside it)
            _place_by_text(result, norm_pdf(ann.context), source, normed, index, sync)
            if result.how:
                result.how, result.inline = "position", True
        if not result.how:
            spot = sync.nearest(ann.page, ann.top)
            i = index.get(spot) if spot else None
            if i is None and spot:  # the record may be on a blank or comment line
                i = _next_text_line(spot, source, index)
            if i is not None:
                result.file, result.lineno = source[i].file, source[i].lineno
                result.how = "position"
                result.inline = not ann.quote or len(quote) < 8
        if result.how:
            result.comment = _comment(ann, lang)
        out.append(result)
    return out


def _place_by_text(
    result: Placement,
    quote: str,
    source: list[Line],
    normed: list[str],
    index: dict[tuple[Path, int], int],
    sync: SyncTeX,
) -> None:
    n = 3 if len(quote) >= 6 else 1
    want = _grams(quote, n)
    grams = [_grams(text, n) for text in normed]
    cover = [len(want & g) / len(want) if want else 0.0 for g in grams]
    on_page = {index[k] for k in sync.lines_on(result.annotation.page) if k in index}
    near = {j for i in on_page for j in range(i - 3, i + 4)}  # paragraph lines around a record
    pools = [near, set(range(len(source)))] if near else [set(range(len(source)))]
    for pool in pools:
        best = max(pool, key=lambda i: (cover[i], -i), default=None)
        if best is None or cover[best] == 0:
            continue
        # The marked text may run into the neighbouring sentences: take a neighbour when it
        # holds a real share of what the lines so far do not (shared words do not count).
        lo = hi = best
        left = want - grams[best]
        grew = True
        while grew:
            grew = False
            for j in (lo - 1, hi + 1):
                if j in pool and len(left & grams[j]) >= EXTEND * len(want):
                    left -= grams[j]
                    lo, hi, grew = min(lo, j), max(hi, j), True
        if 1 - len(left) / len(want) >= SENTENCE:
            _set(result, source[lo], inline=lo == hi)
            return


def _set(result: Placement, line: Line, inline: bool) -> None:
    result.file, result.lineno, result.inline, result.how = line.file, line.lineno, inline, "text"


def _next_text_line(
    spot: tuple[Path, int], source: list[Line], index: dict[tuple[Path, int], int]
) -> int | None:
    path, lineno = spot
    for k in range(lineno, lineno + 20):
        if (path, k) in index:
            return index[(path, k)]
    return None


def _comment(ann: Annotation, lang: str) -> str:
    """``[p.N] 「marked text」 note`` (English marked text in double quotes)."""
    parts = [f"[p.{ann.page}]"]
    if ann.quote:
        quote = " ".join(_CID.sub("", ann.quote).split())
        latin = quote.isascii()
        if len(quote) > QUOTE_LIMIT:
            quote = quote[: QUOTE_LIMIT - 1] + "…"
        parts.append(f'"{quote}"' if latin else f"「{quote}」")
    if ann.note:
        parts.append(ann.note)
    elif ann.kind == "StrikeOut":
        parts.append("削除" if lang == "ja" else "delete")
    return " ".join(parts)


def apply(placements: list[Placement]) -> None:
    """Write the comments into the source files (bottom-up within each file)."""
    by_file: dict[Path, list[Placement]] = {}
    for p in placements:
        if p.how and p.file:
            by_file.setdefault(p.file, []).append(p)
    for path, items in by_file.items():
        raw = path.read_text(encoding="utf-8")
        lines = raw.splitlines(keepends=True)
        for p in sorted(items, key=lambda p: p.lineno, reverse=True):
            if f"%> {p.comment}" in raw:
                p.skipped = True
                continue
            i = p.lineno - 1
            line = lines[i]
            body = line.rstrip("\r\n")
            end = line[len(body) :] or "\n"
            if p.inline and "%" not in body:
                lines[i] = f"{body} %> {p.comment}{end}"
            else:
                indent = body[: len(body) - len(body.lstrip())]
                lines.insert(i, f"{indent}%> {p.comment}{end}")
        path.write_text("".join(lines), encoding="utf-8")


def render(placements: list[Placement], root: Path) -> str:
    out = []
    for p in placements:
        a = p.annotation
        what = f"p.{a.page} {a.kind}"
        if p.how:
            rel = p.file.relative_to(root) if p.file and p.file.is_relative_to(root) else p.file
            state = " (already there)" if p.skipped else ""
            mode = "line end" if p.inline else "above"
            out.append(f"{what} -> {rel}:{p.lineno} [{p.how}, {mode}]{state}: {p.comment}")
        else:
            out.append(f"{what} -> NOT PLACED: {a.quote or ''} {a.note}".rstrip())
    placed = sum(1 for p in placements if p.how and not p.skipped)
    missing = sum(1 for p in placements if not p.how)
    out.append(f"{placed} placed, {missing} not placed, {len(placements)} annotations")
    return "\n".join(out)
