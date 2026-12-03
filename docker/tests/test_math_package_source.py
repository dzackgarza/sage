"""Image provisioning must use Sage's checksummed tarball names, not raw versions."""

from pathlib import Path


def test_native_package_resolution():
    script = (Path(__file__).resolve().parents[1] / "provision-math-packages.sh").read_text()
    assert "Package(sys.argv[1]).tarball_filename" in script
    assert 'source=$tarball' in script
    assert 'archive=/tmp/$tarball' in script
    assert 'upstream_url=' not in script


def test_native_mirror_configuration_in_each_provisioning_context(tmp_path):
    import os
    import shutil
    import subprocess
    import sys

    repository = Path(__file__).resolve().parents[2]
    for name in ("research-environment.Dockerfile", "research-environment-incremental.Dockerfile"):
        context = tmp_path / name
        context.mkdir()
        before_math = (repository / "docker" / name).read_text().split("just research-environment-math", 1)[0]
        shutil.copy2(repository / "configure.ac", context / "configure.ac")
        shutil.copytree(repository / "build" / "sage_bootstrap", context / "build" / "sage_bootstrap")
        if "COPY .upstream.d /sage/.upstream.d\n" in before_math:
            shutil.copytree(repository / ".upstream.d", context / ".upstream.d")
        environment = os.environ | {"SAGE_ROOT": str(context), "SAGE_DISTFILES": str(context / "upstream"), "PYTHONPATH": str(context / "build"), "SAGE_SERVER": ""}
        result = subprocess.run(
            [sys.executable, "-c", "from sage_bootstrap.download.mirror_list import MirrorList; print(next(iter(MirrorList())))"],
            cwd=context, env=environment, capture_output=True, text=True, timeout=30, check=False,
        )
        assert result.returncode == 0, f"{name}: {result.stderr}"
        assert result.stdout.startswith("https://github.com/sagemath/sage/releases/download/")
        assert "COPY build /sage/build\n" in before_math, name


def test_meataxe_window_has_no_undefined_inline_symbol(tmp_path):
    """Compile the pinned upstream translation unit with the image's empty CFLAGS."""
    import os
    import subprocess
    import sys

    repository = Path(__file__).resolve().parents[2]
    package = repository / "build/pkgs/meataxe"
    distfiles = tmp_path / "upstream"
    distfiles.mkdir()
    source = tmp_path / "src"
    source.mkdir()
    environment = os.environ | {
        "SAGE_ROOT": str(repository), "SAGE_DISTFILES": str(distfiles),
        "PYTHONPATH": str(repository / "build"), "CFLAGS": "",
    }

    def run(*command, cwd=source):
        result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True, timeout=45, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    tarball = run(sys.executable, "-c", "from sage_bootstrap.package import Package; print(Package('meataxe').tarball_filename)").strip()
    archive = distfiles / tarball
    url = run(sys.executable, "-c", "from sage_bootstrap.package import Package; print(Package('meataxe').tarball_upstream_url)").strip()
    run("curl", "-fsSL", "--max-time", "30", "-o", str(archive), url)
    run(sys.executable, "-c", "from sage_bootstrap.package import Package; assert Package('meataxe').tarball.checksum_verifies(force_sha256=True)")
    run("tar", "-xf", str(archive), "--strip-components=1", "-C", str(source))
    run(str(repository / "build/bin/sage-apply-patches"), str(package / "patches"))
    prefix = tmp_path / "install"
    run("./configure", f"--prefix={prefix}", f"--libdir={prefix}/lib", "--disable-static", "--disable-maintainer-mode", "--disable-dependency-tracking", "--enable-tables", f"--with-mtxlib={prefix}/share/meataxe")
    run("make", "-C", "src", "window.lo")
    undefined = run("nm", "-u", "src/.libs/window.o")
    assert "MatrixToWindow" not in undefined, undefined
    script = (repository / "docker/provision-math-packages.sh").read_text()
    assert '/sage/build/bin/sage-apply-patches "$package_dir/patches"' in script


def test_mcqd_preparation_applies_native_cmake_patch_once(tmp_path):
    import hashlib
    import os
    import shlex
    import subprocess

    repository = Path(__file__).resolve().parents[2]
    package = repository / "build/pkgs/mcqd"
    source = tmp_path / "src"
    source.mkdir()
    archive = tmp_path / "mcqd.tar.zst"
    url = "https://repo.msys2.org/mingw/sources/mingw-w64-mcqd-1.0.0-1.src.tar.zst"

    def run(*command, cwd=source, env=None):
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=45, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    run("curl", "-fsSL", "--max-time", "30", "-o", str(archive), url)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == "6300a77f32961a816fd9271af4a3c6a022e9e2d7c2d9c58a43c2173c69bf7f99"
    script = (repository / "docker/provision-math-packages.sh").read_text()
    start = script.index('    tar -xf "$archive"')
    end = script.index('    export PKG_NAME=$name', start)
    prepare = script[start:end].replace("/sage/build/bin/sage-apply-patches", shlex.quote(str(repository / "build/bin/sage-apply-patches")))
    environment = os.environ | {"name": "mcqd", "package_dir": str(package), "source_dir": str(source), "archive": str(archive)}
    run("bash", "-e", "-u", "-c", prepare, env=environment)
    cmake = (source / "CMakeLists.txt").read_text()
    assert "add_library(mcqd SHARED mcqd.cpp mcqd.h)" in cmake
    assert "project(testformcqd)" not in cmake
    run("g++", "-std=c++17", "-fPIC", "-shared", "mcqd.cpp", "-o", "libmcqd.so")
    assert (source / "libmcqd.so").stat().st_size > 0


def test_lrcalc_installs_in_unbootstrapped_image_context(tmp_path):
    import hashlib
    import subprocess

    repository = Path(__file__).resolve().parents[2]
    package = repository / "build/pkgs/lrcalc"
    image = tmp_path / "sage"
    image.mkdir()
    build = tmp_path / "build"
    source = build / "src"
    source.mkdir(parents=True)
    archive = tmp_path / "lrcalc.tar.gz"
    script = (repository / "docker/provision-math-packages.sh").read_text()
    setup = script[script.index("export SAGE_ROOT="):script.index("install_sage_package()")]
    setup = setup.replace("/sage", str(image)).replace(
        str(image / "build/bin/sage-dist-helpers"), str(repository / "build/bin/sage-dist-helpers")
    )

    def run(*command):
        result = subprocess.run(command, cwd=build, capture_output=True, text=True, timeout=60, check=False)
        assert result.returncode == 0, result.stdout + result.stderr

    run("curl", "-fsSL", "--max-time", "30", "-o", str(archive), "https://sites.math.rutgers.edu/~asbuch/lrcalc/lrcalc-2.1.tar.gz")
    checksums = dict(line.split("=", 1) for line in (package / "checksums.ini").read_text().splitlines())
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == checksums["sha256"]
    run("tar", "-xf", str(archive), "-C", str(source), "--strip-components=1")
    run("bash", "-eu", "-c", setup + f'\nexport PKG_NAME=lrcalc\nsource "{package / "spkg-install.in"}"')
    assert (image / ".venv/include/lrcalc/lrcalc.h").is_file()


def test_lrcalc_installs_in_unbootstrapped_image_context(tmp_path):
    """Run the native install script with the same unbootstrapped layout as the image."""
    import hashlib
    import os
    import shlex
    import subprocess

    repository = Path(__file__).resolve().parents[2]
    package = repository / "build/pkgs/lrcalc"
    root = tmp_path / "sage"
    root.mkdir()
    build = tmp_path / "build"
    source = build / "src"
    source.mkdir(parents=True)
    archive = tmp_path / "liblrcalc-2.1.tar.gz"
    prefix = root / ".venv"
    prefix.mkdir()
    environment = os.environ | {"SAGE_ROOT": str(root), "SAGE_LOCAL": str(prefix), "SAGE_INST_LOCAL": str(prefix), "SAGE_SHARE": str(prefix / "share"), "SAGE_DESTDIR": "", "SAGE_SUDO": "", "MAKE": "make -j2", "CONFIG_SHELL": "/bin/bash", "PKG_NAME": "lrcalc"}

    def run(*command, cwd=build):
        result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True, timeout=60, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    run("curl", "-fsSL", "--max-time", "30", "-o", str(archive), "https://github.com/sagemath/sage/releases/download/10.10/liblrcalc-2.1.tar.gz")
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == "996ac00e6ea8321ef09b34478f5379f613933c3254aeba624b6419b8afa5df57"
    run("tar", "-xf", str(archive), "--strip-components=1", "-C", str(source))
    script = (repository / "docker/provision-math-packages.sh").read_text()
    setup = script[script.index('export F77FLAGS='):script.index('source /sage/build/bin/sage-dist-helpers')]
    helpers = shlex.quote(str(repository / "build/bin/sage-dist-helpers"))
    native = shlex.quote(str(package / "spkg-install.in"))
    run("bash", "-e", "-c", f"{setup}\nsource {helpers}\nsource {native}")
    output = run(str(prefix / "bin/lrcalc"), "mult", "2", "1", "-", "2", "1")
    assert "(3,2,1)" in output and "(4,2)" in output


def test_gap3_native_provisioning_uses_checksummed_archive_and_metadata(tmp_path):
    import os
    import shlex
    import subprocess
    import tempfile

    repository = Path(__file__).resolve().parents[2]
    script = (repository / "docker/provision-math-packages.sh").read_text()
    function = script[script.index("install_sage_package() {"):script.index("\nfor package in")]
    function = function.replace("/sage/build", shlex.quote(str(repository / "build")))
    function = function.replace("archive=/tmp/$tarball", 'archive="$TMPDIR/$tarball"')
    with tempfile.TemporaryDirectory(dir=tmp_path) as directory:
        root = Path(directory)
        prefix = root / "install"
        (prefix / "bin").mkdir(parents=True)
        environment = os.environ | {"SAGE_ROOT": str(repository), "SAGE_LOCAL": str(prefix), "SAGE_INST_LOCAL": str(prefix), "SAGE_SHARE": str(prefix / "share"), "SAGE_DISTFILES": str(root / "distfiles"), "TMPDIR": directory, "SAGE_SERVER": "", "MAKE": "make -j2", "CC": "gcc", "CFLAGS": ""}
        result = subprocess.run(["bash", "-e", "-u", "-o", "pipefail", "-c", function + "\ninstall_sage_package gap3"], env=environment, capture_output=True, text=True, timeout=60, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        version = (repository / "build/pkgs/gap3/package-version.txt").read_text().strip()
        assert (prefix / "gap3/latest").readlink() == Path(f"gap-{version}")
        runtime_environment = {key: value for key, value in os.environ.items() if not key.startswith("SAGE_")}
        runtime_environment["PATH"] = f'{prefix / "bin"}:{runtime_environment["PATH"]}'
        result = subprocess.run([str(prefix / "bin/gap3"), "-q"], input='W:=CoxeterGroup("A",2); Print(Size(W),"\\n"); quit;\n', env=runtime_environment, capture_output=True, text=True, timeout=30, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "6" in result.stdout.splitlines(), result.stdout


def test_nauty_installed_static_library_supports_traces(tmp_path):
    import hashlib
    import os
    import subprocess

    repository = Path(__file__).resolve().parents[2]
    package = repository / "build/pkgs/nauty"
    version = (package / "package-version.txt").read_text().strip()
    checksums = dict(line.split("=", 1) for line in (package / "checksums.ini").read_text().splitlines())
    archive = tmp_path / "nauty.tar.gz"
    source = tmp_path / "source"
    source.mkdir()
    prefix = tmp_path / "install"
    environment = os.environ | {
        "SAGE_LOCAL": str(prefix),
        "SAGE_DESTDIR": "",
        "SAGE_SUDO": "",
    }

    def run(*command, cwd=source):
        result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True, timeout=45, check=False)
        assert result.returncode == 0, result.stdout + result.stderr

    url = checksums["upstream_url"]
    for name, value in zip(("MAJOR", "MINOR", "MICRO"), version.split(".")):
        url = url.replace(f"${{VERSION_{name}}}", value)
    run("curl", "-fsSL", "--max-time", "20", "-o", str(archive), url)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == checksums["sha256"]
    run("tar", "-xf", str(archive), "--strip-components=1", "-C", str(source))
    run("./configure", "--enable-static", "--disable-shared", "CC=gcc -fPIC", "--enable-generic", "--disable-popcnt")
    run("make", "-j2", "nauty.a")
    installer = (package / "spkg-install.in").read_text()
    install_library = installer.split('sdh_install $PROGRAMS "$SAGE_LOCAL/bin"\n', 1)[1]
    run("bash", "-e", "-c", 'source "$1"; ' + install_library, "bash", str(repository / "build/bin/sage-dist-helpers"))

    consumer = tmp_path / "consumer.cpp"
    consumer.write_text(
        '#include "traces.h"\n'
        'int main() {\n'
        '    SG_DECL(g);\n'
        '    SG_ALLOC(g, 2, 2, "malloc");\n'
        '    g.nv = 2; g.nde = 2;\n'
        '    g.v[0] = 0; g.v[1] = 1;\n'
        '    g.d[0] = g.d[1] = 1; g.e[0] = 1; g.e[1] = 0;\n'
        '    int lab[2], ptn[2], orbits[2];\n'
        '    DEFAULTOPTIONS_TRACES(options); TracesStats stats;\n'
        '    Traces(&g, lab, ptn, orbits, &options, &stats, nullptr);\n'
        '    SG_FREE(g);\n'
        '    return stats.numorbits != 1;\n'
        '}\n'
    )
    executable = tmp_path / "consumer"
    run("g++", "-std=c++17", "-I" + str(prefix / "include/nauty"), str(consumer), str(prefix / "lib/libnauty.a"), "-o", str(executable), cwd=tmp_path)
    run(str(executable), cwd=tmp_path)
