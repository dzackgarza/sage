import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


RUNNER = Path(__file__).resolve().parents[1] / "sage-image.py"
SMALL_EXPORT = Path(__file__).resolve().parent / "fixtures" / "sandbox-boundary.ndjson"
spec = importlib.util.spec_from_file_location("sage_image", RUNNER)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


APPROVED_IMAGE_ROOTFS = Path(
    "/dev/shm/opencode-orchestrator/sage-openmath-shared-launcher/approved-rootfs-complete"
)
APPROVED_LEAN_IMAGE = Path(
    "/home/dzack/.local/state/rack-worker-scratch/docker-permanent-storage/lean-image.json"
)
APPROVED_MATHLIB = Path(
    "/home/dzack/.local/state/rack-working-set-cloud-storage-20261209/shared-mathlib-lower"
)
APPROVED_LEAN4RC2 = Path(
    "/dev/shm/opencode-orchestrator/sage-openmath-shared-launcher/approved-lean4rc2"
)
OPENMATH_WRITER_UID = 1879048200
OPENMATH_PROJECT_ID = "p-9fcb4ed7f4b64e008de2ee29a7197bf4"


def minimal_rootfs(base, projects=False):
    rootfs = base / "rootfs"
    for name in (
        "work",
        "var",
        "run",
        "usr",
        "bin",
        "lib",
        "lib64",
        "etc",
        "home",
        "root",
        "proc",
        "dev",
        "tmp",
    ):
        (rootfs / name).mkdir(parents=True, exist_ok=True)
    (rootfs / "home" / Path.home().name).mkdir(exist_ok=True)
    if projects:
        (rootfs / "workspace/nucleus/work/projects").mkdir(parents=True)
    return rootfs


def openmath_probe(
    rootfs,
    projects,
    work,
    arguments,
    home=None,
    approved_rootfs=None,
    uid=None,
    launcher=None,
    caller_namespaces=None,
):
    home = home or work / "reader-home"
    home.mkdir(parents=True, exist_ok=True)
    uid = OPENMATH_WRITER_UID if uid is None else uid
    invocation = [str(launcher)] if launcher else ["/usr/bin/python3", str(RUNNER)]
    if caller_namespaces is not None:
        invocation = [
            "/usr/bin/python3",
            "-c",
            "import os, sys\n"
            "from pathlib import Path\n"
            f"Path({str(caller_namespaces)!r}).write_text("
            "os.readlink('/proc/self/ns/user') + '\\n' + "
            "os.readlink('/proc/self/ns/mnt') + '\\n')\n"
            "os.execv(sys.argv[1], sys.argv[1:])\n",
            *invocation,
        ]
    bwrap = [
        "bwrap",
        "--dir",
        "/work",
        "--bind",
        str(rootfs),
        "/",
        "--uid",
        str(uid),
        "--gid",
        str(uid),
        "--bind",
        "/usr",
        "/usr",
        "--bind",
        "/bin",
        "/bin",
        "--bind",
        "/lib",
        "/lib",
        "--bind",
        "/lib64",
        "/lib64",
        "--bind",
        "/etc",
        "/etc",
        "--ro-bind",
        str(Path.home()),
        str(Path.home()),
        "--tmpfs",
        "/workspace/nucleus/work",
        "--bind",
        str(projects),
        "/workspace/nucleus/work/projects",
    ]
    if approved_rootfs is not None:
        shared_root = (
            Path("/workspace/nucleus/work/projects")
            / OPENMATH_PROJECT_ID
            / "openmath-env/rootfs"
        )
        bwrap += ["--ro-bind", str(approved_rootfs), str(shared_root)]
    bwrap += [
        "--bind",
        str(home),
        "/root",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--bind",
        str(work),
        "/work",
        "--bind",
        str(work),
        str(work),
        "--chdir",
        "/work",
        "--setenv",
        "HOME",
        "/root",
    ]
    if approved_rootfs is not None and (home / ".cache/sage-image/rootfs").is_dir():
        bwrap += [
            "--bind",
            str(approved_rootfs),
            "/root/.cache/sage-image/rootfs",
        ]
    bwrap += ["--remount-ro", "/", "--", *invocation, *arguments]
    return subprocess.run(
        bwrap, capture_output=True, text=True, timeout=55, check=False
    )


def approval_fixture(base, personal_home=None):
    projects = base / "projects"
    shared = projects / OPENMATH_PROJECT_ID / "openmath-env"
    (shared / "rootfs").mkdir(parents=True)
    (shared / "rootfs/installed").touch()
    shared.chmod(0o755)
    (shared / "rootfs").chmod(0o755)
    approved = {
        "image": runner.IMAGE,
        "manifest": "sha256:" + "a" * 64,
        "config": "sha256:" + "b" * 64,
        "revision": "c" * 40,
    }
    for name in ("image.json", "release.json"):
        target = shared / name
        target.write_text(json.dumps(approved))
        target.chmod(0o644)
    if personal_home is not None:
        personal = personal_home / ".cache/sage-image"
        personal.mkdir(parents=True, exist_ok=True)
        (personal / "image.json").write_text(json.dumps(approved))
        (personal / "image.json").chmod(0o644)
        (personal / "rootfs").mkdir(exist_ok=True)
    return projects, shared, approved


def write_small_export(project):
    (project / "lean-toolchain").write_text("leanprover/lean4:v4.37.0-rc2\n")
    (project / "lakefile.toml").write_text(
        'name = "sandbox_boundary"\ndefaultTargets = ["SandboxBoundary"]\n\n[[lean_lib]]\nname = "SandboxBoundary"\n'
    )
    (project / "lake-manifest.json").write_text('{"version":"1.3.0","packages":[]}\n')
    (project / "SandboxBoundary.lean").write_text(
        "theorem two_plus_two : 2 + 2 = 4 := by decide\n"
    )
    (project / "statement.ndjson").write_bytes(SMALL_EXPORT.read_bytes())


def comparator_arguments(project, path):
    return [
        "run",
        "--bind",
        "/usr:/usr",
        "--bind",
        "/bin:/bin",
        "--bind",
        "/lib:/lib",
        "--bind",
        "/lib64:/lib64",
        "--bind",
        "/etc:/etc",
        "--bind",
        f"{project}:{project}",
        "--chdir",
        "/work",
        "--env",
        "ELAN_HOME=/opt/elan",
        "--env",
        f"PATH={path}",
        "--",
        "lake",
        "check",
        "--from-export",
        "statement.ndjson",
        "--paranoid",
        "--json",
    ]


class OpenMathSharedEnvironmentTest(unittest.TestCase):
    def test_info_requires_the_approved_shared_release_not_a_private_stamp(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            reader = base / "reader"
            projects, shared, approved = approval_fixture(base, personal_home=reader)
            rootfs = minimal_rootfs(base, projects=True)
            private_stamp = reader / ".cache/sage-image/image.json"
            private_stamp.parent.mkdir(parents=True, exist_ok=True)
            private_stamp.write_text(
                json.dumps({**approved, "manifest": "sha256:" + "d" * 64})
            )
            (shared / "release.json").unlink()
            missing = openmath_probe(rootfs, projects, base, ["info"], reader)
            self.assertNotEqual(missing.returncode, 0, missing.stdout + missing.stderr)
            (shared / "release.json").write_text(json.dumps(approved))
            (shared / "release.json").chmod(0o644)
            accepted = openmath_probe(rootfs, projects, base, ["info"], reader)
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
            record = json.loads(accepted.stdout)
            canonical = (
                Path("/workspace/nucleus/work/projects")
                / OPENMATH_PROJECT_ID
                / "openmath-env"
            )
            self.assertEqual(
                record,
                {
                    **approved,
                    "shared_release": str(canonical / "release.json"),
                    "rootfs": str(canonical / "rootfs"),
                },
            )
            (shared / "image.json").write_text(
                json.dumps({**approved, "manifest": "sha256:" + "d" * 64})
            )
            mismatched = openmath_probe(rootfs, projects, base, ["info"], reader)
            self.assertNotEqual(
                mismatched.returncode, 0, mismatched.stdout + mismatched.stderr
            )
            self.assertEqual(
                json.loads(private_stamp.read_text())["manifest"], "sha256:" + "d" * 64
            )

    def test_multiple_visible_shared_releases_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            projects, shared, _ = approval_fixture(base)
            rootfs = minimal_rootfs(base, projects=True)
            (shared / "release.json").unlink()
            missing = openmath_probe(rootfs, projects, base, ["info"])
            self.assertNotEqual(missing.returncode, 0, missing.stdout + missing.stderr)
            (shared / "release.json").write_text((shared / "image.json").read_text())
            (shared / "release.json").chmod(0o644)
            duplicate = projects / "another/openmath-env"
            duplicate.mkdir(parents=True)
            multiple = openmath_probe(rootfs, projects, base, ["info"])
            self.assertNotEqual(
                multiple.returncode, 0, multiple.stdout + multiple.stderr
            )
            duplicate.rename(projects / "retired-not-openmath-env")
            accepted = openmath_probe(rootfs, projects, base, ["info"])
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)

    def test_locked_shared_packages_use_lake_paths_without_repinning(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            record = json.loads(APPROVED_LEAN_IMAGE.read_text())
            closure = json.loads((APPROVED_MATHLIB / "lake-manifest.json").read_text())
            toolchain = (APPROVED_MATHLIB / "lean-toolchain").read_text()
            reader = base / "reader"
            projects, _, _ = approval_fixture(base, personal_home=reader)
            rootfs = minimal_rootfs(base, projects=True)
            checkout = base / "checkout"
            (checkout / ".lake").mkdir(parents=True)
            (checkout / "lean-toolchain").write_text(toolchain)
            own = {
                "name": "local",
                "type": "path",
                "dir": "../local",
                "inherited": False,
            }
            mathlib = {
                "name": "mathlib",
                "type": "git",
                "url": record["repository"],
                "rev": record["revision"],
                "inherited": False,
            }
            manifest = checkout / "lake-manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "version": "1.3.0",
                        "packages": [mathlib, *closure["packages"], own],
                    }
                )
            )
            overrides = checkout / ".lake/package-overrides.json"
            overrides.write_text(
                json.dumps({"schemaVersion": "1.3.0", "packages": [own]})
            )
            original = manifest.read_bytes()
            arguments = [
                "run",
                "--env",
                "ELAN_HOME=/opt/elan",
                "--",
                "lake",
                "env",
                "lean",
                "--version",
            ]
            accepted = openmath_probe(
                rootfs,
                projects,
                checkout,
                arguments,
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
            expected = subprocess.run(
                [str(APPROVED_LEAN4RC2 / "bin/lean"), "--version"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            self.assertEqual(accepted.stdout, expected.stdout)
            result = {
                item["name"]: item
                for item in json.loads(overrides.read_text())["packages"]
            }
            self.assertEqual(result["mathlib"]["dir"], "/opt/mathlib")
            for dependency in closure["packages"]:
                self.assertEqual(
                    result[dependency["name"]]["dir"],
                    f"/opt/mathlib/.lake/packages/{dependency['name']}",
                )
            self.assertEqual(result["local"], own)
            self.assertEqual(manifest.read_bytes(), original)
            override_bytes = overrides.read_bytes()
            repeated = openmath_probe(
                rootfs,
                projects,
                checkout,
                arguments,
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertEqual(repeated.returncode, 0, repeated.stdout + repeated.stderr)
            self.assertEqual(overrides.read_bytes(), override_bytes)
            update = openmath_probe(
                rootfs,
                projects,
                checkout,
                ["run", "--env", "ELAN_HOME=/opt/elan", "--", "lake", "update"],
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertNotEqual(update.returncode, 0, update.stdout + update.stderr)
            self.assertEqual(manifest.read_bytes(), original)
            locked = json.loads(manifest.read_text())
            locked["packages"][0]["rev"] = "c" * 40
            manifest.write_text(json.dumps(locked))
            incompatible = openmath_probe(
                rootfs,
                projects,
                checkout,
                arguments,
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertNotEqual(
                incompatible.returncode, 0, incompatible.stdout + incompatible.stderr
            )
            self.assertEqual(overrides.read_bytes(), override_bytes)
            manifest.write_bytes(original)
            result["mathlib"]["dir"] = "/wrong"
            overrides.write_text(
                json.dumps(
                    {"schemaVersion": "1.3.0", "packages": list(result.values())}
                )
            )
            conflicting_bytes = overrides.read_bytes()
            conflicting = openmath_probe(
                rootfs,
                projects,
                checkout,
                arguments,
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertNotEqual(
                conflicting.returncode, 0, conflicting.stdout + conflicting.stderr
            )
            self.assertEqual(overrides.read_bytes(), conflicting_bytes)
            manifest.unlink()
            missing = openmath_probe(
                rootfs,
                projects,
                checkout,
                arguments,
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertNotEqual(missing.returncode, 0, missing.stdout + missing.stderr)

    def test_install_launchers_use_the_canonical_shared_runner(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            projects, _, _ = approval_fixture(base)
            rootfs = minimal_rootfs(base, projects=True)
            reader = base / "reader"
            installed = openmath_probe(
                rootfs,
                projects,
                base,
                ["install-launchers"],
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertEqual(
                installed.returncode, 0, installed.stdout + installed.stderr
            )
            for name in runner.OPENMATH_COMMANDS:
                self.assertEqual(
                    (reader / ".local/bin" / name).resolve(), RUNNER.resolve()
                )
            code = (
                "import json, sys\n"
                "print(json.dumps({'prefix': sys.prefix, "
                "'version_info': list(sys.version_info[:3]), "
                "'implementation': sys.implementation.name}))\n"
            )
            invoked = openmath_probe(
                rootfs,
                projects,
                base,
                ["-c", code],
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
                launcher=reader / ".local/bin/python3",
            )
            self.assertEqual(invoked.returncode, 0, invoked.stdout + invoked.stderr)
            expected = subprocess.run(
                [
                    str(
                        APPROVED_IMAGE_ROOTFS
                        / "opt/uv-python/cpython-3.14.10-linux-x86_64-gnu/bin/python3.14"
                    ),
                    "-c",
                    code,
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            observed = json.loads(invoked.stdout)
            approved = json.loads(expected.stdout)
            self.assertEqual(observed["prefix"], "/sage/.venv")
            self.assertEqual(observed["version_info"], approved["version_info"])
            self.assertEqual(observed["implementation"], approved["implementation"])

    def test_reader_cannot_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            projects, shared, _ = approval_fixture(base)
            rootfs = minimal_rootfs(base, projects=True)
            reader = base / "reader"
            completed = openmath_probe(
                rootfs,
                projects,
                base,
                ["fetch"],
                reader,
                uid=OPENMATH_WRITER_UID + 1,
            )
            self.assertNotEqual(
                completed.returncode, 0, completed.stdout + completed.stderr
            )
            self.assertIn("only the approved OpenMath image writer", completed.stderr)
            self.assertFalse((reader / ".cache").exists())
            self.assertTrue((shared / "rootfs/installed").is_file())

    def test_paranoid_check_uses_lakes_real_sandbox_without_an_image_sandbox(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            project = base / "project"
            project.mkdir()
            projects, _, _ = approval_fixture(base)
            rootfs = minimal_rootfs(base, projects=True)
            toolchain = Path(
                f"/workspace/nucleus/work/projects/{OPENMATH_PROJECT_ID}/openmath-env/rootfs"
                "/opt/elan/toolchains/leanprover--lean4---v4.37.0-rc2"
            )
            driver = project / "bin/lake"
            driver.parent.mkdir()
            driver.write_text(
                "#!/bin/sh\n"
                "{\n"
                "readlink /proc/self/ns/user\n"
                "readlink /proc/self/ns/mnt\n"
                f"readlink -f {shlex.quote(str(toolchain / 'bin/lake'))}\n"
                f"}} > {shlex.quote(str(project / 'driver-identity'))}\n"
                f"exec {shlex.quote(str(toolchain / 'bin/lake'))} \"$@\"\n"
            )
            driver.chmod(0o755)
            path = (
                f"{driver.parent}:/opt/elan/bin:/usr/local/sbin:/usr/local/bin:"
                "/usr/sbin:/usr/bin:/sbin:/bin"
            )
            write_small_export(project)
            caller = project / "caller-namespaces"
            completed = openmath_probe(
                rootfs,
                projects,
                project,
                comparator_arguments(project, path),
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
                caller_namespaces=caller,
            )
            self.assertEqual(
                completed.returncode, 0, completed.stdout + completed.stderr
            )
            report = json.loads(completed.stdout)
            self.assertEqual(report["judgement"], "accepted")
            self.assertTrue(report["sandboxed"])
            identity = (project / "driver-identity").read_text().splitlines()
            self.assertEqual(identity[:2], caller.read_text().splitlines())
            self.assertEqual(Path(identity[2]), toolchain / "bin/lake")

    def test_non_comparator_command_keeps_the_image_namespace(self):
        lean_record = json.loads(APPROVED_LEAN_IMAGE.read_text())
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            reader = base / "reader"
            projects, _, _ = approval_fixture(base, personal_home=reader)
            rootfs = minimal_rootfs(base, projects=True)
            probe = base / "probe.py"
            probe.write_text(
                "import json\n"
                "import os\n"
                "from pathlib import Path\n\n"
                "def root_options():\n"
                "    for line in Path('/proc/self/mountinfo').read_text().splitlines():\n"
                "        fields = line.split()\n"
                "        if fields[4] == '/':\n"
                "            return fields[5].split(',')\n"
                "    raise AssertionError('root mount missing')\n\n"
                "private = Path('/root/private-proof')\n"
                "private.write_text('private\\n')\n"
                "print(json.dumps({\n"
                "    'namespace': os.readlink('/proc/self/ns/mnt'),\n"
                "    'root_options': root_options(),\n"
                "    'private_content': private.read_text(),\n"
                "    'toolchain': json.loads(Path('/opt/lean-image.json').read_text())['toolchain'],\n"
                "}))\n"
            )
            caller = base / "ordinary-caller-namespaces"
            accepted = openmath_probe(
                rootfs,
                projects,
                base,
                ["run", "--", "/sage/.venv/bin/python3", "/work/probe.py"],
                reader,
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
                caller_namespaces=caller,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
            observed = json.loads(accepted.stdout)
            self.assertIn("ro", observed["root_options"])
            self.assertEqual(observed["private_content"], "private\n")
            self.assertEqual(observed["toolchain"], lean_record["toolchain"])
            self.assertNotEqual(
                observed["namespace"], caller.read_text().splitlines()[1]
            )

    def test_paranoid_check_handles_missing_run_user_with_real_bwrap(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            project = base / "project"
            project.mkdir()
            projects, _, _ = approval_fixture(base)
            rootfs = minimal_rootfs(base, projects=True)
            marker = rootfs / "var/marker"
            marker.write_text("preserve-var\n")
            self.assertFalse((rootfs / "run/user").exists())
            path = (
                "/opt/elan/bin:/usr/local/sbin:/usr/local/bin:"
                "/usr/sbin:/usr/bin:/sbin:/bin"
            )
            write_small_export(project)
            completed = openmath_probe(
                rootfs,
                projects,
                project,
                comparator_arguments(project, path),
                approved_rootfs=APPROVED_IMAGE_ROOTFS,
            )
            self.assertEqual(
                completed.returncode, 0, completed.stdout + completed.stderr
            )
            self.assertFalse((rootfs / "run/user").exists())
            self.assertEqual(marker.read_text(), "preserve-var\n")
            report = json.loads(completed.stdout)
            self.assertEqual(report["judgement"], "accepted")
            self.assertTrue(report["sandboxed"])


if __name__ == "__main__":
    unittest.main()
