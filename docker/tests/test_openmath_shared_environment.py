import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


RUNNER = Path(__file__).resolve().parents[1] / "sage-image.py"
spec = importlib.util.spec_from_file_location("sage_image", RUNNER)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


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
            approved = {"image": runner.IMAGE, "manifest": "sha256:" + "a" * 64,
                        "config": "sha256:" + "b" * 64, "revision": "c" * 40}
            (shared / "image.json").write_text(json.dumps(approved))
            (shared / "image.json").chmod(0o644)
            (private / "image.json").write_text(json.dumps({**approved, "manifest": "sha256:" + "d" * 64}))
            with (patch.object(runner, "OPENMATH_PROJECTS", projects, create=True),
                  patch.object(runner, "OPENMATH_CACHE", shared, create=True),
                  patch.object(runner, "OPENMATH_WRITER_UID", os.getuid(), create=True),
                  patch.object(runner, "CACHE", private)):
                with self.assertRaisesRegex(SystemExit, "approved release"):
                    runner.main(["info"])
                (shared / "release.json").write_text(json.dumps(approved))
                (shared / "release.json").chmod(0o644)
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(runner.main(["info"]), 0)
                self.assertEqual(json.loads(output.getvalue())["manifest"], approved["manifest"])
                (shared / "image.json").write_text(json.dumps({**approved, "manifest": "sha256:" + "d" * 64}))
                with self.assertRaisesRegex(SystemExit, "approved release"):
                    runner.main(["info"])
                self.assertEqual(json.loads((private / "image.json").read_text())["manifest"], "sha256:" + "d" * 64)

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
            mathlib = {"name": "mathlib", "type": "git", "url": url, "rev": "a" * 40, "inherited": False}
            batteries = {"name": "batteries", "type": "git", "url": "https://github.com/leanprover-community/batteries", "rev": "b" * 40, "inherited": True}
            own = {"name": "local", "type": "path", "dir": "../local", "inherited": False}
            record = {"project": "/opt/mathlib", "repository": url, "revision": mathlib["rev"], "master_head_at_resolution": mathlib["rev"], "toolchain": toolchain}
            (root / "opt/lean-image.json").write_text(json.dumps(record))
            (project / "lean-toolchain").write_text(toolchain)
            (project / "lake-manifest.json").write_text(json.dumps({"version": "1.3.0", "packages": [batteries]}))
            (checkout / "lean-toolchain").write_text(toolchain)
            manifest = checkout / "lake-manifest.json"
            locked = {"version": "1.3.0", "packages": [mathlib, batteries, own]}
            manifest.write_text(json.dumps(locked))
            overrides = checkout / ".lake/package-overrides.json"
            overrides.write_text(json.dumps({"schemaVersion": "1.3.0", "packages": [own]}))
            original = manifest.read_bytes()
            self.assertEqual(runner.shared_packages(root, checkout), ["mathlib", "batteries"])
            result = {item["name"]: item for item in json.loads(overrides.read_text())["packages"]}
            self.assertEqual(result["mathlib"]["dir"], "/opt/mathlib")
            self.assertEqual(result["batteries"]["dir"], "/opt/mathlib/.lake/packages/batteries")
            self.assertEqual(result["local"], own)
            self.assertEqual(manifest.read_bytes(), original)
            override_bytes = overrides.read_bytes()
            self.assertEqual(runner.shared_packages(root, checkout), ["mathlib", "batteries"])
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
            overrides.write_text(json.dumps({"schemaVersion": "1.3.0", "packages": list(result.values())}))
            with self.assertRaisesRegex(SystemExit, "conflicting"):
                runner.shared_packages(root, checkout)
            manifest.unlink()
            with self.assertRaisesRegex(SystemExit, "manifest"):
                runner.shared_packages(root, checkout)

    def test_reader_cannot_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            with (patch.object(runner, "OPENMATH_PROJECTS", base),
                  patch.object(runner, "OPENMATH_CACHE", base / "uncreated"),
                  patch.object(runner, "OPENMATH_WRITER_UID", os.getuid() + 1),
                  patch.object(runner, "CACHE", base / "private")):
                with self.assertRaisesRegex(SystemExit, "only the approved OpenMath image writer"):
                    runner.main(["fetch"])
                self.assertFalse((base / "uncreated").exists())
                self.assertFalse((base / "private").exists())


if __name__ == "__main__":
    unittest.main()
