"""Screen the Git index, commits and review text without printing matches."""

import re
import subprocess
import sys
from pathlib import Path

PRIVATE_DIRS = {"data", "attachments", "uploads", "exports", "backups", "private", "customer-data"}
BLOCKED = re.compile(
    r"\.(pdf|csv|tsv|xls\w*|ods|doc\w*|sqlite\w*|db|sql|dump|backup|zip|tar|gz|7z|log|jsonl|"
    r"png|jpe?g|webp|heic|pem|key|p8|p12|pfx|age|sops)(\.|$)"
)
VIN = re.compile(r"\b(?=[A-HJ-NPR-Z0-9]{13}[0-9]{4}\b)(?=[A-Z0-9]*[A-Z])[A-HJ-NPR-Z0-9]{17}\b")
CONTACT = re.compile(
    r"(?<!\d)(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)|"
    r"(?im:^\s*(?:bill to\b|(?:customer (?:phone|name|address)|invoice no\.)\s*:))|"
    r"(?i:qty on hand,\s*purchase cost,\s*sales price)"
)
EMAIL = re.compile(r"(?i)[\w.+-]+@([\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?![\w-]))")
PUBLIC = {
    "users.noreply.github.com",
    "noreply.github.com",
    "example.com",
    "example.net",
    "example.org",
}


def check(text: str) -> None:
    if "\0" in text or "%PDF" + "-" in text or CONTACT.search(text) or VIN.search(text.upper()):
        raise ValueError
    for domain in EMAIL.findall(text.lower()):
        if domain not in PUBLIC and not domain.endswith((".example", ".invalid", ".test")):
            raise ValueError


def check_path(name: str) -> None:
    check(name)
    path = Path(name.casefold())
    if (
        PRIVATE_DIRS.intersection(path.parts)
        or BLOCKED.search(path.name)
        or (path.name.startswith(".env") and path.name != ".env.example")
    ):
        raise ValueError


def git(*args: str) -> bytes:
    # Fixed Git operations with argument arrays only. No shell or external diff.
    return subprocess.check_output(("git", *args), stderr=subprocess.DEVNULL)  # noqa: S603, S607


def scan(revision: str) -> None:
    if revision:
        if not re.fullmatch("[a-f0-9]{40,64}", revision):
            raise ValueError
        identity = git("show", "-s", "--format=%an %ae%n%cn %ce", revision).decode()
        # GitHub adds its own committer address on web merges.
        check(identity.replace(" noreply" + "@github.com\n", "\n"))
        check(git("show", "-s", "--format=%B", revision).decode())
        cmd = ("diff-tree", "--root", "-m", "-r", "--no-commit-id", revision)
    else:
        cmd = ("diff", "--cached")
    names = git(*cmd, "--name-only", "--no-renames", "--diff-filter=ACMT", "-z")
    for name in set(names.decode().split("\0")) - {""}:
        check_path(name)
        check(git("cat-file", "blob", f"{revision}:{name}").decode())


def main(args: list[str]) -> None:
    if args == ["index"]:
        scan("")
    elif args == ["commits"]:
        for sha in sys.stdin:
            scan(sha.strip())
    elif args == ["text"]:
        check(sys.stdin.read())
    elif args and args[0] == "messages":
        for file in args[1:]:
            check(Path(file).read_text(encoding="utf-8"))
    else:
        raise ValueError


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, subprocess.CalledProcessError) as _error:
        sys.exit("Privacy check blocked. Inspect locally for private data or unreadable input.")
