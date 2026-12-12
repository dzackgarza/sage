#!/bin/bash
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends ripgrep zsh bubblewrap \
    libnetcdf-dev libnetcdf-c++4-dev libopenmpi-dev openmpi-bin libboost-mpi-dev

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"
curl -fsSLo crossref.tar.xz https://github.com/lierdakil/pandoc-crossref/releases/download/v0.3.26b/pandoc-crossref-Linux-X64.tar.xz
echo '4ba5c4b2e265a72f6f7eff490d7e4f17dbffd0e24be8fad45121b060f91aa8c9  crossref.tar.xz' | sha256sum -c -
tar -xJf crossref.tar.xz pandoc-crossref
install -m755 pandoc-crossref /usr/local/bin/

curl -fsSLo latexrun https://raw.githubusercontent.com/aclements/latexrun/38ff6ec2815654513c91f64bdf2a5760c85da26e/latexrun
for fix in 0001-biber-nocite-star 0002-fix-regex-syntaxwarnings; do
    curl -fsSLo "$fix.patch" "https://aur.archlinux.org/cgit/aur.git/plain/$fix.patch?h=latexrun-git&id=e4aeb55f4d0bcfdead44b9aee923ad5bb7400af7"
    patch latexrun "$fix.patch"
done
echo '0ab2a63e5f2197e70e0eb77abdb18179c924e4509fa35848128c954f0ccf35f5  latexrun' | sha256sum -c -
install -m755 latexrun /usr/local/bin/
