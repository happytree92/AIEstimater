"""Synthetic inputs only. Rejections must never echo the offending values."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "privacy.py"


def git(root: Path, *args: str) -> str:
    # Git comes from the test environment PATH. All arguments are synthetic test inputs.
    return subprocess.check_output(("git", *args), cwd=root, text=True).strip()  # noqa: S607


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Synthetic")
    git(tmp_path, "config", "user.email", "test@example.com")
    return tmp_path


def blocked(root: Path, mode: str, data: str = "") -> bool:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), mode], cwd=root, input=data, capture_output=True, text=True
    )
    assert not result.stdout
    assert result.stderr in {
        "",
        "Privacy check blocked. Inspect locally for private data or unreadable input.\n",
    }
    return result.returncode != 0


@pytest.mark.parametrize(
    ("name", "blob"),
    [
        ("report.PdF", b"sample"),
        ("export.csv.txt", b"sample"),
        ("items.XLSX", b"sample"),
        ("renamed.md", b"%PDF" + b"-1.5"),
        ("notes.md", b"Bill " + b"to\n"),
        ("notes.txt", b"\x00"),
        ("private/test.py", b"sample"),
        ("notes.md", b"ABC" + b"12345678901234"),
        ("notes.md", b"555-" + b"555-0101"),
        ("notes.md", b"sample" + b"@company.org"),
    ],
)
def test_index_and_outgoing_history(repo: Path, name: str, blob: bytes) -> None:
    path = repo / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(blob)
    git(repo, "add", "-f", name)
    path.write_text("clean")
    assert blocked(repo, "index")
    git(repo, "commit", "-qm", "synthetic")
    git(repo, "rm", "-qf", name)
    git(repo, "commit", "-qm", "remove")
    assert blocked(repo, "commits", git(repo, "rev-list", "HEAD"))


def test_clean_and_prose(repo: Path) -> None:
    (repo / "demo.md").write_text("test@example.com")
    git(repo, "add", "demo.md")
    assert not blocked(repo, "index")
    git(repo, "commit", "-qm", "synthetic")
    assert not blocked(repo, "commits", git(repo, "rev-parse", "HEAD"))
    assert blocked(repo, "text", "555-" + "555-0101")
    assert blocked(repo, "commits", "unknown")
