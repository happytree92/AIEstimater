#!/bin/sh
# Generate a local digest-pinned stack from an exact release checkout.
set -eu
tag=$(git describe --tags --exact-match --match 'v[0-9]*' HEAD)
printf '%s\n' "$tag" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$'
image="ghcr.io/happytree92/estimator:${tag#v}"
manifest=$(docker buildx imagetools inspect "$image")
for arch in amd64 arm64; do
    printf '%s\n' "$manifest" | grep -Eq "Platform: +linux/$arch(/|$)"
done
digest=$(printf '%s\n' "$manifest" | awk '$1=="Digest:" {print $2; exit}')
printf '%s\n' "$digest" | grep -Eq '^sha256:[a-f0-9]{64}$'
if [ "${1:-}" = "--first-start" ]; then
    test -f .env.pilot
    git diff --quiet HEAD -- compose.first-start.yaml
    test "$(grep -Fc "image: $image@" compose.first-start.yaml)" = 2
    if grep -q '^PILOT_DIGEST=' .env.pilot; then
        grep -Fqx "PILOT_DIGEST=$digest" .env.pilot || {
            echo "Pinned image differs. Check the release before updating." >&2
            exit 1
        }
    else
        printf '\nPILOT_DIGEST=%s\n' "$digest" >> .env.pilot
    fi
    echo "Pinned $image@$digest"
    exit 0
fi
git diff --quiet HEAD -- compose.pilot.yaml
test "$(grep -c 'image: estimator:pilot$' compose.pilot.yaml)" = 2
sed -e '/^    build: \.$/d' -e "s|image: estimator:pilot|image: $image@$digest|" compose.pilot.yaml > compose.prebuilt.yaml
echo "Prepared compose.prebuilt.yaml for $image@$digest"
