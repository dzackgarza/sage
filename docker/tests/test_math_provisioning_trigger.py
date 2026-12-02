"""Math-package provisioning changes must publish a new research image (sage#48)."""

from pathlib import Path

import yaml


def test_math_provisioning_changes_trigger_image_publication():
    workflow = Path(__file__).resolve().parents[2] / ".github/workflows/research-environment-image.yml"
    push = yaml.safe_load(workflow.read_text(encoding="utf-8"))["on"]["push"]
    assert "develop" in push["branches"]
    assert "docker/provision-math-packages.sh" in push["paths"]


def test_native_downloader_inputs_trigger_image_publication():
    workflow = Path(__file__).resolve().parents[2] / ".github/workflows/research-environment-image.yml"
    paths = yaml.safe_load(workflow.read_text(encoding="utf-8"))["on"]["push"]["paths"]
    assert ".upstream.d/**" in paths
    assert "build/**" in paths
