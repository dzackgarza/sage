# The Lean part of research-environment.Dockerfile alone, for the Lean repositories' CI.
# Both images run docker/provision-lean-packages.sh at the same MATHLIB_REVISION.
FROM debian:trixie AS base

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    ca-certificates curl file gawk git jq procps ripgrep \
 && rm -rf /var/lib/apt/lists/*

ENV UV_INSTALL_DIR=/usr/local/bin \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    UV_PYTHON_BIN_DIR=/usr/local/bin \
    UV_NO_MODIFY_PATH=1
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
 && uv python install --default 3.14 \
 && test "$(command -v python3)" = /usr/local/bin/python3 \
 && curl -LsSf https://just.systems/install.sh | bash -s -- --to /usr/local/bin

ENV ELAN_HOME=/opt/elan
ENV PATH=/opt/elan/bin:$PATH

FROM base AS lean
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --no-modify-path --default-toolchain none \
 && elan --version
COPY docker/provision-lean-packages.sh /usr/local/libexec/
ARG MATHLIB_REVISION
RUN git clone --quiet --depth 1 https://github.com/dzackgarza/lean-categories /repos/lean-categories \
 && MATHLIB_REVISION="${MATHLIB_REVISION}" \
    MATHLIB_PROJECT=/opt/mathlib \
    MATHLIB_RECORD=/opt/lean-image.json \
    MATHLIB_REPOSITORY=https://github.com/leanprover-community/mathlib4 \
    PYTHON=python3 \
    bash /usr/local/libexec/provision-lean-packages.sh /repos

FROM base
COPY --from=lean /opt/elan /opt/elan
COPY --from=lean /opt/mathlib /opt/mathlib
COPY --from=lean /opt/lean-image.json /opt/lean-image.json
COPY --from=lean /repos /repos
COPY docker/check-lean-environment.py /usr/local/libexec/
ARG MATHLIB_REVISION
RUN EXPECTED_MATHLIB_REVISION="${MATHLIB_REVISION}" \
    python3 /usr/local/libexec/check-lean-environment.py
