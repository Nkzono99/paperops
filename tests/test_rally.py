"""paper-rally's script waits for the author's pushes and lists the review comments."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from paperops.harness import skill_source
from paperops.tex import find_comments

SCRIPT = skill_source() / "paper-rally" / "scripts" / "rally.py"

RESULTS = r"""\section{Results in \emph{one} pipe} \label{sec:results}
%> [selection] The loss grows with roughness.
%> say by how much
The loss grows with roughness. It saturates above 2\%.

The second paragraph. %> too long
% 2026-12-01 a note %> not a review comment
Escaped \%> is text.
A line break \\%> this one counts
"""

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def rally(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, timeout=60
    )


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def identify(repo: Path, name: str) -> None:
    git(repo, "config", "user.name", name)
    git(repo, "config", "user.email", f"{name}@example.org")


@pytest.fixture
def clones(tmp_path: Path) -> tuple[Path, Path]:
    """The agent's and the author's clones of one remote that holds the manuscript."""
    remote, agent, author = tmp_path / "remote.git", tmp_path / "agent", tmp_path / "author"
    git(tmp_path, "init", "--bare", "-q", str(remote))
    git(tmp_path, "init", "-q", str(agent))
    identify(agent, "agent")
    write(agent / "manuscript" / "sections" / "intro.tex", "First paragraph.\n\nSecond one.\n")
    git(agent, "add", ".")
    git(agent, "commit", "-q", "-m", "start")
    git(agent, "branch", "-M", "main")
    git(agent, "remote", "add", "origin", str(remote))
    git(agent, "push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", "-b", "main", str(remote), str(author))
    identify(author, "author")
    return agent, author


def test_comments_are_the_ones_pops_context_reads(tmp_path: Path) -> None:
    write(tmp_path / "manuscript" / "sections" / "results.tex", RESULTS)
    write(tmp_path / "manuscript" / "en" / "sections" / "results.tex", "Text.\n")
    result = rally(tmp_path, "comments", "--json")
    assert result.returncode == 0, result.stderr
    found = json.loads(result.stdout)

    files = sorted((tmp_path / "manuscript").rglob("*.tex"))
    expected = {(c.file, c.line) for c in find_comments(files, tmp_path)}
    assert {(c["file"], c["line"]) for c in found} == expected

    selection, sentence, escaped = found
    assert (
        selection["kind"] == "selection" and selection["section"] == r"Results in \emph{one} pipe"
    )
    assert selection["target"] == "The loss grows with roughness."
    assert selection["comment"] == "say by how much"
    assert selection["other"] == "manuscript/en/sections/results.tex"
    assert (sentence["kind"], sentence["target"], sentence["comment"]) == (
        "sentence",
        "The second paragraph.",
        "too long",
    )
    assert escaped["line"] == 9 and escaped["comment"] == "this one counts"


def test_a_comment_block_reads_the_paragraph_below(tmp_path: Path) -> None:
    write(tmp_path / "a.tex", "%> shorter\n% a plain note\n\nFirst line\nsecond line.\n\nNext.\n")
    (comment,) = json.loads(rally(tmp_path, "comments", "--json", "a.tex").stdout)
    assert comment["kind"] == "paragraph" and comment["target"] == "First line second line."


@needs_git
def test_comments_since_lists_only_the_new_ones(clones: tuple[Path, Path]) -> None:
    agent, _ = clones
    base = git(agent, "rev-parse", "HEAD")
    intro = agent / "manuscript" / "sections" / "intro.tex"
    write(intro, "%> old\nFirst paragraph.\n\nSecond one.\n")
    git(agent, "commit", "-q", "-am", "old comment")
    middle = git(agent, "rev-parse", "HEAD")
    write(intro, "%> old\nFirst paragraph.\n\n%> new\nSecond one.\n")
    write(agent / "manuscript" / "sections" / "extra.tex", "Text. %> in a new file\n")

    found = json.loads(rally(agent, "comments", "--since", middle, "--json").stdout)
    assert [c["comment"] for c in found] == ["in a new file", "new"]
    found = json.loads(rally(agent, "comments", "--since", base, "--json").stdout)
    assert len(found) == 3
    assert rally(agent, "comments", "--since", "no-such-rev").returncode != 0


@needs_git
def test_wait_returns_when_the_author_pushes(clones: tuple[Path, Path]) -> None:
    agent, author = clones
    head = git(agent, "rev-parse", "--short", "HEAD")
    write(
        author / "manuscript" / "sections" / "intro.tex",
        "First paragraph.\n\n%> why?\nSecond one.\n",
    )
    git(author, "commit", "-q", "-am", "review")
    git(author, "push", "-q")

    result = rally(agent, "wait", "--timeout", "30", "--interval", "0.2", "--settle", "0")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "manuscript/sections/intro.tex:3  %> why?" in result.stdout
    assert f"前の HEAD {head}" in result.stdout
    assert git(agent, "rev-parse", "--short", "HEAD") == head  # not taken in without --pull


@needs_git
def test_wait_gathers_a_burst_of_pushes_and_takes_them_in(clones: tuple[Path, Path]) -> None:
    agent, author = clones
    intro = author / "manuscript" / "sections" / "intro.tex"
    write(intro, "%> first\nFirst paragraph.\n\nSecond one.\n")
    git(author, "commit", "-q", "-am", "review 1")
    git(author, "push", "-q")
    waiting = subprocess.Popen(
        [sys.executable, str(SCRIPT), "wait", "--pull", "--settle", "2", "--interval", "0.2"],
        cwd=agent,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.8)
    write(intro, "%> first\nFirst paragraph.\n\n%> second\nSecond one.\n")
    git(author, "commit", "-q", "-am", "review 2")
    git(author, "push", "-q")
    out, err = waiting.communicate(timeout=60)

    assert waiting.returncode == 0, out + err
    assert "新しい commit が 2 個ある" in out and "取り込んだ" in out
    assert git(agent, "rev-parse", "HEAD") == git(author, "rev-parse", "HEAD")
    assert "新しい %> コメント 2 件" in out
    assert "  段落: First paragraph.\n  %> first" in out
    assert "  段落: Second one.\n  %> second" in out


@needs_git
def test_wait_leaves_a_dirty_tree_alone(clones: tuple[Path, Path]) -> None:
    agent, author = clones
    write(author / "manuscript" / "sections" / "intro.tex", "%> why?\nFirst paragraph.\n")
    git(author, "commit", "-q", "-am", "review")
    git(author, "push", "-q")
    head = git(agent, "rev-parse", "HEAD")
    write(agent / "manuscript" / "sections" / "intro.tex", "First paragraph, edited.\n")

    result = rally(agent, "wait", "--pull", "--settle", "0", "--timeout", "30", "--interval", "0.2")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "取り込んでいない: commit していない変更がある" in result.stdout
    assert git(agent, "rev-parse", "HEAD") == head


@needs_git
def test_wait_stops_at_the_timeout_and_the_deadline(clones: tuple[Path, Path]) -> None:
    agent, _ = clones
    assert rally(agent, "wait", "--timeout", "0.3", "--interval", "0.1").returncode == 4
    assert rally(agent, "wait", "--until", "2000-01-01T00:00", "--interval", "0.1").returncode == 3
    git(agent, "branch", "-q", "--unset-upstream")
    assert rally(agent, "wait", "--timeout", "1").returncode == 1
