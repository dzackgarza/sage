# TeX, pandoc and the command-line tools of a document build. The Sage image below is
# built on this stage, and the documents image is this stage with pandoc-config added,
# so a document tool has one definition. docker/SAGE-ENVIRONMENT.md, "The documents
# image", says which checks use it.
FROM debian:trixie AS document-tools

ENV DEBIAN_FRONTEND=noninteractive

RUN printf '%s\n' \
      'path-exclude=/usr/share/doc/*' \
      'path-include=/usr/share/doc/*/copyright' \
      'path-exclude=/usr/share/man/*' \
      'path-exclude=/usr/share/info/*' \
      'path-exclude=/usr/share/texmf/doc/*' \
      'path-exclude=/usr/share/texlive/texmf-dist/doc/*' \
      > /etc/dpkg/dpkg.cfg.d/01-nodoc

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git \
 && rm -rf /var/lib/apt/lists/*

# Every later download repeats after a temporary failure of its server: one HTTP 503
# otherwise ends a build that takes more than an hour.
RUN printf 'retry = 8\nconnect-timeout = 30\n' > /root/.curlrc

ENV UV_INSTALL_DIR=/usr/local/bin \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    UV_PYTHON_BIN_DIR=/usr/local/bin \
    UV_NO_MODIFY_PATH=1
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
 && uv python install --default 3.14 \
 && test "$(command -v python3)" = /usr/local/bin/python3 \
 && curl -LsSf https://just.systems/install.sh | bash -s -- --to /usr/local/bin

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    texlive-luatex texlive-latex-extra texlive-pictures texlive-science \
    texlive-fonts-recommended texlive-fonts-extra texlive-fonts-extra-links lmodern cm-super \
    texlive-bibtex-extra biber latexmk texlive-extra-utils context \
    pdf2svg poppler-utils librsvg2-bin graphviz trash-cli parallel \
    make patch unzip xz-utils \
 && rm -rf /var/lib/apt/lists/*

RUN set -eu; \
    sha256=586c380a4ab18638ce6e8a0e865b6a0b450fa2317b45cadf3e682867e9e433cf; \
    curl -fsSL --output /tmp/luahyperbolic.zip \
        "https://ftp.gwdg.de/pub/ctan/macros/luatex/latex/luahyperbolic.zip"; \
    echo "$sha256  /tmp/luahyperbolic.zip" | sha256sum -c -; \
    mkdir -p /usr/local/share/texmf/tex/lualatex; \
    unzip -q /tmp/luahyperbolic.zip -d /usr/local/share/texmf/tex/lualatex; \
    rm -f /tmp/luahyperbolic.zip; \
    mktexlsr /usr/local/share/texmf; \
    kpsewhich luahyperbolic.sty

RUN set -eu; \
    version=3.14; \
    sha256=dedb81f20345b76d7168ba551d90abceb707977fece789a79874094fe3833915; \
    curl -fsSL -o /tmp/pandoc.deb \
        "https://github.com/jgm/pandoc/releases/download/${version}/pandoc-${version}-1-amd64.deb"; \
    echo "$sha256  /tmp/pandoc.deb" | sha256sum -c -; \
    apt-get update; \
    apt-get install -y /tmp/pandoc.deb; \
    rm -f /tmp/pandoc.deb; \
    rm -rf /var/lib/apt/lists/*; \
    test "$(command -v pandoc)" = /usr/bin/pandoc; \
    test "$(pandoc --version | head -n 1)" = "pandoc ${version}"

RUN set -eu; \
    cd /tmp; \
    curl -fsSLo crossref.tar.xz \
        https://github.com/lierdakil/pandoc-crossref/releases/download/v0.3.26b/pandoc-crossref-Linux-X64.tar.xz; \
    echo '4ba5c4b2e265a72f6f7eff490d7e4f17dbffd0e24be8fad45121b060f91aa8c9  crossref.tar.xz' | sha256sum -c -; \
    tar -xJf crossref.tar.xz pandoc-crossref; \
    install -m755 pandoc-crossref /usr/local/bin/; \
    rm crossref.tar.xz pandoc-crossref

RUN set -eu; \
    cd /tmp; \
    curl -fsSLo latexrun https://raw.githubusercontent.com/aclements/latexrun/38ff6ec2815654513c91f64bdf2a5760c85da26e/latexrun; \
    for fix in 0001-biber-nocite-star 0002-fix-regex-syntaxwarnings; do \
        curl -fsSLo "$fix.patch" "https://aur.archlinux.org/cgit/aur.git/plain/$fix.patch?h=latexrun-git&id=e4aeb55f4d0bcfdead44b9aee923ad5bb7400af7"; \
        patch latexrun "$fix.patch"; \
    done; \
    echo '0ab2a63e5f2197e70e0eb77abdb18179c924e4509fa35848128c954f0ccf35f5  latexrun' | sha256sum -c -; \
    install -m755 latexrun /usr/local/bin/; \
    rm latexrun 0001-biber-nocite-star.patch 0002-fix-regex-syntaxwarnings.patch

FROM document-tools AS documents

# BuildKit resolves the head of the branch at each build; .git records which it was.
ADD --keep-git-dir=true https://github.com/dzackgarza/pandoc-config.git#main /repos/pandoc-config
ENV PANDOC_DIR=/repos/pandoc-config
RUN ln -s /repos/pandoc-config /root/.pandoc
COPY docker/documents-environment-check.py /usr/local/libexec/
RUN python3 /usr/local/libexec/documents-environment-check.py

FROM document-tools AS base

ENV GIT_CEILING_DIRECTORIES=/sage/subprojects

COPY build /sage/build
COPY .upstream.d /sage/.upstream.d
COPY pyproject.toml configure.ac /sage/
WORKDIR /sage

RUN set -eu; \
    packages="$(build/bin/sage-get-system-packages debian $(build/bin/sage-package list :standard:) \
        | tr ' ' '\n' | grep -vxE 'libbrial-dev|libbrial-groebner-dev|gap|libgap.*|gap-.*' | tr '\n' ' ')"; \
    if [ -z "$packages" ]; then \
        echo "FATAL: Sage's package metadata produced no Debian packages" >&2; exit 1; \
    fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends $packages; \
    rm -rf /var/lib/apt/lists/*; \
    if ! command -v gcc >/dev/null; then \
        echo "FATAL: no C compiler after installing Sage's prerequisites" >&2; exit 1; \
    fi

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    libbliss-dev libhomfly-dev librw-dev \
    macaulay2 \
    4ti2 latte-int lrslib topcom msolve normaliz-bin libnormaliz-dev \
    polymake libpolymake-dev libgiac-dev xcas fricas kissat cliquer \
    sagemath-database-elliptic-curves sagemath-database-graphs sagemath-database-polytopes \
    pari-galdata pari-elldata pari-seadata pari-galpol \
    dvipng imagemagick \
    cmake libpcre2-dev cargo rustc ccache rsync binutils-gold \
 && rm -rf /var/lib/apt/lists/*

RUN apt-get update \
 && apt-get install -y texlive-full inkscape nodejs \
    libwebkit2gtk-4.1-0 xvfb xauth xdotool strace dbus libglib2.0-bin \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*

RUN set -eu; \
    version=1.11.9; \
    sha256=64078d1623d9ab89da766591f3410a0756f3737a37efb0897c7e84b863bf092a; \
    curl -fsSL -o /tmp/quarto.deb \
        "https://github.com/quarto-dev/quarto-cli/releases/download/v${version}/quarto-${version}-linux-amd64.deb"; \
    echo "$sha256  /tmp/quarto.deb" | sha256sum -c -; \
    apt-get update; \
    apt-get install -y /tmp/quarto.deb; \
    rm -f /tmp/quarto.deb; \
    rm -rf /var/lib/apt/lists/*; \
    test -x /usr/local/bin/quarto; \
    echo "quarto $(quarto --version)"; \
    test "$(quarto --version)" = "${version}"; \
    test "$(command -v pandoc)" = /usr/bin/pandoc

RUN uv venv /sage/.venv --python 3.14

ENV PKG_CONFIG_PATH=/sage/.venv/lib/pkgconfig

ENV NORMALIZ_LOCAL_DIR=/sage/.venv

RUN set -eu; \
    SAGE_LOCAL=/sage/.venv; \
    version="$(cat build/pkgs/gap/package-version.txt)"; \
    sha256="$(sed -n 's/^sha256=//p' build/pkgs/gap/checksums.ini)"; \
    curl -fsSL -o /tmp/gap.tar.gz "https://github.com/gap-system/gap/releases/download/v${version}/gap-${version}.tar.gz"; \
    echo "${sha256}  /tmp/gap.tar.gz" | sha256sum -c -; \
    mkdir /tmp/gap; tar -xzf /tmp/gap.tar.gz -C /tmp/gap --strip-components=1; \
    cd /tmp/gap; \
    ./configure --prefix="$SAGE_LOCAL"; \
    make -j"$(nproc)"; \
    make install; \
    test -x "$SAGE_LOCAL/bin/gap" && test -f "$SAGE_LOCAL/lib/gap/sysinfo.gap"; \
    GAP_ROOT_PKG="$SAGE_LOCAL/lib/gap/pkg"; \
    mkdir -p "$GAP_ROOT_PKG"; \
    cp -a /tmp/gap/pkg/. "$GAP_ROOT_PKG/"; \
    echo "installed $(ls "$GAP_ROOT_PKG" | wc -l) GAP packages"; \
    compiled_old="cohomolo crypting grape orb datastructures"; \
    compiled_new="nq io digraphs"; \
    for pkg in $compiled_old; do \
        echo "building GAP package $pkg"; \
        cd "$GAP_ROOT_PKG/$pkg" && ./configure "$SAGE_LOCAL/lib/gap" && make -j"$(nproc)" && cd /; \
    done; \
    echo "building GAP package guava"; \
    export CFLAGS="-std=gnu17 -Wno-implicit-function-declaration ${CFLAGS:-}"; \
    cd "$GAP_ROOT_PKG/guava" && ./configure "$SAGE_LOCAL/lib/gap" && make -j"$(nproc)" && cd /; \
    for pkg in $compiled_new; do \
        echo "building GAP package $pkg"; \
        cd "$GAP_ROOT_PKG/$pkg" && ./configure --with-gaproot="$SAGE_LOCAL/lib/gap" && make -j"$(nproc)" && cd /; \
    done; \
    cd /; rm -rf /tmp/gap /tmp/gap.tar.gz; \
    printf '%s\n' "$SAGE_LOCAL/lib" > /etc/ld.so.conf.d/sage-local.conf; \
    ldconfig; \
    "$SAGE_LOCAL/bin/gap" -q --nointeract -c 'for n in ["atlasrep", "design", "grape", "guava", "hap", "polenta", "polycyclic", "sonata", "io", "alnuth", "orb", "forms", "genss", "recog"] do if LoadPackage(n) <> true then Print("FATAL: GAP package ", n, " does not load\n"); QUIT_GAP(1); fi; od;'

COPY --chmod=0755 docker/gap-launcher.sh /usr/local/bin/gap
COPY --chmod=0755 docker/gap-launcher.sh /usr/bin/gap

RUN set -eu; \
    for prefix in 4ti2- latte- topcom-; do \
        for program in /usr/bin/"$prefix"*; do \
            name="${program#/usr/bin/$prefix}"; \
            if [ "$prefix$name" = latte-minimize ]; then continue; fi; \
            ln -s "$program" /usr/local/bin/"$name"; \
        done; \
    done; \
    command -v hilbert count points2allfinetriangs

RUN set -eu; \
    version="$(cat build/pkgs/libbraiding/package-version.txt)"; \
    sha256="$(sed -n 's/^sha256=//p' build/pkgs/libbraiding/checksums.ini)"; \
    curl -fsSL -o /tmp/libbraiding.tar.gz "https://github.com/miguelmarco/libbraiding/releases/download/$version/libbraiding-$version.tar.gz"; \
    echo "$sha256  /tmp/libbraiding.tar.gz" | sha256sum -c -; \
    mkdir /tmp/libbraiding; tar -xzf /tmp/libbraiding.tar.gz -C /tmp/libbraiding --strip-components=1; \
    cd /tmp/libbraiding; ./configure --prefix=/usr/local; make -j"$(nproc)"; make install; ldconfig; \
    rm -rf /tmp/libbraiding /tmp/libbraiding.tar.gz; \
    pkg-config --atleast-version=1.3.1 libbraiding

RUN set -eu; \
    curl -fsSL -o /tmp/pcre.tar.bz2 https://sourceforge.net/projects/pcre/files/pcre/8.45/pcre-8.45.tar.bz2/download; \
    echo "4dae6fdcd2bb0bb6c37b5f97c33c2be954da743985369cddac3546e3218bffb8  /tmp/pcre.tar.bz2" | sha256sum -c -; \
    mkdir /tmp/pcre; tar -xjf /tmp/pcre.tar.bz2 -C /tmp/pcre --strip-components=1; \
    cd /tmp/pcre; ./configure --prefix=/opt/pcre --disable-shared --enable-utf --enable-unicode-properties; \
    make -j"$(nproc)"; make install; \
    git clone https://github.com/rgugliel/CoxIter /tmp/coxiter; \
    git -C /tmp/coxiter -c advice.detachedHead=false checkout b800be48d8240fbabd2d1c9542e61054584ad7fe; \
    cmake -S /tmp/coxiter -B /tmp/coxiter/build -DCMAKE_PREFIX_PATH=/opt/pcre -DCMAKE_CXX_FLAGS=-I/opt/pcre/include -DCMAKE_INSTALL_PREFIX=/usr/local; \
    cmake --build /tmp/coxiter/build -j"$(nproc)"; \
    cmake --install /tmp/coxiter/build; \
    rm -rf /tmp/pcre /tmp/pcre.tar.bz2 /tmp/coxiter; \
    command -v coxiter

RUN set -eu; \
    SAGE_LOCAL=/sage/.venv; \
    version="$(cat build/pkgs/normaliz/package-version.txt)"; \
    sha256="$(sed -n 's/^sha256=//p' build/pkgs/normaliz/checksums.ini)"; \
    curl -fsSL -o /tmp/normaliz.tar.gz "https://github.com/Normaliz/Normaliz/releases/download/v${version}/normaliz-${version}.tar.gz"; \
    echo "${sha256}  /tmp/normaliz.tar.gz" | sha256sum -c -; \
    mkdir /tmp/normaliz; tar -xzf /tmp/normaliz.tar.gz -C /tmp/normaliz --strip-components=1; \
    cd /tmp/normaliz; \
    export ac_cv_lib_flint_fmpz_poly_set_coeff_mpz=yes; \
    ./configure --prefix="$SAGE_LOCAL" --with-flint --with-e-antic --with-nauty; \
    make -j"$(nproc)"; \
    make install; \
    test -f "$SAGE_LOCAL/lib/libnormaliz.so" && test -f "$SAGE_LOCAL/include/libnormaliz/cone.h"; \
    test -x "$SAGE_LOCAL/bin/normaliz" && "$SAGE_LOCAL/bin/normaliz" -v | head -1; \
    cd /; rm -rf /tmp/normaliz /tmp/normaliz.tar.gz

RUN set -eu; \
    SAGE_LOCAL=/sage/.venv; \
    sha256="02651d99c391007d384b3fadbc20abc6916b77036f9e496c99e9ce8688ca4b53"; \
    curl -fsSL --connect-timeout 30 --retry 8 --retry-all-errors -o /tmp/pari.tar.gz "https://github.com/passagemath/passagemath/releases/download/passagemath-10.8.6/pari-2.17.4.tar.gz"; \
    echo "${sha256}  /tmp/pari.tar.gz" | sha256sum -c -; \
    mkdir /tmp/pari; tar -xzf /tmp/pari.tar.gz -C /tmp/pari --strip-components=1; \
    cd /tmp/pari; \
    export LANG=C; \
    bash ./Configure --prefix="$SAGE_LOCAL" --mt=pthread --kernel=gmp --graphic=none; \
    make -j"$(nproc)" gp; \
    make install -j1; \
    ldconfig; \
    test -f "$SAGE_LOCAL/lib/libpari-gmp-tls.so.9" && test -x "$SAGE_LOCAL/bin/gp"; \
    "$SAGE_LOCAL/bin/gp" --version | head -1; \
    test -f "$SAGE_LOCAL/include/pari/pari.h"; \
    cd /; rm -rf /tmp/pari /tmp/pari.tar.gz

FROM base AS ci-environment

RUN set -eu; \
    curl -LsSf -o /tmp/julia.tar.gz https://julialang-s3.julialang.org/bin/linux/x64/1.12/julia-1.12.7-linux-x86_64.tar.gz; \
    echo "4e7e9e776634d24835250de67cde39b0d4af15bc432eb20697e6be6c28ea69e8  /tmp/julia.tar.gz" | sha256sum -c -; \
    mkdir /opt/julia; \
    tar -xzf /tmp/julia.tar.gz -C /opt/julia --strip-components=1; \
    rm /tmp/julia.tar.gz; \
    test -x /opt/julia/bin/julia; \
    test -f /opt/julia/lib/julia/sys.so; \
    test "$(/opt/julia/bin/julia --startup-file=no -e 'print(Sys.BINDIR)')" = /opt/julia/bin; \
    echo "julia $(/opt/julia/bin/julia --version) with its sysimage at /opt/julia/lib/julia/sys.so"

COPY --chmod=0755 docker/julia-launcher.sh /usr/local/bin/julia

ENV JULIA_DEPOT_PATH=/opt/julia-depot: \
    JULIA_CPU_TARGET=generic \
    JULIA_BINDIR=/opt/julia/bin \
    PYTHON_JULIAPKG_EXE=/opt/julia/bin/julia

RUN set -eu; \
    julia --startup-file=no --color=no -e ' \
        using Pkg; \
        Pkg.add(["Oscar", "JSON"]); \
        Pkg.precompile(); \
        import JSON; \
        using Oscar; \
        println("JSON ", pkgversion(JSON), ", Oscar ", Oscar.VERSION_NUMBER, " loaded")'; \
    chmod -R a+rX /opt/julia-depot

ENV SAGE_BIN=/sage/.venv/bin/sage
ENV PATH=/sage/.venv/bin:$PATH

COPY pyproject.toml uv.lock justfile /sage/

ENV CCACHE_DIR=/ccache
ENV UV_LINK_MODE=copy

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
COPY docker/provision-math-packages.sh /sage/docker/
RUN --mount=type=cache,target=/ccache bash docker/provision-math-packages.sh
RUN output="$(find /repos/polyhedral_common/src_indefinite /repos/polyhedral_common/src_spectra -maxdepth 1 -type f -name '*.o' -print -quit)" && test -z "$output"
RUN --mount=type=cache,target=/ccache just research-environment-sage enabled
COPY docker/test_math_environment.py /sage/docker/
RUN /sage/.venv/bin/python -m pytest docker/test_math_environment.py
RUN --mount=type=cache,target=/ccache \
    just research-environment-pip-check && ccache --show-stats

RUN set -eu; \
    jl="$(command -v julia)"; \
    HOME=/root /sage/.venv/bin/python -c 'import juliapkg; juliapkg.resolve()'; \
    chmod -R a+rX /opt/julia-depot; \
    echo "depot resolved at build time against $("$jl" --version)"

FROM ci-environment AS ci

COPY . /sage

FROM ci-environment AS environment

ENV ELAN_HOME=/opt/elan
ENV PATH=/opt/elan/bin:$PATH
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --no-modify-path --default-toolchain none \
 && elan --version

COPY docker/provision-lean-packages.sh /sage/docker/
ARG MATHLIB_REVISION
RUN --mount=type=cache,target=/ccache MATHLIB_REVISION="${MATHLIB_REVISION}" \
    just research-environment-lean \
 && rm -rf /root/.cache/mathlib

RUN set -eu; \
    touch /tmp/before-kernels; \
    JUPYTER_DATA_DIR=/sage/.venv/share/jupyter JUPYTER=/sage/.venv/bin/jupyter IJULIA_NODEFAULTKERNEL=1 \
    julia --startup-file=no --color=no -e ' \
        using Pkg; \
        Pkg.add("IJulia"); \
        Pkg.precompile(); \
        using IJulia; \
        installkernel("Julia"; specname="julia")'; \
    /sage/.venv/bin/python -c 'import sys; from sage.repl.ipython_kernel.install import SageKernelSpec; SageKernelSpec.update(prefix=sys.prefix)'; \
    find /opt/julia-depot -newer /tmp/before-kernels -exec chmod a+rX {} +; \
    rm /tmp/before-kernels; \
    jupyter kernelspec list

COPY . /sage

FROM scratch AS lock
COPY --from=environment /sage/uv.lock /uv.lock

FROM environment

COPY docker/provision-research-tools.sh /usr/local/libexec/
RUN --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    bash /usr/local/libexec/provision-research-tools.sh

RUN "$SAGE_BIN" docker/research-environment-check.py
