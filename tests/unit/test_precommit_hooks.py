"""Guards for the local pre-commit hooks that keep identifying information out (plan §2.2).

pre-commit's pygrep compiles the pattern as bytes and searches bytes (where \\w would be
ASCII-only), so these tests do the same.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

CONFIG = Path(__file__).resolve().parents[2] / ".pre-commit-config.yaml"


def local_hook(hook_id: str) -> dict[str, Any]:
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    for repo in data["repos"]:
        if repo["repo"] == "local":
            for hook in repo["hooks"]:
                if hook["id"] == hook_id:
                    assert isinstance(hook, dict)
                    return hook
    raise AssertionError(f"no local hook {hook_id!r}")


def search(pattern: str, text: str) -> re.Match[bytes] | None:
    return re.search(pattern.encode(), text.encode())


EMAIL_HOOKS = ["no-email-addresses", "no-email-addresses-in-commit-message"]
# Built at run time so this file does not trip the hook it tests.
AT = "@"


@pytest.mark.parametrize("hook_id", EMAIL_HOOKS)
@pytest.mark.parametrize(
    "text",
    [
        "167467677+happytree92@users.noreply.github.com",
        "someone@noreply.github.com.",
        "alice@example.com",
        "bob@example.org, carol@example.net",
        "dave@host.example",
        "erin@site.invalid",
        "frank@box.test",
    ],
)
def test_allowed_addresses_pass(hook_id: str, text: str) -> None:
    assert search(local_hook(hook_id)["entry"], text) is None


@pytest.mark.parametrize("hook_id", EMAIL_HOOKS)
@pytest.mark.parametrize(
    "text",
    [
        f"someone{AT}company.org",
        # An allowed domain followed by another label is a different domain.
        f"x{AT}example.com.attacker.org",
        f"a{AT}users.noreply.github.com.attacker.org",
        f"x{AT}example.com-mail.org",
        f"y{AT}host.test.attacker.org",
        f"X{AT}EXAMPLE.COM.ATTACKER.ORG",
        f"s{AT}sub.example.com.attacker.org",
    ],
)
def test_other_addresses_are_refused(hook_id: str, text: str) -> None:
    assert search(local_hook(hook_id)["entry"], text) is not None


def test_both_email_hooks_use_the_same_pattern() -> None:
    assert local_hook(EMAIL_HOOKS[0])["entry"] == local_hook(EMAIL_HOOKS[1])["entry"]
