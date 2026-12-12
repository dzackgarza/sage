"""One shared Lean project serves every checkout, resolved at its revisions (sage#13).

The image carries a single Lean project -- mathlib4 at the head of its master
branch, on the toolchain that revision pins, with its whole dependency closure
built inside it and Mathlib's oleans from the official cache. Every checkout
under /repos resolves Mathlib and its closure at the revision the shared
project carries: the provisioning sets each checkout's manifest entries for
mathlib and every package of the shared project's manifest to the shared
project's revisions, and links its packages directory to the project's built
copies -- the mechanism Lake itself documents, in the Lean Language
Reference's Lake chapter: "a manifest tracks the specific versions of other
packages that are used in a package ... Before building, Lake synchronizes
the local copy of each dependency with the version specified in the
manifest", and "packagesDir: The directory to which Lake should download
remote dependencies". A fixed revision in a checkout's manifest is not
served by the image (owner, 2026-11-11).

The real script runs here, over fixture repositories, with the record the
image carries. The assertions are about the script's own verdicts and not
about a reimplementation of them.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
SCRIPT = REPOSITORY / "docker" / "provision-lean-packages.sh"

TOOLCHAIN = "leanprover/lean4:v4.36.0-rc2"


def git(directory: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *arguments],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit(directory: Path, name: str) -> str:
    """A real checkout at a real revision, as a package the image carries looks."""
    directory.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--quiet", str(directory)], check=True)
    git(directory, "config", "user.email", "fixture@example.com")
    git(directory, "config", "user.name", "fixture")
    (directory / f"{name}.lean").write_text(f"-- {name}\n", encoding="utf-8")
    git(directory, "add", "-A")
    git(directory, "commit", "--quiet", "-m", name)
    return git(directory, "rev-parse", "HEAD")


def lean_project(
    directory: Path,
    pinned: dict[str, str],
    packages_dir: str,
    toolchain: str = TOOLCHAIN,
) -> None:
    """A checkout as its repository publishes it: a toolchain and a flat manifest."""
    (directory / "lean-toolchain").write_text(toolchain + "\n", encoding="utf-8")
    (directory / "lake-manifest.json").write_text(
        json.dumps(
            {
                "version": "1.1.0",
                "packagesDir": packages_dir,
                "packages": [
                    {
                        "name": name,
                        "type": "git",
                        "url": f"https://example.invalid/{name}",
                        "rev": revision,
                    }
                    for name, revision in pinned.items()
                ],
            }
        ),
        encoding="utf-8",
    )


class Image:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.project = root / "opt" / "mathlib"
        self.record = root / "opt" / "lean-image.json"
        self.repos = root / "repos"
        self.project.mkdir(parents=True)
        (self.project / "lean-toolchain").write_text(TOOLCHAIN + "\n", encoding="utf-8")
        olean = self.project / ".lake" / "build" / "lib" / "lean" / "Mathlib.olean"
        olean.parent.mkdir(parents=True)
        olean.write_text("olean", encoding="utf-8")
        closure = self.project / ".lake" / "packages"
        self.batteries = commit(closure / "batteries", "Batteries")
        (closure / "batteries" / ".lake" / "build" / "lib" / "lean").mkdir(
            parents=True, exist_ok=True
        )
        (self.project / "lake-manifest.json").write_text(
            json.dumps(
                {
                    "version": "1.1.0",
                    "packagesDir": ".lake/packages",
                    "packages": [
                        {
                            "name": "batteries",
                            "type": "git",
                            "url": "https://example.invalid/batteries",
                            "rev": self.batteries,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        subprocess.run(["git", "init", "--quiet", "--initial-branch=master", str(self.project)], check=True)
        git(self.project, "config", "user.email", "fixture@example.com")
        git(self.project, "config", "user.name", "fixture")
        git(self.project, "add", "-A")
        git(self.project, "commit", "--quiet", "-m", "mathlib")
        self.revision = git(self.project, "rev-parse", "HEAD")
        self.record.write_text(
            json.dumps(
                {
                    "project": str(self.project),
                    "repository": "https://example.invalid/mathlib4",
                    "revision": self.revision,
                    "master_head_at_resolution": self.revision,
                    "toolchain": TOOLCHAIN,
                    "resolved": "2026-11-10T00:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        self.repos.mkdir()

    def checkout(
        self,
        name: str,
        pinned: dict[str, str],
        packages_dir: str = ".lake/packages",
        toolchain: str = TOOLCHAIN,
    ) -> Path:
        directory = self.repos / name
        directory.mkdir()
        lean_project(directory, pinned, packages_dir, toolchain)
        return directory

    def run(
        self,
        *arguments: str,
        path: str = "/usr/bin:/bin:/usr/local/bin",
        revision: str | None = None,
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCRIPT), str(self.repos), *arguments],
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": path,
                "MATHLIB_PROJECT": str(self.project),
                "MATHLIB_RECORD": str(self.record),
                "MATHLIB_REPOSITORY": f"file://{self.project}",
                "ELAN_HOME": str(self.root / "opt" / "elan"),
                "PYTHON": "python3",
                **({"MATHLIB_REVISION": revision} if revision is not None else {}),
            },
        )


@pytest.fixture
def image(tmp_path: Path) -> Image:
    return Image(tmp_path / "image")


def test_the_plan_names_each_checkout_for_the_binding(image):
    """The plan emits one RESOLVE row per checkout under /repos, the binding that resolves it."""
    repository = image.checkout("lean-categories", {"mathlib": image.revision})
    result = image.run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"RESOLVE\t{repository}" in result.stdout, result.stdout



def test_build_uses_revision_resolved_before_master_moves(tmp_path):
    """The build resolves a single revision even if upstream advances before provisioning."""
    upstream = tmp_path / "upstream"
    subprocess.run(
        ["git", "init", "--quiet", "--initial-branch=master", str(upstream)], check=True
    )
    git(upstream, "config", "user.email", "fixture@example.com")
    git(upstream, "config", "user.name", "fixture")
    (upstream / "Original.lean").write_text("-- original upstream head\n", encoding="utf-8")
    git(upstream, "add", "Original.lean")
    selected = git(
        upstream, "commit-tree", git(upstream, "write-tree"), "-m", "Original"
    )
    git(upstream, "update-ref", "refs/heads/master", selected)
    (upstream / "New.lean").write_text("-- newer upstream head\n", encoding="utf-8")
    git(upstream, "add", "New.lean")
    advanced = git(
        upstream, "commit-tree", git(upstream, "write-tree"),
        "-p", selected, "-m", "Advance upstream"
    )
    git(upstream, "update-ref", "refs/heads/master", advanced)
    repos = tmp_path / "repos"
    repos.mkdir()
    project = tmp_path / "mathlib"
    result = subprocess.run(
        ["bash", str(SCRIPT), str(repos), "--dry-run"],
        capture_output=True,
        text=True,
        check=True,
        env={
            "PATH": "/usr/bin:/bin:/usr/local/bin",
            "MATHLIB_PROJECT": str(project),
            "MATHLIB_RECORD": str(tmp_path / "lean-image.json"),
            "MATHLIB_REPOSITORY": f"file://{upstream}",
            "MATHLIB_REVISION": selected,
            "ELAN_HOME": str(tmp_path / "elan"),
            "PYTHON": "python3",
        },
    )
    assert result.stdout.strip() == (
        f"a build would resolve {project} at {selected} and build its closure"
    )


def test_no_lean_checkout_is_reported_rather_than_passing_quietly(image):
    result = image.run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert "no Lean checkout" in result.stdout


def test_the_record_and_the_head_that_the_image_carries_are_still_the_gate(image):
    """The provisioning's first half -- the record comparison -- is unchanged."""
    repository = image.checkout("lean-categories", {"mathlib": image.revision})
    bin = image.root / "bin"
    bin.mkdir()
    stub = bin / "lake"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        f'printf \'lake %s\\n\' "$*" >> "{image.root / "calls"}"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    (image.root / "calls").write_text("", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(SCRIPT), str(image.repos)],
        capture_output=True,
        text=True,
        check=False,
        env={
            "PATH": f"{bin}:/usr/bin:/bin",
            "MATHLIB_PROJECT": str(image.project),
            "MATHLIB_RECORD": str(image.record),
            "MATHLIB_REPOSITORY": f"file://{image.project}",
            "ELAN_HOME": str(image.root / "opt" / "elan"),
            "PYTHON": "python3",
        },
    )
    assert result.returncode == 0, result.stderr
    assert f"the image carries mathlib {image.revision}" in result.stdout
    assert (
        f"resolving {repository} at the revisions of the shared project"
        in result.stdout
    )


def test_a_project_without_its_olean_is_a_failed_image(image):
    """A record that claims a build the tree does not hold stops the run."""
    image.checkout("lean-categories", {"mathlib": image.revision})
    (image.project / ".lake" / "build" / "lib" / "lean" / "Mathlib.olean").unlink()
    result = image.run()
    assert result.returncode == 1
    assert "carries no built Mathlib" in result.stderr, result.stderr


def test_a_bound_checkout_runs_on_the_toolchain_of_the_shared_project(image):
    """A checkout bound to the shared oleans reads them with the Lean that wrote them (sage#42).

    Lean refuses an .olean written by another release ("failed to read file
    '.../Mathlib.olean', incompatible header"), and elan selects the release a
    checkout's lean-toolchain names. Mathlib's own guide for a dependent project
    sets that file to Mathlib's lean-toolchain; the binding does the same.
    """
    repository = image.checkout(
        "lean-cas-dsl",
        {"mathlib": image.revision},
        toolchain="leanprover/lean4:v4.35.0",
    )
    result = image.run()
    assert result.returncode == 0, result.stderr
    assert (repository / "lean-toolchain").read_text(
        encoding="utf-8"
    ).strip() == TOOLCHAIN


@pytest.mark.parametrize("revision", ["", "not-a-sha", "a" * 39, "a" * 41])
def test_an_explicit_invalid_revision_does_not_resolve_master(image, revision):
    result = image.run("--dry-run", revision=revision)
    assert result.returncode == 1, result.stdout + result.stderr


def test_manual_provisioning_resolves_master_when_no_revision_is_supplied(image):
    result = image.run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"the image carries mathlib {image.revision}" in result.stdout
