"""The install step checks out each repository's main head, not a stored commit (sage#24).

Every image build resolves each git source of ``[tool.uv.sources]`` to its main
head at build time and installs it from the ``/repos`` checkout at that head, so
the code the image runs is the code that repository's main branch carried when
the build started. The commit ``uv.lock`` holds is only where the last relock
left it: a checkout held there leaves the image behind the repository's main
(``sage-extensions`` was 291 commits behind when sage#24 was filed), and the
``relock: true`` dispatch that moved the lock was a second path rather than the
default one.

The real script runs here, over a fixture lock that pins a commit the fixture
origin's main branch has already moved past, a fixture repositories list, a
fixture venv, and stubs for the tools the script calls after the checkout. The
assertions are about the script's own verdicts -- which commit each checkout
ends at, and what the image records -- and not about a reimplementation of them.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
SCRIPT = REPOSITORY / "docker" / "install-research-repositories.sh"


def git(directory: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(directory), *arguments],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit(directory: Path, message: str) -> str:
    """A real commit in a real repository, as the fixture origin makes them."""
    directory.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--quiet", str(directory)], check=True)
    git(directory, "config", "user.email", "fixture@example.com")
    git(directory, "config", "user.name", "fixture")
    (directory / f"{message}.lean").write_text(f"-- {message}\n", encoding="utf-8")
    git(directory, "add", "-A")
    git(directory, "commit", "--quiet", "-m", message)
    return git(directory, "rev-parse", "HEAD")


class Install:
    """The tree the script reads: a lock, a list, a venv, and stubbed tools."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.sage = root / "sage"
        self.repos = root / "repos"
        self.bin = root / "bin"
        self.calls = root / "calls"

        self.origin = root / "origin" / "sage-extensions"
        self.origin.mkdir(parents=True)
        subprocess.run(["git", "init", "--quiet", str(self.origin)], check=True)
        git(self.origin, "config", "user.email", "fixture@example.com")
        git(self.origin, "config", "user.name", "fixture")
        (self.origin / "pyproject.toml").write_text(
            '[project]\nname = "sage-extensions"\nversion = "0.1.0"\n',
            encoding="utf-8",
        )
        (self.origin / "first.lean").write_text("-- first\n", encoding="utf-8")
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "--quiet", "-m", "first")
        self.locked = git(self.origin, "rev-parse", "HEAD")
        (self.origin / "pushed.lean").write_text(
            "-- pushed during the build\n", encoding="utf-8"
        )
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "--quiet", "-m", "pushed during the build")
        self.head = git(self.origin, "rev-parse", "HEAD")
        assert self.head != self.locked

        self.url = f"file://{self.origin}"
        self.sage.mkdir(parents=True)
        (self.sage / "uv.lock").write_text(
            f"\n[[package]]\nname = 'sage-extensions'\n"
            f"source = {{ git = '{self.url}#{self.locked}' }}\n",
            encoding="utf-8",
        )
        docker = self.sage / "docker"
        docker.mkdir()
        (docker / "research-repositories.txt").write_text(
            f"{self.url}\n", encoding="utf-8"
        )
        stub = docker / "provision-lean-packages.sh"
        stub.write_text(
            f"#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> \"{self.calls}\"\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        venv_bin = self.sage / ".venv" / "bin"
        venv_bin.mkdir(parents=True)
        venv_bin.joinpath("python").symlink_to(sys.executable)
        gap = venv_bin / "gap"
        gap.write_text(
            f"#!/usr/bin/env bash\nprintf 'gap %s\\n' \"$*\" >> \"{self.calls}\"\n",
            encoding="utf-8",
        )
        gap.chmod(0o755)

        (self.repos / "sage-categories").mkdir(parents=True)

        self.bin.mkdir()
        for name in ("uv", "just"):
            self.stub(name)
        self.calls.write_text("", encoding="utf-8")

    def stub(self, name: str) -> None:
        """A tool the script calls after the checkout: it records the call."""
        body = "#!/usr/bin/env bash\n"
        if name == "uv":
            body += (
                'if [ "$1" = "pip" ] && [ "$2" = "list" ]; then\n'
                '    printf "Package\\n-\\nsage-extensions\\n"\n'
                "    exit 0\n"
                "fi\n"
            )
        body += f"printf '{name} %s\\n' \"$*\" >> \"{self.calls}\"\n"
        path = self.bin / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)

    def run(self) -> subprocess.CompletedProcess:
        environment = dict(os.environ)
        environment.update(
            {
                "PATH": f"{self.bin}:{environment['PATH']}",
                "SAGE_ROOT": str(self.sage),
                "REPOSITORIES_ROOT": str(self.repos),
            }
        )

        return subprocess.run(
            ["bash", str(SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
            env=environment,
        )


@pytest.fixture
def install(tmp_path: Path) -> Install:
    return Install(tmp_path / "fixture")


def test_the_install_step_checks_out_the_current_head(install: Install):
    """The checkout lands on the origin's head, not on the commit the lock holds."""
    result = install.run()
    assert result.returncode == 0, result.stderr
    checkout = install.repos / "sage-extensions"
    assert git(checkout, "rev-parse", "HEAD") == install.head, (
        result.stdout + result.stderr
    )
    assert git(checkout, "rev-parse", "HEAD") != install.locked


def test_the_image_records_the_commit_of_each_repository_it_installed(install: Install):
    """The record names the head the checkout was installed at (sage#24)."""
    result = install.run()
    assert result.returncode == 0, result.stderr
    revisions = (install.sage / ".research-revisions").read_text(encoding="utf-8")
    assert f"sage-extensions {install.head}" in revisions, revisions
    assert install.locked not in revisions, revisions


def test_a_repeat_install_preserves_local_lean_changes(install: Install):
    """An incremental install merges local Lean metadata changes instead of refusing them."""
    first = install.run()
    assert first.returncode == 0, first.stderr
    checkout = install.repos / "sage-extensions"
    (checkout / "lake-manifest.json").write_text('{"local": true}\n', encoding="utf-8")
    (checkout / "lean-toolchain").write_text("local-toolchain\n", encoding="utf-8")
    (install.origin / "lake-manifest.json").write_text(
        '{"upstream": true}\n', encoding="utf-8"
    )
    (install.origin / "lean-toolchain").write_text(
        "upstream-toolchain\n", encoding="utf-8"
    )
    (install.origin / "newer.lean").write_text("-- newer upstream\n", encoding="utf-8")
    git(install.origin, "add", "-A")
    git(install.origin, "commit", "--quiet", "-m", "newer upstream")
    result = install.run()
    assert result.returncode == 0, result.stderr
    assert (checkout / "lake-manifest.json").read_text(
        encoding="utf-8"
    ) == '{"local": true}\n'
    assert (checkout / "lean-toolchain").read_text(
        encoding="utf-8"
    ) == "local-toolchain\n"


def test_polyhedral_checkout_materializes_pinned_recursive_sources(install: Install, monkeypatch):
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    nested = install.root / "nested"
    nested_revision = commit(nested, "dependency")
    basic = install.root / "basic_common_cpp"
    commit(basic, "basic")
    (basic / "src_number").mkdir()
    (basic / "src_number/NumberTheoryCommon.h").write_text("constexpr int answer = 42;\n")
    git(basic, "submodule", "add", str(nested), "dependency")
    git(basic, "add", "-A")
    git(basic, "commit", "-m", "headers and nested dependency")
    basic_revision = git(basic, "rev-parse", "HEAD")
    polyhedral = install.root / "polyhedral_common"
    commit(polyhedral, "source")
    git(polyhedral, "submodule", "add", str(basic), "basic_common_cpp")
    (polyhedral / "src_number").symlink_to("basic_common_cpp/src_number")
    git(polyhedral, "add", "-A")
    git(polyhedral, "commit", "-m", "native header layout")
    with (install.sage / "docker/research-repositories.txt").open("a") as stream:
        stream.write(f"file://{polyhedral}\n")
    result = install.run()
    assert result.returncode == 0, result.stdout + result.stderr
    checkout = install.repos / "polyhedral_common"
    header = checkout / "src_number/NumberTheoryCommon.h"
    assert header.is_file(), "native number-theory header missing from the checkout"
    assert git(checkout / "basic_common_cpp", "rev-parse", "HEAD") == basic_revision
    assert git(checkout / "basic_common_cpp/dependency", "rev-parse", "HEAD") == nested_revision
    subprocess.run(["g++", "-std=c++17", "-x", "c++", "-fsyntax-only", "-I", str(header.parent), "-"], input='#include "NumberTheoryCommon.h"\nstatic_assert(answer == 42);\n', text=True, check=True)
    commit(basic, "newer-unpinned")
    second = install.run()
    assert second.returncode == 0, second.stdout + second.stderr
    assert git(checkout / "basic_common_cpp", "rev-parse", "HEAD") == basic_revision
