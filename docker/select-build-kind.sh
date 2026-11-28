#!/usr/bin/env bash
set -euo pipefail

base_image="${BASE_IMAGE:?BASE_IMAGE is required}"
mathlib_revision="$(git ls-remote https://github.com/leanprover-community/mathlib4 refs/heads/master | awk 'NR == 1 { print $1 }')"
source_dir="${SOURCE:?SOURCE is required}"
output="${GITHUB_OUTPUT:?GITHUB_OUTPUT is required}"

select_full() {
    printf 'full build: %s\n' "$1"
    printf 'kind=full\n' >> "${output}"
    exit 0
}

if [ "${IS_SPINOR:?IS_SPINOR is required}" = "true" ]; then
    select_full "an isolated spinor image is built from scratch"
fi

label() {
    docker buildx imagetools inspect "${base_image}" \
        --format "{{ index .Image.Config.Labels \"$1\" }}"
}

is_revision() {
    case "$1" in
        '' | *[!0-9a-f]*) return 1 ;;
    esac
    [ "${#1}" -eq 40 ]
}

if ! is_revision "${mathlib_revision}"; then
    printf 'mathlib4 master did not report a revision: %s\n' "${mathlib_revision}" >&2
    exit 1
fi

base_mathlib="$(label dev.dzackgarza.mathlib.revision)"
if ! is_revision "${base_mathlib}"; then
    select_full "the base image records no Mathlib revision, so there is none to keep"
fi
if [ "${base_mathlib}" != "${mathlib_revision}" ]; then
    select_full "the Mathlib head moved from ${base_mathlib} to ${mathlib_revision}"
fi
printf 'the base image carries mathlib %s, the head this build resolved\n' "${base_mathlib}"

base_zstd=0
for manifest in $(docker buildx imagetools inspect --raw "${base_image}" \
    | grep -o 'sha256:[0-9a-f]\{64\}'); do
    if docker buildx imagetools inspect --raw "${base_image}@${manifest}" \
        | grep -q 'tar+zstd'; then
        base_zstd=1
        break
    fi
done
if [ "${base_zstd}" = 0 ]; then
    select_full "the base image carries no zstd layer, so an increment would leave its build layer gzip"
fi
printf 'the base image carries zstd layers\n'

base_revision="$(label org.opencontainers.image.revision)"
if ! is_revision "${base_revision}"; then
    printf 'the base image records no source revision; building from what it carries\n' >&2
    echo "kind=incremental" >> "${output}"
    exit 0
fi

git -C "${source_dir}" fetch --depth 1 origin "${base_revision}"
git -C "${source_dir}" rev-parse --verify --quiet "${base_revision}^{commit}" > /dev/null
changes="$(git -C "${source_dir}" diff --name-status "${base_revision}" HEAD)"
printf 'changes since the base image (%s):\n%s\n' "${base_revision}" "${changes}"
if grep -qE '^D|docker/research-environment\.Dockerfile$' <<< "${changes}"; then
    select_full "the change deletes a file or touches the system layers"
fi

printf 'incremental build: the source change is laid over %s\n' "${base_revision}"
printf 'kind=incremental\n' >> "${output}"
