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
