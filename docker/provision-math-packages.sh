#!/usr/bin/env bash
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends \
    r-base \
    r-cran-forecast \
    r-cran-tidyverse \
    octave \
    coinor-cbc \
    coinor-clp \
    libeigen3-dev \
    libboost-serialization-dev \
    autotools-dev \
    autoconf \
    automake \
    bison \
    flex \
    libtool \
    mpsolve \
    libmps-dev \
    zstd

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
export CC=gcc
export CXX=g++
export FC=gfortran
export CFLAGS=
export CXXFLAGS=
export FCFLAGS=
export F77FLAGS=
export SAGE_FAT_BINARY=yes

install -d "$SAGE_ROOT/config"
install -m 755 /usr/share/misc/config.guess /usr/share/misc/config.sub "$SAGE_ROOT/config/"

source /sage/build/bin/sage-dist-helpers

install_sage_package() {
    local name=$1
    local package_dir=/sage/build/pkgs/$name
    local tarball
    local source
    local archive
    local build_dir
    local source_dir

    tarball=$(PYTHONPATH=/sage/build python3 -c 'import sys; from sage_bootstrap.package import Package; print(Package(sys.argv[1]).tarball_filename)' "$name")
    if [[ "$name" == mcqd ]]; then
        source=https://repo.msys2.org/mingw/sources/mingw-w64-mcqd-1.0.0-1.src.tar.zst
    else
        source=$tarball
    fi
    archive=/tmp/$tarball
    printf 'Fetching %s from %s\n' "$name" "$source"
    (
        cd "$package_dir"
        /sage/build/bin/sage-download-file --allow-upstream "$source" "$archive"
    )
    if [[ "$name" == mcqd ]]; then
        printf '%s  %s\n' 6300a77f32961a816fd9271af4a3c6a022e9e2d7c2d9c58a43c2173c69bf7f99 "$archive" | sha256sum --check
    fi
    build_dir=$(mktemp -d)
    source_dir="$build_dir/src"
    mkdir -p "$source_dir"
    tar -xf "$archive" -C "$source_dir" --strip-components=1
    if [[ "$name" == mcqd ]]; then
        tar -xf "$source_dir/mcqd-v1.0.0.tar.gz" -C "$source_dir" --strip-components=1
    fi
    (
        cd "$source_dir"
        /sage/build/bin/sage-apply-patches "$package_dir/patches"
    )
    export PKG_NAME=$name
    if [[ "$name" == mcqd ]]; then
        (
            cd "$source_dir"
            g++ -std=c++17 -fPIC -shared mcqd.cpp -o libmcqd.so
            cp mcqd.h /sage/.venv/include/
            cp libmcqd.so /sage/.venv/lib/
        )
    else
        (
            cd "$build_dir"
            cp "$package_dir/package-version.txt" .
            source "$package_dir/spkg-install.in"
        )
    fi
    rm -rf "$build_dir" "$archive"
}

for package in sirocco mcqd tdlib meataxe libsemigroups lrcalc nauty gap3; do
    install_sage_package "$package"
done

export GMP_INCDIR=/usr/include
export BOOST_INCDIR=/usr/include
export EIGEN_PATH=/usr/include/eigen3
export GMP_CXX_LINK="-lgmpxx -lgmp"
export BOOST_LINK=-lboost_serialization
export NAUTY_INCLUDE=-I/sage/.venv/include/nauty
export NAUTY_LINK=/sage/.venv/lib/libnauty.a
for source_dir in src_indefinite src_spectra; do
    make -C "/repos/polyhedral_common/$source_dir" -j2
    find "/repos/polyhedral_common/$source_dir" -maxdepth 1 -type f -executable -name 'INDEF_*' -exec cp {} /usr/local/bin/ \;
done
cp /repos/polyhedral_common/src_spectra/ComputeChromaticLowerBounds /usr/local/bin/
for source_dir in src_indefinite src_spectra; do
    make -C "/repos/polyhedral_common/$source_dir" clean
done

for package in kbmag caratinterface; do
    (
        cd "/sage/.venv/lib/gap/pkg/$package"
        ./configure /sage/.venv/lib/gap
        make -j2
    )
done

fetch_commit() {
    local repository=$1
    local revision=$2
    local target=$3
    mkdir -p "$target"
    curl -fsSL "https://github.com/$repository/archive/$revision.tar.gz" | tar -xz -C "$target" --strip-components=1
}

fetch_commit MathieuDutSik/GAPpackages c642e8e8d5063ebade9b28edad9fbdee774b60ec /tmp/gap-packages
cp -a /tmp/gap-packages/gapcommon /sage/.venv/lib/gap/pkg/
rm -rf /tmp/gap-packages

fetch_commit taschini/crlibm eb3063791aa75bc9705b49283bf14250465220a7 /tmp/crlibm
(
    cd /tmp/crlibm
    [ -x configure ] || ./prepare
    ./configure --prefix=/usr/local CFLAGS='-O2 -fPIC -std=gnu17'
    make -j2
    make install
)
fetch_commit goualard-f/GAOL 0005fcf2aadc6a8131caf60aeec315712b8bbb1c /tmp/gaol
(
    cd /tmp/gaol
    [ -x configure ] || autoreconf -fi
    ./configure --prefix=/usr/local --with-mathlib=crlibm --with-mathlib-include=/usr/local/include --with-mathlib-lib=/usr/local/lib
    make -j2
    make install
)
rm -rf /tmp/crlibm /tmp/gaol

mkdir -p /opt
curl -fsSL https://packages.gurobi.com/13.0/gurobi13.0.3_linux64.tar.gz | tar -xz -C /opt
ln -sf /opt/gurobi1303/linux64/bin/gurobi_cl /usr/local/bin/gurobi_cl
printf '%s\n' /opt/gurobi1303/linux64/lib > /etc/ld.so.conf.d/gurobi.conf

ldconfig

dpkg-query -W \
    r-base \
    r-cran-forecast \
    r-cran-tidyverse \
    octave \
    coinor-cbc \
    coinor-clp \
    mpsolve \
    libmps-dev
