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
    autoconf \
    automake \
    autotools-dev \
    libtool \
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

source /sage/build/bin/sage-dist-helpers

mkdir -p /sage/config
cp /usr/share/misc/config.guess /usr/share/misc/config.sub /sage/config/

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
    if [[ "$name" == mcqd ]]; then
        source=https://repo.msys2.org/mingw/sources/mingw-w64-mcqd-1.0.0-1.src.tar.zst
    elif [[ "$name" == tdlib ]]; then
        source=https://codeberg.org/freetdi/treedec/archive/0.9.3.tar.gz
    elif [[ "$name" == nauty ]]; then
        source="https://pallini.di.uniroma1.it/nauty${version//./_}.tar.gz"
    elif [[ "$name" == gap3 ]]; then
        source=https://github.com/jmichel7/gap3-jm/archive/refs/heads/master.tar.gz
    elif [[ -n "$upstream_url" ]]; then
        source=${upstream_url//VERSION/$version}
    else
        source=${tarball//VERSION/$version}
    fi
    archive=/tmp/${tarball//VERSION/$version}
    printf 'Downloading %s from %s\n' "$name" "$source"
    curl -fsSL "$source" --output "$archive"
    build_dir=$(mktemp -d)
    cp "$package_dir/package-version.txt" "$build_dir/package-version.txt"
    source_dir="$build_dir/src"
    mkdir -p "$source_dir"
    tar -xf "$archive" -C "$source_dir" --strip-components=1
    if [[ "$name" == mcqd ]]; then
        tar -xf "$source_dir/mcqd-v1.0.0.tar.gz" -C "$source_dir" --strip-components=1
        cp "$package_dir/CMakeLists.txt" "$source_dir/CMakeLists.txt"
    fi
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
            if [[ "$name" == tdlib ]]; then
                (cd "$source_dir" && ./bootstrap)
            fi
            if [[ "$name" == meataxe ]]; then
                export CFLAGS=-fgnu89-inline
            fi
            if [[ "$name" == gap3 ]]; then
                make -C "$source_dir/src" -j2 linux
            fi
            source "$package_dir/spkg-install.in"
            if [[ "$name" == gap3 ]]; then
                sed -i "s|^GAP_DIR=.*|GAP_DIR=$INSTALL_DIR|" "$SAGE_LOCAL/bin/gap3"
            fi
            if [[ "$name" == nauty ]]; then
                cp "$source_dir"/*.h /sage/.venv/include/nauty/
            fi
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
    make -C "/repos/polyhedral_common/$source_dir" -j2 'CC=ccache g++ -std=c++17 -Wall -Wextra -O3 -g'
    find "/repos/polyhedral_common/$source_dir" -maxdepth 1 -type f -executable -name 'INDEF_*' -exec cp {} /usr/local/bin/ \;
done
cp /repos/polyhedral_common/src_spectra/ComputeChromaticLowerBounds /usr/local/bin/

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
printf '%s\n' /opt/gurobi1303/linux64/lib > /etc/ld.so.conf.d/gurobi.conf

ldconfig

dpkg-query -W \
    r-base \
    r-cran-forecast \
    r-cran-tidyverse \
    octave \
    coinor-cbc \
    coinor-clp
