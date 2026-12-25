#!/bin/bash
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends \
    ghc cabal-install haskell-stack hlint ormolu universal-ctags \
    build-essential libgmp-dev libffi-dev libncurses-dev libtinfo-dev
export BOOTSTRAP_HASKELL_NONINTERACTIVE=1
export BOOTSTRAP_HASKELL_MINIMAL=1
export GHCUP_INSTALL_BASE_PREFIX=/opt
curl --proto '=https' --tlsv1.2 -fsSL https://get-ghcup.haskell.org | sh
/opt/.ghcup/bin/ghcup install ghc 9.6.7 --set
ln -sf /opt/.ghcup/bin/ghc /usr/local/bin/ghc
ln -sf /opt/.ghcup/bin/ghc-pkg /usr/local/bin/ghc-pkg
/opt/.ghcup/bin/ghcup install hls 2.12.0.0
/opt/.ghcup/bin/ghcup set hls 2.12.0.0
ln -sf /opt/.ghcup/bin/haskell-language-server-wrapper /usr/local/bin/haskell-language-server-wrapper
cabal update
cabal install ghcid-1.0.0 --installdir=/usr/local/bin --overwrite-policy=always
test "$(ghc --numeric-version)" = 9.6.7
test -f /opt/.ghcup/hls/2.12.0.0/bin/haskell-language-server-9.6.7
ghc -e '(1 + 1 :: Int)'
ghc-pkg field base import-dirs >/dev/null
stack --version
cabal --version
hlint --version
ormolu --version
haskell-language-server-wrapper --version
ghcid --version
ctags --version
apt-get install -y --no-install-recommends ripgrep zsh bubblewrap \
    libnetcdf-dev libnetcdf-c++4-dev libopenmpi-dev openmpi-bin libboost-mpi-dev
