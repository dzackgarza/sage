#!/usr/bin/env bash
set -euo pipefail
sage_root="${SAGE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
repositories_root="${REPOSITORIES_ROOT:-/repos}"
sage_python="${sage_root}/.venv/bin/python"
sage_gap="${sage_root}/.venv/bin/gap"

locked="$("${sage_python}" - "${sage_root}/uv.lock" <<'EOF'
import sys
import tomllib
from urllib.parse import parse_qs, urlsplit

sources = {}
for package in tomllib.load(open(sys.argv[1], "rb"))["package"]:
    git = package.get("source", {}).get("git")
    if git is None:
        continue
    location, commit = git.split("#")
    parts = urlsplit(location)
    url = f"{parts.scheme}://{parts.netloc}{parts.path}".removesuffix(".git")
    subdirectory = parse_qs(parts.query).get("subdirectory", ["."])[0]
    sources.setdefault(url, [commit, []])[1].append(subdirectory)
for url, (commit, subdirectories) in sources.items():
    print(url, commit, *subdirectories)
EOF
)"

mkdir -p "${repositories_root}"
revisions="${sage_root}/.research-revisions"
: > "${revisions}"
editable=()
research_revisions="${RESEARCH_REVISIONS:-}"
resolved_of() {
    local pair
    for pair in ${research_revisions}; do
        case "${pair}" in
            "${1}="*) printf '%s\n' "${pair#*=}"; return 0 ;;
        esac
    done
    return 1
}
while read -r url; do
    case "${url}" in ''|'#'*) continue ;; esac
    name="${url##*/}"
    name="${name%.git}"
    checkout="${repositories_root}/${name}"
    if [ -d "${checkout}/.git" ]; then
        git -C "${checkout}" fetch --quiet origin
    else
        git clone --quiet --filter=blob:none "${url}" "${checkout}"
    fi
    branch="$(git -C "${checkout}" symbolic-ref --short refs/remotes/origin/HEAD)"
    branch="${branch#origin/}"
    commit="$(resolved_of "${name}")" || commit="origin/${branch}"
    if ! git -C "${checkout}" cat-file -e "${commit}^{commit}" 2>/dev/null; then
        git -C "${checkout}" fetch --quiet origin "${commit}"
    fi
    metadata_backup=$(mktemp -d)
    for file in lake-manifest.json lean-toolchain; do
        if git -C "${checkout}" status --porcelain -- "$file" | grep -q .; then
            mv "${checkout}/${file}" "${metadata_backup}/"
        fi
    done
    git -C "${checkout}" checkout --quiet -B "${branch}" "${commit}"
    for file in lake-manifest.json lean-toolchain; do
        if [ -f "${metadata_backup}/${file}" ]; then
            mv "${metadata_backup}/${file}" "${checkout}/${file}"
        fi
    done
    rmdir "${metadata_backup}"
    git -C "${checkout}" branch --quiet --set-upstream-to="origin/${branch}"
    lock_entry="$(awk -v url="${url}" '$1 == url' <<<"${locked}")"
    if [ -n "${lock_entry}" ]; then
        read -r _ _ subdirectories <<<"${lock_entry}"
        for subdirectory in ${subdirectories}; do
            editable+=(-e "${checkout}/${subdirectory}")
        done
        printf '%s %s\n' "${name}" "$(git -C "${checkout}" rev-parse HEAD)" >> "${revisions}"
    fi
done < "${sage_root}/docker/research-repositories.txt"

if [ -n "${research_revisions}" ]; then
    for pair in ${research_revisions}; do
        name="${pair%%=*}"
        expected="${pair#*=}"
        checkout="${repositories_root}/${name}"
        found="$(git -C "${checkout}" rev-parse HEAD 2>/dev/null || true)"
        if [ "${found}" != "${expected}" ]; then
            printf 'error: %s is at %s, not the %s this build resolved: the install did not check out the commit the workflow resolved\n' \
                "${checkout}" "${found:-no revision}" "${expected}" >&2
            exit 1
        fi
    done
fi

cd "${sage_root}"
uv pip install --python "${sage_python}" --no-deps "${editable[@]}"

expected="$("${sage_python}" - "${editable[@]}" <<'EOF'
import sys
import tomllib

names = []
for argument in sys.argv[1:]:
    if argument == "-e":
        continue
    with open(f"{argument}/pyproject.toml", "rb") as handle:
        names.append(tomllib.load(handle)["project"]["name"])
print("\n".join(sorted(names)))
EOF
)"
normalize() { tr '[:upper:]' '[:lower:]' | sed -e 's/[-_.]\{1,\}/-/g' | sort -u; }
expected="$(printf '%s\n' "${expected}" | normalize)"
installed="$(uv pip list --python "${sage_python}" --editable 2>/dev/null | awk 'NR>2 {print $1}' | normalize)"
missing="$(comm -23 <(printf '%s\n' "${expected}") <(printf '%s\n' "${installed}"))"
if [ -n "${missing}" ]; then
    printf 'FATAL: these were to be installed from their checkouts and are not editable: %s\n' \
        "$(printf '%s' "${missing}" | tr '\n' ' ')" >&2
    exit 1
fi
echo "editable from their checkouts: $(printf '%s' "${expected}" | tr '\n' ' ')"

just -f "${repositories_root}/sage-julia-bridge/justfile" julia-deps

categories_root="${repositories_root}/sage-categories"
mkdir -p "${categories_root}/.gap/pkg"
(cd "${categories_root}" && "${sage_gap}" -q -r \
    --packagedirs "${categories_root}/.gap/pkg" "${categories_root}/.gap-packages.g")
