# ADR-0029: Multi-platform release images, built on native runners

- Status: Proposed
- Date: 2026-12-12T17:45Z
- Decided by: Agent-proposed, following the Owner's answer to plan §13 Q4 (D-050)
- PR: (this PR)
- Supersedes: none. Changes how ADR-0026's `publish.yml` builds. The signing identity, the tags and the visibility gate are unchanged; what gets signed grows: `--recursive` also signs each platform manifest and its BuildKit attestation manifest.

## Context

`v0.1.0` was published for `linux/amd64` only. The Owner will first test on a local ARM64 machine, then move to a VPS (D-050: "public image - X86-64 with arm"). The image must run on both.

`publish.yml` is the only workflow with package, OIDC and attestation write permissions (plan §8.4), and every action must be on the Owner's allowlist and pinned by SHA (`docs/security.md` §1.5).

## Options considered

1. **One job with QEMU emulation** (`docker/setup-qemu-action`, `platforms: linux/amd64,linux/arm64`). Pros: the smallest change. Cons: a new third-party action for the allowlist; the arm64 half builds under emulation, several times slower; a missing allowlist entry would only show at release time.
2. **Native runners, joined by digest** (GitHub's `ubuntu-24.04-arm` runners, free on public repositories). Each platform builds on its own runner and pushes by digest; a last job joins both into one tagged index with `docker buildx imagetools create`, then attests and signs it. Pros: no new action; real arm64 builds; each platform keeps its own SBOM and provenance. Cons: three jobs instead of one, and a reusable workflow for the per-platform build.
3. **A separate tag per platform.** Rejected: Compose would need different image names per machine.

## Decision

Option 2.

- `publish.yml`: `check-tag` (the release-tag check, now its own job with no permissions), then `build-amd64` and `build-arm64`, which call `publish-platform.yml` with `packages: write` only, then `publish`, which joins the two digests into one index tagged `X.Y.Z`, `X.Y` and `sha-<short>` (unchanged rules, no `latest`), attests the index and signs it with `cosign sign --recursive`, which also signs each platform image. That job runs one at a time per tag (a `concurrency` group), because it reads the digest back from the `X.Y.Z` tag. Each platform build sets the image's version label to `X.Y.Z` from the tag, as before.
- `publish-platform.yml`: one platform on a native runner, pushed by digest only, with `sbom: true` and `provenance: mode=max`. Only `publish.yml` calls it (a test checks this).
- `ci.yml`: a new job, **Image build (linux/arm64)**, builds the image on `ubuntu-24.04-arm` and checks that it imports the app and reports `aarch64`. Grype still scans the amd64 build; the Python dependencies are the same on both platforms.

## Consequences

- No change to the Owner's Actions allowlist.
- **The `main` ruleset gains a required check, "Image build (linux/arm64)",** in `.github/rulesets/main.json`. The Owner adds it to the live ruleset **after** this PR is merged (before, no PR would report it and every merge would wait).
- To get an arm64 image of `v0.1.0` without a new release, the Owner can run "Publish" by hand for `v0.1.0` (Actions → Publish → Run workflow). By design that moves `0.1.0` and `sha-ffca945` to the new multi-platform index and leaves `0.1` alone.
- The whole release path can only be tested by a release; a failure there leaves the previous release untouched, because tags move only in the last job.
- This was wrong if arm64 runners become unavailable or paid for this repository; then option 1 is the fallback.
