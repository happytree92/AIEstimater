# ADR-0026: Publishing the release image, and when to sign it

- Status: Accepted
- Date: 2026-12-12T11:55Z
- Decided by: Agent-proposed; accepted when PR #18 was merged (`58c5bf6`, 2026-12-12, by the reviewer session with the Owner's go-ahead: "merge 14 through 20 once they're clear"); when signing starts is still the Owner's call (HANDOFF §3)
- PR: #18 (squash commit `58c5bf6`)

## Context
DEVELOPER_PLAN §9.1 has `publish.yml` build the image for a release tag, tag it `X.Y.Z`, `X.Y` and `sha-<short>`, push it to GHCR, add an SBOM and a provenance attestation, and sign it with cosign (keyless). ADR-0025 starts it from the release workflow (`workflow_call`) or by hand (`workflow_dispatch`).

Keyless signing is not private. Sigstore's Fulcio issues a short-lived certificate whose subject is the workflow that signed (`https://github.com/<owner>/<repo>/.github/workflows/publish.yml@<ref>`), logs it in a public certificate-transparency log, and cosign records the signature in the public Rekor log. Both are append-only: an entry can't be removed. The repository is private and anonymous (`CLAUDE.md`), so signing now would publish its owner handle, name and workflow for good.

GitHub's build-provenance attestations (`actions/attest-build-provenance`) for a private repository use GitHub's own Sigstore instance, not the public logs, but are only offered on some plans (GitHub Enterprise Cloud, per the agent's knowledge: **verify**). On other plans the step fails.

## Options considered
1. **Sign keyless now:** meets plan §9.1 and M2's Definition of Done; puts the private repository's name in public logs, permanently.
2. **Sign with a cosign key pair stored as a secret:** signed now, nothing public; one more secret to create, store, rotate and publish the public half of, and verification differs from the keyless path the plan expects.
3. **Push with BuildKit's SBOM and provenance now; attest and sign keyless only while the repository is public:** nothing leaves GitHub while it is private, no new secret, and the workflow needs no change on going public; M2's "signed image" waits until then.

## Decision
Option 3, as the safe default until the Owner decides.
- `publish.yml` accepts only `vX.Y.Z` tags (the whole value must match, so a multi-line input can't add a tag rule), checks out that tag, and builds with Buildx. It pushes `ghcr.io/<owner>/estimator` tagged `X.Y.Z`, `X.Y` and `sha-<short>` (`docker/metadata-action` with `context: git`, so the commit comes from the tag, not from the event), never `latest`. BuildKit attaches an SPDX SBOM and `mode=max` provenance to the image in the registry.
- A run by hand (`workflow_dispatch`) rebuilds one release tag: it pushes `X.Y.Z` and `sha-<short>` again, as a **new digest** (anything pinned or signed by the old digest no longer matches those tags), and never moves `X.Y`, so republishing an older release can't move `X.Y` back. Use it to retry a release whose publish failed.
- The build-provenance attestation, the cosign install and the keyless `cosign sign` run only when `github.event.repository.visibility == 'public'`. A missing value counts as private.
- The job asks for `contents: read`, `packages: write`, `id-token: write` and `attestations: write` (plan §8.4); the calling job in `release-please.yml` grants exactly those, and no other job has them.
- Actions, each pinned by full commit SHA: `docker/setup-buildx-action` v4.4.1, `docker/login-action` v4.8.0, `docker/metadata-action` v6.2.0, `docker/build-push-action` v7.4.0, `actions/attest-build-provenance` v4.2.2, `sigstore/cosign-installer` v4.1.4 with cosign v3.1.5.

## Consequences
- Easier: a release publishes an image with no manual step and no new secret, and nothing about the repository becomes public.
- Harder: while private, images are not signed. M2's Definition of Done ("publishes a signed image with provenance") is met only in part: BuildKit's provenance is there, the signature is not. Deploy-time verification is a v1.x stretch goal anyway (plan §8.4).
- Owner actions (`docs/security.md` §1.5): allow the Docker, Sigstore and attestation actions; choose when signing starts (HANDOFF §3).
- How we would know this was wrong: a public release image without a signature, or a transparency-log entry for this repository while it is private.

## Evidence
- `action.yml` of each action, read at the pinned commit on 2026-12-12: `docker/build-push-action` takes `sbom`, `provenance`, `annotations` and returns `digest`; `actions/attest-build-provenance` takes `subject-name`, `subject-digest` and `push-to-registry`; `sigstore/cosign-installer` installs cosign v3.1.5 by default.
- `docker/metadata-action` v6.2.0's `src/context.ts`: `context: git` takes the ref and commit from the local checkout.
- `actionlint` 1.7.12 with shellcheck reports no problems. The workflow can't run here: it needs a release tag and GHCR. Watch the first release.
- Sigstore's public-log behaviour and GitHub's plan limits for private-repository attestations are from the agent's knowledge: **verify**.
