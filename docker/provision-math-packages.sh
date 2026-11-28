#!/usr/bin/env bash
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends \
    r-base \
    r-cran-forecast \
    r-cran-tidyverse \
    octave \
    coinor-cbc \
    coinor-clp

export SAGE_ROOT=/sage
export SAGE_LOCAL=/sage/.venv
export SAGE_INST_LOCAL=/sage/.venv
export SAGE_SHARE=/sage/.venv/share
export SAGE_BUILD_DIR=/tmp
export SAGE_SPKG_SCRIPTS=/tmp
export SAGE_DESTDIR=
export SAGE_SUDO=
export SAGE_SPKG_INSTALL_DOCS=no
export SAGE_FAT_BINARY=no
export MTXLIB=/sage/.venv/share/meataxe
export MAKE="make -j2"
export CONFIG_SHELL=/bin/bash

source /sage/build/bin/sage-dist-helpers

install_sage_package() {
    local name=$1
    local package_dir=/sage/build/pkgs/$name
    local version
    local tarball
    local upstream_url
    local source
    local archive
    local build_dir
    local source_dir

    version=$(cat "$package_dir/package-version.txt")
    tarball=$(sed -n 's/^tarball=//p' "$package_dir/checksums.ini")
    upstream_url=$(sed -n 's/^upstream_url=//p' "$package_dir/checksums.ini")
    if [[ -n "$upstream_url" ]]; then
        source=${upstream_url//VERSION/$version}
    else
        source=${tarball//VERSION/$version}
    fi
    archive=/tmp/${tarball//VERSION/$version}
    (
        cd "$package_dir"
        /sage/build/bin/sage-download-file --allow-upstream "$source" "$archive"
    )
    build_dir=$(mktemp -d)
    source_dir="$build_dir/src"
    mkdir -p "$source_dir"
    tar -xf "$archive" -C "$source_dir" --strip-components=1
    export PKG_NAME=$name
    (
        cd "$build_dir"
        source "$package_dir/spkg-install.in"
    )
    rm -rf "$build_dir" "$archive"
}

for package in sirocco mcqd tdlib meataxe libsemigroups lrcalc nauty gap3; do
    install_sage_package "$package"
done

for package in kbmag caratinterface; do
    (
        cd "/sage/.venv/lib/gap/pkg/$package"
        ./configure /sage/.venv/lib/gap
        make -j2
    )
done

mkdir -p /opt
curl -fsSL https://packages.gurobi.com/13.0/gurobi13.0.3_linux64.tar.gz | tar -xz -C /opt
ln -sf /opt/gurobi1303/linux64/bin/gurobi_cl /usr/local/bin/gurobi_cl

ldconfig

dpkg-query -W \
    r-base \
    r-cran-forecast \
    r-cran-tidyverse \
    octave \
    coinor-cbc \
    coinor-clp
