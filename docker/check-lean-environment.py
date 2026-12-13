"""Check the one shared Lean project, including actual consumer Lake builds."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

record_path = Path("/opt/lean-image.json")
record = json.loads(record_path.read_text(encoding="utf-8"))
expected_revision = os.environ.get("EXPECTED_MATHLIB_REVISION")
if expected_revision is not None:
    assert record["revision"] == expected_revision, (
        "the published OCI Mathlib revision differs from /opt/lean-image.json",
        expected_revision, record["revision"],
    )
    print(f"published OCI Mathlib revision={expected_revision}")
project = Path(record["project"])
assert project == Path("/opt/mathlib"), (
    f"the image's Lean project is {project}, not /opt/mathlib", record,
)
assert record["master_head_at_resolution"] == record["revision"], (
    "the build resolved one Mathlib revision and checked out another",
    record["master_head_at_resolution"], record["revision"],
)


def git_head(directory: Path) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--verify", "--quiet", "HEAD"],
        capture_output=True, text=True, check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def pins_of(directory: Path) -> dict[str, str]:
    """Every git package a project's manifest pins, by name: one flat closure."""
    manifest = json.loads((directory / "lake-manifest.json").read_text(encoding="utf-8"))
    return {
        package["name"]: package["rev"]
        for package in manifest["packages"]
        if package.get("type") == "git"
    }


def build_dir(directory: Path) -> Path:
    return directory / ".lake" / "build" / "lib" / "lean"


head = git_head(project)
assert head == record["revision"], (
    "the shared project is not the revision the image recorded",
    head, record["revision"],
)

pinned_toolchain = (project / "lean-toolchain").read_text(encoding="utf-8").strip()
assert pinned_toolchain == record["toolchain"], (
    "the toolchain the recorded Mathlib revision pins is not the one the image records",
    pinned_toolchain, record["toolchain"],
)
settings = Path("/opt/elan/settings.toml")
assert settings.is_file(), settings
assert f'default_toolchain = "{record["toolchain"]}"' in settings.read_text(
    encoding="utf-8"
), (
    "the image's default toolchain is not the one its shared Mathlib project pins",
    settings.read_text(encoding="utf-8").strip(), record["toolchain"],
)

mathlib_olean = build_dir(project) / "Mathlib.olean"
assert mathlib_olean.is_file(), (
    f"{project} carries no built Mathlib; docker/provision-lean-packages.sh did not finish"
)
closure = {}
for name, revision in sorted(pins_of(project).items()):
    directory = project / ".lake" / "packages" / name
    assert directory.is_dir(), (f"{directory} is missing from the shared project", name)
    found = git_head(directory)
    assert found == revision, (
        f"{directory} is at {found}, not the {revision} the shared project pins", name,
    )
    assert build_dir(directory).is_dir(), (
        f"{directory} carries no build directory; the closure was not built in the one project",
        name,
    )
    closure[name] = directory
print(
    f"the shared Lean project: mathlib {record['revision'][:12]} on {record['toolchain']}"
    f" (head resolved at {record.get('resolved', 'an unrecorded time')}),"
    f" closure built in {project}: {', '.join(sorted(closure))}"
)

lake_env_version = subprocess.run(
    ["lake", "env", "lean", "--version"], cwd=project, capture_output=True, text=True,
    check=True, timeout=900,
).stdout.strip()
expected_version = record["toolchain"].rsplit(":", 1)[-1].lstrip("v")
assert expected_version in lake_env_version, (lake_env_version, record["toolchain"])
print(f"lake env lean --version in {project}: {lake_env_version.splitlines()[0]}")

built = subprocess.run(
    ["lake", "build", "Mathlib"], cwd=project, capture_output=True, text=True,
    check=False, timeout=3600,
)
if built.returncode != 0:
    raise SystemExit(
        f"lake build Mathlib failed in {project} (exit {built.returncode}):\n"
        f"{built.stdout[-4000:]}{built.stderr[-4000:]}"
    )
print(f"lake build Mathlib in {project}: exit 0")

with tempfile.NamedTemporaryFile(
    "w", suffix=".lean", prefix="mathlib-import-", delete=False
) as handle:
    handle.write("import Mathlib\n#check (Nat.add_comm : \u2200 a b : Nat, a + b = b + a)\n")
    import_file = handle.name
try:
    elaborated = subprocess.run(
        ["lake", "env", "lean", import_file], cwd=project,
        capture_output=True, text=True, check=True, timeout=1800,
    ).stdout.strip()
    assert "Nat.add_comm" in elaborated, elaborated
finally:
    Path(import_file).unlink()
print(f"import Mathlib in {project}: {elaborated.splitlines()[-1]}")

image_revision = record["revision"]
print(f"Mathlib record revision={image_revision}; shared project HEAD={head}")
checkouts = [
    directory for directory in sorted(Path("/repos").iterdir())
    if directory.is_dir() and not directory.name.startswith(".")
    and (directory / "lake-manifest.json").is_file()
]
assert checkouts, "the image carries no Lean checkout under /repos"
shared_pins = {"mathlib": image_revision, **pins_of(project)}
shared_packages = {"mathlib": project, **closure}


def check_consumer_resolution(directory: Path) -> None:
    manifest = json.loads((directory / "lake-manifest.json").read_text(encoding="utf-8"))
    packages = directory / (manifest.get("packagesDir") or ".lake/packages")
    pins = pins_of(directory)
    for name, revision in shared_pins.items():
        assert pins.get(name) == revision, (
            f"{directory} pins {name} at {pins.get(name)}, not shared revision {revision} "
            f"(Mathlib {image_revision})",
        )
        assert (packages / name).resolve() == shared_packages[name].resolve(), (
            f"{directory} resolves {name} outside the shared project at Mathlib {image_revision}",
            str(packages / name), str(shared_packages[name]),
        )


for directory in checkouts:
    consumer_revision = pins_of(directory).get("mathlib")
    assert consumer_revision == image_revision, (
        f"{directory} pins Mathlib {consumer_revision}, not the image's {image_revision}",
    )
    check_consumer_resolution(directory)
    print(f"Mathlib consumer manifest {directory}: {consumer_revision}; shared package paths verified")
    consumer_toolchain = directory / "lean-toolchain"
    assert consumer_toolchain.is_file() and consumer_toolchain.read_text(encoding="utf-8").strip() == pinned_toolchain, (
        f"{directory} does not use the image's toolchain {pinned_toolchain} at {image_revision}",
    )
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.lean"], cwd=directory,
        capture_output=True, text=True, check=True,
    ).stdout.split("\0")
    source_dirs = {
        parent for name in tracked if name and not name.startswith(".")
        for parent in Path(name).parents if parent != Path(".")
    }
    source_dirs.add(Path("."))
    source_dirs.update(
        Path(name).with_suffix("") for name in tracked
        if name and not name.startswith(".") and Path(name).name != "lakefile.lean"
    )
    source_dirs = sorted(
        source_dirs, key=lambda path: (not (directory / path).is_dir(), len(path.parts), str(path)),
    )
    rejected = []
    for source_dir in source_dirs:
        probe_dir = directory / source_dir
        if (not probe_dir.resolve().is_relative_to(directory.resolve())
                or (probe_dir.exists() and not probe_dir.is_dir())):
            continue
        created = not probe_dir.exists()
        if created:
            probe_dir.mkdir()
        with tempfile.NamedTemporaryFile(
            "w", suffix=".lean", prefix="SageImageMathlibCheck_",
            dir=probe_dir, delete=False,
        ) as handle:
            handle.write("import Mathlib\n#check (Nat.add_comm : ∀ a b : Nat, a + b = b + a)\n")
            checkout_file = Path(handle.name)
        target = str(checkout_file.relative_to(directory))
        try:
            built = subprocess.run(
                ["lake", "build", f"{checkout_file}:olean"], cwd=directory,
                capture_output=True, text=True, check=False, timeout=3600,
            )
            if built.returncode != 0:
                if any(
                    f"unknown module {word}path `{checkout_file}`" in built.stderr
                    for word in ("source ", "")
                ):
                    rejected.append(target)
                    continue
                raise SystemExit(
                    f"{directory} does not build against Mathlib {image_revision} "
                    f"(sage#13): lake build {target}:olean exited {built.returncode}:"
                    f"\n{built.stdout[-4000:]}{built.stderr[-4000:]}"
                )
            print(f"lake build {target}:olean in {directory} against Mathlib {image_revision}: exit 0")
            print(built.stdout.strip())
            elaborated = subprocess.run(
                ["lake", "env", "lean", target], cwd=directory,
                capture_output=True, text=True, check=False, timeout=1800,
            )
            if elaborated.returncode != 0 or "Nat.add_comm" not in elaborated.stdout:
                raise SystemExit(
                    f"{directory} does not build against Mathlib {image_revision} "
                    f"(sage#13): lake env lean exited {elaborated.returncode}:"
                    f"\n{elaborated.stdout[-2000:]}{elaborated.stderr[-2000:]}"
                )
            check_consumer_resolution(directory)
            print(f"import Mathlib in {directory}: {elaborated.stdout.strip().splitlines()[-1]}")
            break
        except subprocess.TimeoutExpired as error:
            raise SystemExit(
                f"{directory}: {error.cmd} timed out against Mathlib {image_revision}"
            ) from error
        finally:
            checkout_file.unlink()
            if created:
                probe_dir.rmdir()
    else:
        raise SystemExit(
            f"{directory}: no Lake module target for an import Mathlib probe against "
            f"{image_revision}; rejected targets: {rejected}"
        )
