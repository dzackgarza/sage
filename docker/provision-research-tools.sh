#!/bin/bash
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends ripgrep zsh bubblewrap \
    libnetcdf-dev libnetcdf-c++4-dev libopenmpi-dev openmpi-bin libboost-mpi-dev
