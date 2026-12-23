"""Exercise the published image's Lake checks and their failure diagnostics."""

import os
import subprocess


def check_image(*options: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [
            "docker", "run", "--rm", "-e", "EXPECTED_MATHLIB_REVISION", *options,
            os.environ["SAGE_IMAGE"], "/sage/.venv/bin/python",
            "/sage/docker/check-lean-environment.py",
        ],
        capture_output=True, text=True, check=False,
    )
    print(result.stdout)
    print(result.stderr)
    return result


def test_a_checkout_resolved_at_the_shared_project_passes():
    result = check_image()
    assert result.returncode == 0
    revision = os.environ["EXPECTED_MATHLIB_REVISION"]
    assert f"Mathlib record revision={revision}; shared project HEAD={revision}" in result.stdout
    assert f"against Mathlib {revision}: exit 0" in result.stdout
    assert "import Mathlib in /repos/" in result.stdout


def test_a_checkout_that_does_not_build_fails_naming_the_checkout_and_the_revision():
    checkout = "/repos/lean-cas-dsl"
    result = check_image("--tmpfs", f"{checkout}/.lake/build:ro")
    assert result.returncode != 0
    revision = os.environ["EXPECTED_MATHLIB_REVISION"]
    assert f"{checkout} does not build against Mathlib {revision}" in result.stderr
    assert "lake build" in result.stderr
    assert "Read-only file system" in result.stderr or "read-only file system" in result.stderr
