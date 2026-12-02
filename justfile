[private]
default:
    @just --list

[private]
research-environment-sync: research-environment-venv research-environment-sage research-environment-repositories research-environment-lean research-environment-math research-environment-pip-check

[private]
research-environment-venv:
    #!/usr/bin/env bash
    set -euo pipefail
    sage_root="{{justfile_directory()}}"
    sage_python_version="3.14"

    cd "${sage_root}"
    reinstall=()
    for wheel in python-flint pynormaliz; do
        vendored=".venv/lib/python${sage_python_version}/site-packages/${wheel//-/_}.libs"
        if [ -d "${vendored}" ]; then
            reinstall+=(--reinstall-package "${wheel}")
        fi
    done
    uv sync --python "${sage_python_version}" --frozen --inexact --no-install-project --group research-environment --group research-environment-tests "${reinstall[@]}"

[private]
research-environment-sage:
    #!/usr/bin/env bash
    set -euo pipefail
    sage_root="{{justfile_directory()}}"
    sage_environment="${sage_root}/.venv"
    sage_build_path="${sage_root}/builddir"

    cd "${sage_root}"
    export VIRTUAL_ENV="${sage_environment}"
    export PATH="${sage_environment}/bin:${PATH}"
    mkdir -p "${sage_build_path}"
    native_file="${sage_build_path}/meson-python-native-file.ini"
    native_file_content="$(printf "[binaries]\npython = '%s'" "${sage_environment}/bin/python")"
    if [ "$(cat "${native_file}" 2>/dev/null)" != "${native_file_content}" ]; then
        printf '%s\n' "${native_file_content}" > "${native_file}"
    fi
    setup_arguments=(
        -Dbuildtype=release -Db_ndebug=if-release -Db_vscrt=md --default-library=static
        "--native-file=${native_file}"
        --prefix "${sage_environment}" -Dpython.install_env=prefix
    )
    if [ ! -f "${sage_build_path}/meson-private/coredata.dat" ]; then
        meson setup "${sage_root}" "${sage_build_path}" "${setup_arguments[@]}"
    elif [ "$(meson introspect --buildoptions "${sage_build_path}" | python -c 'import json, sys; print(next(o["value"] for o in json.load(sys.stdin) if o["name"] == "prefix"))')" != "${sage_environment}" ]; then
        meson configure "${sage_build_path}" --prefix "${sage_environment}" -Dpython.install_env=prefix
    fi
    meson compile -C "${sage_build_path}"
    meson install -C "${sage_build_path}"

[private]
research-environment-repositories:
    #!/usr/bin/env bash
    set -euo pipefail
    sage_root="{{justfile_directory()}}"

    cd "${sage_root}"
    export SAGE_ROOT="${sage_root}"
    export REPOSITORIES_ROOT=/repos
    docker/install-research-repositories.sh

[private]
research-environment-lean:
    #!/usr/bin/env bash
    set -euo pipefail
    sage_root="{{justfile_directory()}}"

    cd "${sage_root}"
    export ELAN_HOME=/opt/elan
    export MATHLIB_PROJECT=/opt/mathlib
    export MATHLIB_RECORD=/opt/lean-image.json
    export MATHLIB_REPOSITORY=https://github.com/leanprover-community/mathlib4
    export PYTHON="${sage_root}/.venv/bin/python"
    "${sage_root}/docker/provision-lean-packages.sh" /repos

[private]
research-environment-math:
    bash docker/provision-math-packages.sh
    just research-environment-sage
    /sage/.venv/bin/python -m pytest docker/test_math_environment.py

[private]
research-environment-pip-check:
    #!/usr/bin/env bash
    set -euo pipefail
    sage_root="{{justfile_directory()}}"

    uv pip check --python "${sage_root}/.venv/bin/python"


[private]
test-commit:
    @just -f ~/ai-review-ci/justfiles/sage.just -d . test-commit

[private]
test-push:
    @just -f ~/ai-review-ci/justfiles/sage.just -d . test-push

[doc("Install or refresh the OpenMath OS worker tools.")]
[private]
setup-openmath-os:
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ ! -e "$HOME/ai/.git" ]]; then
        git clone --depth 1 --single-branch --branch main https://github.com/dzackgarza/ai.git "$HOME/ai"
    else
        git -C "$HOME/ai" pull --ff-only
    fi
    REPO="$HOME/ai" just -f "$HOME/ai/justfile" setup-openmath-os
