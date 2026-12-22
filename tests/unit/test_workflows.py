"""Guards for the GitHub Actions workflows (plan §2.3, §8.4, §9.1; ADR-0024 to ADR-0027)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOW_FILES = sorted(WORKFLOWS_DIR.glob("*.yml"))
# owner/repo[/path]@<40 hex> # vX.Y.Z
PINNED = re.compile(r"^[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40} # v\d+(\.\d+)*$")


def load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def triggers(path: Path) -> dict[str, Any]:
    # YAML 1.1 reads the key `on` as True.
    data: dict[object, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    on = data[True]
    assert isinstance(on, dict)
    return on


def all_steps(path: Path) -> list[dict[str, Any]]:
    return [step for job in load(path)["jobs"].values() for step in job.get("steps", [])]


def uses_lines(path: Path) -> list[str]:
    return [
        line.split("uses:", 1)[1].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip().removeprefix("- ").startswith("uses:")
    ]


def test_expected_workflows_exist() -> None:
    names = {path.name for path in WORKFLOW_FILES}
    expected = {"ci.yml", "release-please.yml", "publish.yml", "publish-platform.yml"}
    assert expected | {"review.yml", "evals.yml"} <= names


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.stem)
def test_actions_are_pinned_by_sha_with_a_version_comment(path: Path) -> None:
    for ref in uses_lines(path):
        if ref.startswith("./"):
            continue  # a workflow in this repository
        assert PINNED.match(ref), f"{path.name}: not pinned by full SHA with a version: {ref}"


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.stem)
def test_top_level_permissions_are_explicit_and_read_only(path: Path) -> None:
    permissions = load(path).get("permissions")
    assert permissions is not None, f"{path.name}: no top-level permissions"
    assert all(value in ("read", "none") for value in permissions.values())


def write_scopes(job: dict[str, Any]) -> set[str]:
    return {scope for scope, value in (job.get("permissions") or {}).items() if value == "write"}


def test_only_publish_gets_package_oidc_and_attestation_writes() -> None:
    # Plan §8.4: only publish.yml (and the job in release-please.yml that calls it).
    privileged = {"packages", "id-token", "attestations"}
    for path in WORKFLOW_FILES:
        for name, job in load(path)["jobs"].items():
            if path.name in {"publish.yml", "publish-platform.yml"}:
                continue
            if (path.name, name) == ("release-please.yml", "publish"):
                continue
            assert not write_scopes(job) & privileged, f"{path.name}:{name}"


def test_publish_splits_its_write_permissions_by_job() -> None:
    # Only the index job, which runs no Dockerfile, gets OIDC and attestation writes; the
    # build jobs, which run the Dockerfile, may only push packages (review round 1 on #13).
    publish = load(WORKFLOWS_DIR / "publish.yml")["jobs"]
    assert publish["check-tag"]["permissions"] == {}
    for name in ("build-amd64", "build-arm64"):
        assert write_scopes(publish[name]) == {"packages"}, name
    assert write_scopes(publish["publish"]) == {"packages", "id-token", "attestations"}
    platform = load(WORKFLOWS_DIR / "publish-platform.yml")["jobs"]
    assert list(platform) == ["build"]
    assert write_scopes(platform["build"]) == {"packages"}


def test_publish_serializes_the_index_job_per_tag() -> None:
    concurrency = load(WORKFLOWS_DIR / "publish.yml")["jobs"]["publish"]["concurrency"]
    assert "inputs.tag" in concurrency["group"]
    assert concurrency["cancel-in-progress"] is False


def test_reviewer_job_is_read_only() -> None:
    jobs = load(WORKFLOWS_DIR / "review.yml")["jobs"]
    review = jobs["review"]
    assert write_scopes(review) == set()
    action = "anthropics/claude-code-action@"
    steps = [step for step in review["steps"] if action in step.get("uses", "")]
    assert len(steps) == 1
    args = steps[0]["with"]["claude_args"]
    allowed = re.search(r"--allowedTools (\S+)", args)
    assert allowed is not None
    assert set(allowed.group(1).split(",")) <= {"Read", "Grep", "Glob"}
    disallowed = re.search(r"--disallowedTools (\S+)", args)
    assert disallowed is not None
    assert {"Bash", "Write", "Edit"} <= set(disallowed.group(1).split(","))
    assert "--append-system-prompt-file .claude/agents/pr-reviewer.md" in args
    # Only the job that posts the comment may write, and only to pull requests.
    assert write_scopes(jobs["comment"]) == {"pull-requests"}
    assert "steps" in jobs["comment"]
    assert not any("uses" in step for step in jobs["comment"]["steps"])


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.stem)
def test_no_trigger_runs_with_secrets_on_untrusted_code(path: Path) -> None:
    # pull_request_target and workflow_run run with secrets in the base context; a later
    # switch to either would hand secrets to fork code (review round 1, #19 F2).
    assert not {"pull_request_target", "workflow_run"} & set(triggers(path))


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.stem)
def test_checkouts_keep_no_credentials(path: Path) -> None:
    for step in all_steps(path):
        if step.get("uses", "").startswith("actions/checkout@"):
            assert step.get("with", {}).get("persist-credentials") is False, path.name


@pytest.mark.parametrize("path", WORKFLOW_FILES, ids=lambda p: p.stem)
def test_no_expressions_inside_run_blocks(path: Path) -> None:
    # Expressions go through env: and quoted variables, never into the script text.
    for step in all_steps(path):
        assert "${{" not in step.get("run", ""), f"{path.name}: {step.get('name')}"


@pytest.mark.parametrize(("name", "job"), [("review.yml", "review"), ("evals.yml", "evals")])
def test_jobs_with_api_keys_skip_forks(name: str, job: str) -> None:
    condition = load(WORKFLOWS_DIR / name)["jobs"][job]["if"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition


def test_reviewer_runs_only_on_pull_request_with_hooks_off() -> None:
    path = WORKFLOWS_DIR / "review.yml"
    assert set(triggers(path)) == {"pull_request"}
    steps = load(path)["jobs"]["review"]["steps"]
    claude = next(step for step in steps if "claude-code-action@" in step.get("uses", ""))
    settings = re.search(r"--settings '([^']*)'", claude["with"]["claude_args"])
    assert settings is not None
    assert json.loads(settings.group(1)) == {"disableAllHooks": True}
    # Second guard (D-044): before Claude runs, the base branch's copy of every hook script
    # replaces the PR's. The restore step only handles "$CLAUDE_PROJECT_DIR"/<path> commands.
    hooks = json.loads((WORKFLOWS_DIR.parents[1] / ".claude" / "settings.json").read_text())
    commands = [
        hook["command"]
        for groups in hooks.get("hooks", {}).values()
        for group in groups
        for hook in group["hooks"]
    ]
    # The same rule as the restore step: a relative path without "..".
    supported = r'"\$CLAUDE_PROJECT_DIR"/[A-Za-z0-9_][A-Za-z0-9_./-]*'
    assert all(re.fullmatch(supported, c) and ".." not in c for c in commands), commands
    before = steps[: steps.index(claude)]
    marker = ".claude/settings.json?ref=${BASE_SHA}"
    restore = [step for step in before if marker in step.get("run", "")]
    assert len(restore) == 1
    assert restore[0].get("shell") == "bash", "bash -eo pipefail, so a failed jq fails the step"
    assert restore[0]["env"]["BASE_SHA"] == "${{ github.event.pull_request.base.sha }}"
    assert "exit 0" not in "".join(step.get("run", "") for step in before), "no no-op overwrite"


def test_release_uses_only_the_app_token() -> None:
    # ADR-0025, D-043: no GITHUB_TOKEN fallback, and the job's own token gets no permissions.
    job = load(WORKFLOWS_DIR / "release-please.yml")["jobs"]["release-please"]
    assert job["permissions"] == {}
    release = next(step for step in job["steps"] if step.get("id") == "release")
    source = release["with"]["token"]
    assert source.replace(" ", "") == "${{steps.app-token.outputs.token}}", source
    assert release["if"] == "vars.RELEASE_APP_CLIENT_ID != ''"


RULESETS_DIR = WORKFLOWS_DIR.parent / "rulesets"
GITHUB_ACTIONS_APP_ID = 15368


def ruleset(name: str) -> dict[str, Any]:
    data = json.loads((RULESETS_DIR / name).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def rules_by_type(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {rule["type"]: rule.get("parameters", {}) for rule in data["rules"]}


def test_main_ruleset_requires_every_ci_job_and_blocks_history_changes() -> None:
    data = ruleset("main.json")
    assert data["target"] == "branch"
    assert data["enforcement"] == "active"
    assert data["bypass_actors"] == []
    assert data["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    rules = rules_by_type(data)
    assert {"deletion", "non_fast_forward", "required_linear_history"} <= rules.keys()
    assert rules["pull_request"]["allowed_merge_methods"] == ["squash"]
    assert rules["pull_request"]["dismiss_stale_reviews_on_push"] is True
    checks = rules["required_status_checks"]
    assert checks["strict_required_status_checks_policy"] is True
    ci_jobs = {job["name"] for job in load(WORKFLOWS_DIR / "ci.yml")["jobs"].values()}
    required = checks["required_status_checks"]
    assert {check["context"] for check in required} == ci_jobs
    assert {check["integration_id"] for check in required} == {GITHUB_ACTIONS_APP_ID}


def test_release_tags_cannot_be_moved_or_deleted() -> None:
    data = ruleset("release-tags.json")
    assert data["target"] == "tag"
    assert data["enforcement"] == "active"
    assert data["bypass_actors"] == []
    assert data["conditions"]["ref_name"]["include"] == ["refs/tags/v*"]
    # Creating a tag stays allowed: the release App creates them (ADR-0025).
    assert set(rules_by_type(data)) == {"deletion", "update"}


def test_publish_platform_is_only_called_by_publish() -> None:
    # It pushes with packages: write, so nothing but publish.yml may start it (ADR-0029).
    assert set(triggers(WORKFLOWS_DIR / "publish-platform.yml")) == {"workflow_call"}
    callers = [
        (path.name, name)
        for path in WORKFLOW_FILES
        for name, job in load(path)["jobs"].items()
        if job.get("uses", "").endswith("/publish-platform.yml")
    ]
    assert sorted(callers) == [("publish.yml", "build-amd64"), ("publish.yml", "build-arm64")]


def test_release_image_is_built_natively_for_both_platforms() -> None:
    jobs = load(WORKFLOWS_DIR / "publish.yml")["jobs"]
    platforms = {
        jobs[name]["with"]["platform"]: jobs[name]["with"]["runner"]
        for name in ("build-amd64", "build-arm64")
    }
    assert platforms == {"linux/amd64": "ubuntu-24.04", "linux/arm64": "ubuntu-24.04-arm"}
    assert set(jobs["publish"]["needs"]) == {"build-amd64", "build-arm64"}
    for name in ("build-amd64", "build-arm64"):
        assert jobs[name]["needs"] == "check-tag"
    # The index is what gets attested and signed, not one platform's image.
    publish_steps = jobs["publish"]["steps"]
    signed = [step for step in publish_steps if "cosign sign" in step.get("run", "")]
    assert len(signed) == 1
    assert signed[0]["env"]["DIGEST"] == "${{ steps.index.outputs.digest }}"
    assert "--recursive" in signed[0]["run"]
    build = load(WORKFLOWS_DIR / "publish-platform.yml")["jobs"]["build"]
    push = next(step for step in build["steps"] if step.get("id") == "build")["with"]
    assert "push-by-digest=true" in push["outputs"]
    assert push["sbom"] is True
    assert push["provenance"] == "mode=max"
    assert "tags" not in push


def test_ci_builds_the_image_on_arm64() -> None:
    job = load(WORKFLOWS_DIR / "ci.yml")["jobs"]["image-arm64"]
    assert job["runs-on"] == "ubuntu-24.04-arm"


def test_review_waits_for_current_non_private_candidate() -> None:
    workflow = load(WORKFLOWS_DIR / "review.yml")
    assert workflow["concurrency"]["cancel-in-progress"] is True
    steps = workflow["jobs"]["review"]["steps"]
    wait = next(s for s in steps if s.get("run") == "sleep 45")
    packet = next(s for s in steps if s.get("id") == "packet")
    model = next(s for s in steps if s.get("id") == "claude")
    assert steps.index(wait) < steps.index(packet) < steps.index(model)
    assert "steps.packet.outputs.ready == 'true'" in model["if"]
    assert "env.HAS_KEY == 'true'" in model["if"]
    assert packet["env"]["EXPECTED"] == "${{ github.event.pull_request.head.sha }}"
    assert ' "$current" == "$EXPECTED"' in packet["run"]
    assert "deny_matches" in packet["run"]


def test_ci_replays_synthetic_estimates_without_credentials() -> None:
    path = WORKFLOWS_DIR / "ci.yml"
    steps = load(path)["jobs"]["checks"]["steps"]
    replay = next(s for s in steps if s.get("run") == "uv run --locked python -m evals.run")
    assert "if" not in replay
    assert "continue-on-error" not in replay
    assert "secrets." not in path.read_text(encoding="utf-8")


def test_evaluations_run_offline_only() -> None:
    path = WORKFLOWS_DIR / "evals.yml"
    workflow = path.read_text(encoding="utf-8")
    assert "secrets" not in workflow
    assert "--live" not in workflow
    commands = [step["run"] for step in all_steps(path) if "run" in step]
    assert "uv run --locked python -m evals.run" in commands
