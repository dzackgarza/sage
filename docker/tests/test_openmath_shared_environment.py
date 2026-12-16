import contextlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


RUNNER = Path(__file__).resolve().parents[1] / "sage-image.py"
SMALL_EXPORT = Path(__file__).resolve().parent / "fixtures" / "sandbox-boundary.ndjson"
spec = importlib.util.spec_from_file_location("sage_image", RUNNER)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def write_small_export(project):
    (project / "lakefile.toml").write_text(
        'name = "sandbox_boundary"\ndefaultTargets = ["SandboxBoundary"]\n\n[[lean_lib]]\nname = "SandboxBoundary"\n'
    )
    (project / "lake-manifest.json").write_text('{"version":"1.3.0","packages":[]}\n')
    (project / "SandboxBoundary.lean").write_text(
        "theorem two_plus_two : 2 + 2 = 4 := by decide\n"
    )
    (project / "statement.ndjson").write_bytes(SMALL_EXPORT.read_bytes())


class OpenMathSharedEnvironmentTest(unittest.TestCase):
    def test_info_requires_the_approved_shared_release_not_a_private_stamp(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            projects = base / "projects"
            shared = projects / "writer" / "openmath-env"
            (shared / "rootfs").mkdir(parents=True)
            (shared / "rootfs" / "installed").touch()
            shared.chmod(0o755)
            (shared / "rootfs").chmod(0o755)
            private = base / "private"
            private.mkdir()
            approved = {
                "image": runner.IMAGE,
                "manifest": "sha256:" + "a" * 64,
                "config": "sha256:" + "b" * 64,
                "revision": "c" * 40,
            }
            (shared / "image.json").write_text(json.dumps(approved))
            (shared / "image.json").chmod(0o644)
            (private / "image.json").write_text(
                json.dumps({**approved, "manifest": "sha256:" + "d" * 64})
            )
            with (
                patch.object(runner, "OPENMATH_PROJECTS", projects, create=True),
                patch.object(runner, "OPENMATH_CACHE", shared, create=True),
                patch.object(runner, "OPENMATH_WRITER_UID", os.getuid(), create=True),
                patch.object(runner, "CACHE", private),
            ):
                with self.assertRaisesRegex(SystemExit, "approved release"):
                    runner.main(["info"])
                (shared / "release.json").write_text(json.dumps(approved))
                (shared / "release.json").chmod(0o644)
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(runner.main(["info"]), 0)
                self.assertEqual(
                    json.loads(output.getvalue())["manifest"], approved["manifest"]
                )
                (shared / "image.json").write_text(
                    json.dumps({**approved, "manifest": "sha256:" + "d" * 64})
                )
                with self.assertRaisesRegex(SystemExit, "approved release"):
                    runner.main(["info"])
                self.assertEqual(
                    json.loads((private / "image.json").read_text())["manifest"],
                    "sha256:" + "d" * 64,
                )

    def test_locked_shared_packages_use_lake_paths_without_repinning(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "rootfs"
            project = root / "opt/mathlib"
            dependency = project / ".lake/packages/batteries"
            dependency.mkdir(parents=True)
            checkout = base / "worktree"
            (checkout / ".lake").mkdir(parents=True)
            toolchain = "leanprover/lean4:v4.37.0-rc2"
            url = "https://github.com/leanprover-community/mathlib4"
            mathlib = {
                "name": "mathlib",
                "type": "git",
                "url": url,
                "rev": "a" * 40,
                "inherited": False,
            }
            batteries = {
                "name": "batteries",
                "type": "git",
                "url": "https://github.com/leanprover-community/batteries",
                "rev": "b" * 40,
                "inherited": True,
            }
            own = {
                "name": "local",
                "type": "path",
                "dir": "../local",
                "inherited": False,
            }
            record = {
                "project": "/opt/mathlib",
                "repository": url,
                "revision": mathlib["rev"],
                "master_head_at_resolution": mathlib["rev"],
                "toolchain": toolchain,
            }
            (root / "opt/lean-image.json").write_text(json.dumps(record))
            (project / "lean-toolchain").write_text(toolchain)
            (project / "lake-manifest.json").write_text(
                json.dumps({"version": "1.3.0", "packages": [batteries]})
            )
            (checkout / "lean-toolchain").write_text(toolchain)
            manifest = checkout / "lake-manifest.json"
            locked = {"version": "1.3.0", "packages": [mathlib, batteries, own]}
            manifest.write_text(json.dumps(locked))
            overrides = checkout / ".lake/package-overrides.json"
            overrides.write_text(
                json.dumps({"schemaVersion": "1.3.0", "packages": [own]})
            )
            original = manifest.read_bytes()
            self.assertEqual(
                runner.shared_packages(root, checkout), ["mathlib", "batteries"]
            )
            result = {
                item["name"]: item
                for item in json.loads(overrides.read_text())["packages"]
            }
            self.assertEqual(result["mathlib"]["dir"], "/opt/mathlib")
            self.assertEqual(
                result["batteries"]["dir"], "/opt/mathlib/.lake/packages/batteries"
            )
            self.assertEqual(result["local"], own)
            self.assertEqual(manifest.read_bytes(), original)
            override_bytes = overrides.read_bytes()
            self.assertEqual(
                runner.shared_packages(root, checkout), ["mathlib", "batteries"]
            )
            self.assertEqual(overrides.read_bytes(), override_bytes)
            with self.assertRaisesRegex(SystemExit, "update"):
                runner.shared_packages(root, checkout, update=True)
            locked["packages"][0]["rev"] = "c" * 40
            manifest.write_text(json.dumps(locked))
            with self.assertRaisesRegex(SystemExit, "incompatible"):
                runner.shared_packages(root, checkout)
            self.assertEqual(overrides.read_bytes(), override_bytes)
            manifest.write_bytes(original)
            result["mathlib"]["dir"] = "/wrong"
            overrides.write_text(
                json.dumps(
                    {"schemaVersion": "1.3.0", "packages": list(result.values())}
                )
            )
            with self.assertRaisesRegex(SystemExit, "conflicting"):
                runner.shared_packages(root, checkout)
            manifest.unlink()
            with self.assertRaisesRegex(SystemExit, "manifest"):
                runner.shared_packages(root, checkout)

    def test_reader_cannot_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            with (
                patch.object(runner, "OPENMATH_PROJECTS", base),
                patch.object(runner, "OPENMATH_CACHE", base / "uncreated"),
                patch.object(runner, "OPENMATH_WRITER_UID", os.getuid() + 1),
                patch.object(runner, "CACHE", base / "private"),
            ):
                with self.assertRaisesRegex(
                    SystemExit, "only the approved OpenMath image writer"
                ):
                    runner.main(["fetch"])
                self.assertFalse((base / "uncreated").exists())
                self.assertFalse((base / "private").exists())

    def test_paranoid_check_uses_lakes_real_sandbox_without_an_image_sandbox(self):
        toolchain = Path.home() / ".elan/toolchains/leanprover--lean4---v4.37.0-rc2"
        self.assertTrue(toolchain.is_dir(), toolchain)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            project = base / "project"
            project.mkdir()
            rootfs = base / "rootfs"
            (rootfs / "work").mkdir(parents=True)
            (rootfs / "var").mkdir()
            (rootfs / "run/user").mkdir(parents=True)
            driver = project / "bin/lake"
            driver.parent.mkdir()
            driver.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n%s\\n' \"$(readlink /proc/self/ns/user)\" "
                f"\"$(readlink /proc/self/ns/mnt)\" > {shlex.quote(str(project / 'driver-namespaces'))}\n"
                f"exec {shlex.quote(str(toolchain / 'bin/lake'))} \"$@\"\n"
            )
            driver.chmod(0o755)
            path = f"{driver.parent}:{toolchain / 'bin'}:/usr/local/bin:/usr/bin:/bin"
            write_small_export(project)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(RUNNER),
                    "--rootfs",
                    str(rootfs),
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
                    "/home:/home",
                    "--bind",
                    "/run:/run",
                    "--bind",
                    f"{project}:{project}",
                    "--chdir",
                    "/work",
                    "--env",
                    f"PATH={path}",
                    "--",
                    "lake",
                    "check",
                    "--from-export",
                    "statement.ndjson",
                    "--paranoid",
                    "--json",
                ],
                cwd=project,
                capture_output=True,
                text=True,
                timeout=55,
                check=False,
            )
            self.assertEqual(
                completed.returncode, 0, completed.stdout + completed.stderr
            )
            report = json.loads(completed.stdout)
            self.assertEqual(report["judgement"], "accepted")
            self.assertTrue(report["sandboxed"])
            driver_namespaces = (project / "driver-namespaces").read_text().splitlines()
            self.assertEqual(
                driver_namespaces,
                [os.readlink("/proc/self/ns/user"), os.readlink("/proc/self/ns/mnt")],
            )

    def test_paranoid_check_handles_missing_run_user_with_real_bwrap(self):
        toolchain = Path.home() / ".elan/toolchains/leanprover--lean4---v4.37.0-rc2"
        self.assertTrue(toolchain.is_dir(), toolchain)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            project = base / "project"
            project.mkdir()
            rootfs = base / "rootfs"
            (rootfs / "work").mkdir(parents=True)
            (rootfs / "var").mkdir()
            (rootfs / "run").mkdir()
            for mount_point in (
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
                (rootfs / mount_point).mkdir()
            (rootfs / "home" / Path.home().name).mkdir()
            marker = rootfs / "var/marker"
            marker.write_text("preserve-var\n")
            self.assertFalse((rootfs / "run/user").exists())
            home = base / "reader-home"
            home.mkdir()
            path = f"{toolchain / 'bin'}:/usr/local/bin:/usr/bin:/bin"
            write_small_export(project)
            launcher = project / "sage-image.py"
            launcher.write_bytes(RUNNER.read_bytes())
            launcher.chmod(0o755)
            completed = subprocess.run(
                [
                    "bwrap",
                    "--ro-bind",
                    str(rootfs),
                    "/",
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
                    "--bind",
                    str(Path.home()),
                    str(Path.home()),
                    "--bind",
                    str(project),
                    "/work",
                    "--bind",
                    str(home),
                    "/root",
                    "--proc",
                    "/proc",
                    "--dev",
                    "/dev",
                    "--tmpfs",
                    "/tmp",
                    "--chdir",
                    "/work",
                    "--setenv",
                    "PATH",
                    path,
                    "--",
                    "/usr/bin/python3",
                    "/work/sage-image.py",
                    "--rootfs",
                    "/",
                    "run",
                    "--env",
                    f"PATH={path}",
                    "--",
                    "lake",
                    "check",
                    "--from-export",
                    "statement.ndjson",
                    "--paranoid",
                    "--json",
                ],
                cwd=project,
                capture_output=True,
                text=True,
                timeout=55,
                check=False,
            )
            self.assertEqual(
                completed.returncode, 0, completed.stdout + completed.stderr
            )
            self.assertTrue((rootfs / "run/user").exists() is False)
            self.assertEqual(marker.read_text(), "preserve-var\n")
            report = json.loads(completed.stdout)
            self.assertEqual(report["judgement"], "accepted")
            self.assertTrue(report["sandboxed"])


if __name__ == "__main__":
    unittest.main()
