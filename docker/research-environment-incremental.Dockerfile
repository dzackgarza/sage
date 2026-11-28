
ARG BASE_IMAGE
FROM ${BASE_IMAGE} AS environment

ENV JULIA_CPU_TARGET=generic
ENV PKG_CONFIG_PATH=/sage/.venv/lib/pkgconfig
ENV NORMALIZ_LOCAL_DIR=/sage/.venv

RUN --mount=type=bind,source=.,target=/tmp/sage-source \
    rsync --recursive --links --checksum \
        --exclude /builddir/ --exclude /.venv/ \
        /tmp/sage-source/ /sage/

ENV CCACHE_DIR=/ccache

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

ARG MATHLIB_REVISION=
RUN --mount=type=cache,target=/ccache \
    echo "mathlib head for this build: ${MATHLIB_REVISION:-read by the provisioning script}" \
 && just research-environment-venv
RUN --mount=type=cache,target=/ccache \
    just research-environment-sage && ccache --show-stats
ARG RESEARCH_REVISIONS=
RUN --mount=type=cache,target=/ccache just research-environment-repositories
RUN --mount=type=cache,target=/ccache \
    --mount=type=cache,target=/root/.cache/mathlib \
    set -eu; \
    if [ -z "$MATHLIB_REVISION" ]; then \
        MATHLIB_REVISION="$(python3 -c 'import json; print(json.load(open("/opt/lean-image.json"))["revision"])')"; \
    fi; \
    export MATHLIB_REVISION; \
    trap 'rm -rf /root/.cache/mathlib' EXIT; \
    just research-environment-lean
RUN --mount=type=cache,target=/ccache just research-environment-math
RUN --mount=type=cache,target=/ccache \
    just research-environment-pip-check && ccache --show-stats

FROM scratch AS lock
COPY --from=environment /sage/uv.lock /uv.lock

FROM environment

ENV PATH=/sage/.venv/bin:$PATH

RUN "$SAGE_BIN" docker/research-environment-check.py
