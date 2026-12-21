#!/usr/bin/env python3
"""Wait for the author's pushes and list the review comments in the manuscript (paper-rally).

    python3 rally.py wait --until 14:30 --pull [--settle 120] [--timeout 9m] [--interval 30]
    python3 rally.py comments [--since REV] [--json] [FILE ...]

``wait`` fetches the upstream branch until it has commits that HEAD lacks. It then waits until the
author has stopped pushing for --settle seconds, so that one wake-up of the agent covers a burst of
pushes, prints the commits and the ``%>`` comments they add, and exits 0. With --pull it also takes
them in when that is a fast-forward of a clean tree, and lists the new comments with what each is
attached to, so the agent can start on them at once. It exits 3 at the deadline (--until), 4 when
--timeout passes with nothing new, and 1 when there is no upstream or fetch keeps failing.
The waiting itself happens here, not in the agent: the agent spends nothing until this exits.

``comments`` lists the ``%>`` comments under manuscript/ (or in FILE) with what each is attached
to. With --since, it lists only the comments on lines added since REV (the working tree counts).
A review comment is a TeX comment that starts with ``%>``, as ``pops context`` reads it.

Run it from the paper's root. It uses only the standard library and git.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FETCH_FAILURES = 5  # consecutive failed fetches before giving up
SETTLE_CAP = 600.0  # seconds after the first push: return even if the author keeps pushing
SELECTION = "[selection]"  # a line Transplate writes before the comment: the selected sentence
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_HEADING_RE = re.compile(r"\\(?:sub)*section\*?\{")
_DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)([smh]?)")
_KIND_LABEL = {"selection": "選択した文", "sentence": "行", "paragraph": "段落"}


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def script_path() -> str:
    path = os.path.relpath(__file__)
    return path if not path.startswith("..") else __file__


# --- comments ---------------------------------------------------------------------------


def split_comment(raw: str) -> tuple[str, str | None]:
    """Split a raw line at the first unescaped ``%`` (the same rule as pops context)."""
    i = 0
    while True:
        i = raw.find("%", i)
        if i < 0:
            return raw, None
        backslashes = len(raw[:i]) - len(raw[:i].rstrip("\\"))
        if backslashes % 2 == 0:
            return raw[:i], raw[i + 1 :]
        i += 1


def is_review(comment: str | None) -> bool:
    return comment is not None and comment.startswith(">")


def clip(text: str, limit: int = 100) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def heading(text: str) -> str | None:
    """The title of a sectioning command on the line (braces balanced), or None."""
    match = _HEADING_RE.search(text)
    if not match:
        return None
    depth = 1
    for k in range(match.end(), len(text)):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        if depth == 0:
            return text[match.end() : k].strip()
    return text[match.end() :].strip()


def counterpart(path: Path) -> str:
    """The file of the other language: manuscript/en/x.tex <-> manuscript/x.tex, if it exists."""
    parts = path.parts
    if "manuscript" not in parts:
        return ""
    k = parts.index("manuscript")
    if parts[k + 1 : k + 2] == ("en",):
        other = Path(*parts[: k + 1], *parts[k + 2 :])
    else:
        other = Path(*parts[: k + 1], "en", *parts[k + 1 :])
    return other.as_posix() if other.is_file() else ""


def find_comments(path: Path) -> list[dict]:
    """Review comments in one file: a block of ``%>`` lines, or a ``%>`` after text on a line."""
    raw = path.read_text(encoding="utf-8").splitlines()
    lines = [split_comment(r) for r in raw]
    other = counterpart(path)
    found: list[dict] = []
    section, i = "", 0
    while i < len(lines):
        text, comment = lines[i]
        title = heading(text)
        if title is not None:
            section = title
        if not is_review(comment):
            i += 1
            continue
        start = i
        parts = [(comment or "")[1:].strip()]
        if text.strip():  # attached to the text on its own line
            kind, target = "sentence", text.strip()
            i += 1
        else:  # a block above a paragraph: consecutive %> lines merge
            i += 1
            while i < len(lines) and not lines[i][0].strip() and is_review(lines[i][1]):
                parts.append((lines[i][1] or "")[1:].strip())
                i += 1
            j = i
            while j < len(lines) and not lines[j][0].strip() and raw[j].strip():
                j += 1  # comment-only lines before the paragraph
            while j < len(lines) and not raw[j].strip():
                j += 1
            paragraph = []
            while j < len(lines) and raw[j].strip():
                if lines[j][0].strip():
                    paragraph.append(lines[j][0].strip())
                j += 1
            kind, target = "paragraph", " ".join(paragraph)
        if parts[0].startswith(SELECTION):
            kind, target = "selection", parts.pop(0)[len(SELECTION) :].strip()
        found.append(
            {
                "file": path.as_posix(),
                "line": start + 1,
                "end": i,  # last line of the comment block
                "section": section,
                "kind": kind,
                "target": clip(target),
                "comment": "\n".join(p for p in parts if p),
                "other": other,
            }
        )
    return found


def added_lines(rev: str, path: Path) -> set[int] | None:
    """Line numbers in the working tree added since ``rev``; None when git does not track it."""
    if not git("ls-files", "--", path.as_posix()).strip():
        return None
    numbers: set[int] = set()
    for line in git("diff", "-U0", "--no-color", rev, "--", path.as_posix()).splitlines():
        match = _HUNK_RE.match(line)
        if match:
            first = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            numbers.update(range(first, first + count))
    return numbers


def tex_files(args: list[Path]) -> list[Path]:
    if args:
        return args
    manuscript = Path("manuscript")
    if not manuscript.is_dir():
        raise SystemExit("manuscript/ が無い。論文の root で実行するか、file を指定する。")
    return sorted(manuscript.rglob("*.tex"))


def added_since(found: list[dict], files: list[Path], since: str) -> list[dict]:
    """The comments with a line added since the commit ``since``."""
    added = {path.as_posix(): added_lines(since, path) for path in files}
    return [
        c
        for c in found
        if added[c["file"]] is None
        or any(n in added[c["file"]] for n in range(c["line"], c["end"] + 1))
    ]


def print_comments(comments: list[dict]) -> None:
    for c in comments:
        print(f"{c['file']}:{c['line']}" + (f"  {c['section']}" if c["section"] else ""))
        if c["target"]:
            print(f"  {_KIND_LABEL[c['kind']]}: {c['target']}")
        for line in c["comment"].splitlines():
            print(f"  %> {line}")
        if c["other"]:
            print(f"  もう一方の言語: {c['other']}")


def cmd_comments(args: argparse.Namespace) -> int:
    files = tex_files(args.files)
    found = [c for path in files for c in find_comments(path)]
    shown = found
    if args.since:
        try:
            git("rev-parse", "--verify", "--quiet", f"{args.since}^{{commit}}")
        except RuntimeError:
            raise SystemExit(f"{args.since} は commit ではない。") from None
        shown = added_since(found, files, args.since)
    if args.json:
        print(json.dumps(shown, ensure_ascii=False, indent=1))
        return 0
    print_comments(shown)
    if args.since:
        since = f"{args.since} の後に加わったもの。全体で {len(found)} 件"
        print(f"%> コメント {len(shown)} 件（{since}）")
    else:
        print(f"%> コメント {len(found)} 件")
    return 0


# --- wait -------------------------------------------------------------------------------


def parse_until(text: str) -> dt.datetime:
    """HH:MM today, or an ISO date and time (naive local time)."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    try:
        if match:
            return dt.datetime.now().replace(
                hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0
            )
        moment = dt.datetime.fromisoformat(text.strip())
    except ValueError as err:
        raise argparse.ArgumentTypeError(
            f"時刻が読めない: {text}（14:30 か 2026-12-22T01:00）"
        ) from err
    return moment.astimezone().replace(tzinfo=None) if moment.tzinfo else moment


def parse_duration(text: str) -> float:
    match = _DURATION_RE.fullmatch(text.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"時間が読めない: {text}（600、90s、9m、1.5h）")
    return float(match.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[match.group(2)]


def incoming_diff() -> tuple[list[str], dict[str, list[int]]]:
    """The %> lines the upstream adds (path:line  %> text), and other changed lines per file."""
    comments: list[str] = []
    other: dict[str, list[int]] = {}
    path, number = "", 0
    for line in git("diff", "-U0", "--no-color", "HEAD...@{u}").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else line[4:]
            continue
        if line.startswith("--- "):
            continue
        match = _HUNK_RE.match(line)
        if match:
            number = int(match.group(1))
            continue
        if line.startswith("+"):
            _, comment = split_comment(line[1:])
            if is_review(comment):
                comments.append(f"{path}:{number}  %{comment}")
            else:
                other.setdefault(path, [0, 0])[0] += 1
            number += 1
        elif line.startswith("-"):
            other.setdefault(path, [0, 0])[1] += 1
    return comments, other


def fast_forward_blocker() -> str:
    """Why the upstream cannot be taken in as a fast-forward of a clean tree ("" if it can)."""
    if git("status", "--porcelain", "--untracked-files=no").strip():
        return "commit していない変更がある"
    if subprocess.run(["git", "merge-base", "--is-ancestor", "HEAD", "@{u}"]).returncode:
        return "push していない commit がある"
    return ""


def deliver(upstream: str, pull: bool) -> int:
    """Print what arrived; with ``pull``, take it in and list the new comments."""
    base = git("rev-parse", "--short", "HEAD").strip()
    log = git(
        "log", "--reverse", "--format=%h %ad %an  %s", "--date=format:%H:%M", "HEAD..@{u}"
    ).splitlines()
    added, other = incoming_diff()
    print(f"{upstream} に新しい commit が {len(log)} 個ある（前の HEAD {base}）。")
    for line in log:
        print(f"  {line}")
    pulled = False
    if pull:
        blocker = fast_forward_blocker()
        if blocker:
            print(f"取り込んでいない: {blocker}。")
        else:
            git("merge", "--ff-only", "--quiet", "@{u}")
            pulled = True
            print("取り込んだ（fast-forward）。")
    manuscript = Path("manuscript")
    if pulled and manuscript.is_dir():
        files = sorted(manuscript.rglob("*.tex"))
        found = added_since([c for path in files for c in find_comments(path)], files, base)
        print(f"新しい %> コメント {len(found)} 件:")
        print_comments(found)
    elif added:
        print(f"加わった %> 行（{len(added)} 行）:")
        for line in added:
            print(f"  {line}")
    if other:
        print(f"%> 以外の変更（git diff {base} で読む）:")
        for path, (plus, minus) in other.items():
            print(f"  {path} +{plus} -{minus}")
    if not pulled:
        print(f"次: git pull --rebase、python3 {script_path()} comments --since {base}")
    return 0


def cmd_wait(args: argparse.Namespace) -> int:
    try:
        upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").strip()
    except RuntimeError:
        print("upstream が無い。git push -u origin <branch> で設定してから待つ。")
        return 1
    deadline: dt.datetime | None = args.until
    began = time.monotonic()
    note = f"期限 {deadline:%Y-%m-%dT%H:%M}" if deadline else "期限なし"
    print(f"{upstream} を {args.interval:g} 秒ごとに見る（{note}）。", flush=True)
    failures, checked = 0, False
    first_seen: float | None = None  # when new commits were first seen
    last_change, last_tip = 0.0, ""
    while True:
        now = time.monotonic()
        late = bool(deadline and dt.datetime.now() >= deadline) or (
            args.timeout is not None and now - began >= args.timeout
        )
        try:
            git("fetch", "--quiet")
        except RuntimeError as err:
            failures += 1
            print(f"{time.strftime('%H:%M:%S')} {err}", file=sys.stderr, flush=True)
            if failures >= FETCH_FAILURES:
                if first_seen is not None:
                    return deliver(upstream, args.pull)
                print(f"fetch が {failures} 回続けて失敗した: {err}")
                return 1
        else:
            failures = 0
            if not checked:
                checked = True
                ahead = int(git("rev-list", "--count", "@{u}..HEAD"))
                if ahead:
                    print(
                        f"push していない commit が {ahead} 個ある（著者には見えない）。",
                        flush=True,
                    )
                if git("status", "--porcelain", "--untracked-files=no").strip():
                    print("commit していない変更がある。取り込む前に commit する。", flush=True)
            if int(git("rev-list", "--count", "HEAD..@{u}")):
                tip = git("rev-parse", "@{u}").strip()
                if tip != last_tip:  # a new push: wait until the author pauses
                    last_tip, last_change = tip, now
                    first_seen = now if first_seen is None else first_seen
                quiet = now - last_change >= args.settle
                if quiet or late or now - first_seen >= SETTLE_CAP:
                    return deliver(upstream, args.pull)
        if first_seen is None and deadline and dt.datetime.now() >= deadline:
            print(f"期限 {deadline:%H:%M} に達した。新しい commit は無い。")
            return 3
        if first_seen is None and args.timeout is not None and now - began >= args.timeout:
            print("新しい commit はまだ無い。同じ引数でもう一度待つ。")
            return 4
        pause = args.interval
        if first_seen is not None:
            pause = min(pause, max(0.0, args.settle - (now - last_change)))
        if deadline:
            pause = min(pause, max(0.0, (deadline - dt.datetime.now()).total_seconds()))
        if args.timeout is not None:
            pause = min(pause, max(0.0, args.timeout - (now - began)))
        time.sleep(pause)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rally.py", description="paper-rally: wait for the author's pushes, list %> comments"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    wait = sub.add_parser("wait", help="wait until the upstream branch has new commits")
    wait.add_argument("--until", type=parse_until, help="deadline: HH:MM today or ISO date-time")
    wait.add_argument("--timeout", type=parse_duration, help="return after this long (9m, 600)")
    wait.add_argument("--interval", type=float, default=30.0, help="seconds between fetches")
    wait.add_argument(
        "--settle",
        type=parse_duration,
        default=120.0,
        help="after a push, wait until no push came for this long (default 120 s)",
    )
    wait.add_argument(
        "--pull", action="store_true", help="take the commits in (fast-forward of a clean tree)"
    )
    comments = sub.add_parser("comments", help="list the %%> comments and what they are on")
    comments.add_argument("--since", help="only comments on lines added since this commit")
    comments.add_argument("--json", action="store_true")
    comments.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args(argv)
    return cmd_wait(args) if args.command == "wait" else cmd_comments(args)


if __name__ == "__main__":
    sys.exit(main())
