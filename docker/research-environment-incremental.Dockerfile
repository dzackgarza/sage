
FROM ghcr.io/dzackgarza/sage:develop AS environment

ENV JULIA_CPU_TARGET=generic
ENV PKG_CONFIG_PATH=/sage/.venv/lib/pkgconfig
ENV NORMALIZ_LOCAL_DIR=/sage/.venv

COPY build /sage/build
COPY .upstream.d /sage/.upstream.d
COPY pyproject.toml uv.lock justfile /sage/

ENV CCACHE_DIR=/ccache
ENV UV_LINK_MODE=copy

RUN set -eu; \
    version=1.12.7; \
    sha256=4e7e9e776634d24835250de67cde39b0d4af15bc432eb20697e6be6c28ea69e8; \
    if [ "$(/opt/julia/bin/julia --version 2>/dev/null)" = "julia version $version" ] && [ -f /opt/julia/lib/julia/sys.so ]; then \
        echo "julia $version already present with its sysimage"; \
    else \
        curl -fsSL -o /tmp/julia.tar.gz "https://julialang-s3.julialang.org/bin/linux/x64/1.12/julia-${version}-linux-x86_64.tar.gz"; \
        echo "$sha256  /tmp/julia.tar.gz" | sha256sum -c -; \
        rm -rf /opt/julia; mkdir /opt/julia; \
        tar -xzf /tmp/julia.tar.gz -C /opt/julia --strip-components=1; \
        rm -f /tmp/julia.tar.gz; \
        test -f /opt/julia/lib/julia/sys.so; \
        echo "installed $(/opt/julia/bin/julia --version) with its sysimage"; \
    fi
RUN purged="$(dpkg-query -W -f='${Package} ${Status}\n' 'gap*' 'libgap*' 2>/dev/null \
        | awk '$2 == "install" && $3 == "ok" && $4 == "installed" {print $1}')" \
 && if [ -n "$purged" ]; then \
        printf 'purging the distribution GAP: %s\n' "$purged"; \
        apt-get purge -y $purged; \
    fi \
 && rm -rf /usr/bin/gap /usr/lib/gap /usr/share/gap \
        /usr/lib/x86_64-linux-gnu/libgap.so.9 \
        /usr/lib/x86_64-linux-gnu/libgap.so \
        /usr/lib/x86_64-linux-gnu/pkgconfig/libgap.pc \
 && for path in /usr/lib/gap /usr/share/gap \
        /usr/lib/x86_64-linux-gnu/libgap.so.9; do \
        if [ -e "$path" ]; then \
            echo "FATAL: $path survived the distribution-GAP removal" >&2; exit 1; \
        fi; \
    done
COPY --chmod=0755 docker/gap-launcher.sh /usr/local/bin/gap
COPY --chmod=0755 docker/gap-launcher.sh /usr/bin/gap

RUN --mount=type=cache,target=/ccache --mount=type=cache,target=/root/.cache/uv \
    echo "mathlib head is resolved during Lean provisioning" \
 && just research-environment-venv
COPY meson.build meson.options conftest.py configure.ac VERSION.txt tox.ini /sage/
COPY src /sage/src
COPY subprojects /sage/subprojects
COPY tools /sage/tools
RUN --mount=type=cache,target=/ccache \
    just research-environment-sage && ccache --show-stats
COPY docker/install-research-repositories.sh /sage/docker/
COPY docker/research-repositories.txt /sage/docker/
RUN --mount=type=cache,target=/ccache --mount=type=cache,target=/root/.cache/uv \
    just research-environment-repositories
COPY docker/provision-lean-packages.sh /sage/docker/
ARG MATHLIB_REVISION
RUN --mount=type=cache,target=/ccache MATHLIB_REVISION="${MATHLIB_REVISION}" \
    just research-environment-lean \
 && rm -rf /root/.cache/mathlib
COPY docker/provision-math-packages.sh /sage/docker/
RUN --mount=type=cache,target=/ccache bash docker/provision-math-packages.sh
RUN --mount=type=cache,target=/ccache just research-environment-sage enabled
COPY docker/test_math_environment.py /sage/docker/
RUN /sage/.venv/bin/python -m pytest docker/test_math_environment.py
RUN --mount=type=cache,target=/ccache \
    just research-environment-pip-check && ccache --show-stats

RUN --mount=type=bind,source=.,target=/tmp/sage-source \
    rsync --recursive --links --checksum \
        --exclude /builddir/ --exclude /.venv/ \
        /tmp/sage-source/ /sage/

FROM scratch AS lock
COPY --from=environment /sage/uv.lock /uv.lock

FROM environment

ENV PATH=/sage/.venv/bin:$PATH

COPY docker/provision-research-tools.sh /usr/local/libexec/
RUN --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    bash /usr/local/libexec/provision-research-tools.sh

RUN "$SAGE_BIN" docker/research-environment-check.py
