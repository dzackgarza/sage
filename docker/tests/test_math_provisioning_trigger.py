"""The research image is published on a schedule or by dispatch, never by a push (sage#58)."""

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/research-environment-image.yml"


def test_image_publication_runs_on_a_schedule_and_by_dispatch():
    triggers = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["on"]
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert [set(entry) for entry in triggers["schedule"]] == [{"cron"}]


def test_a_scheduled_run_publishes_the_develop_tag_from_the_develop_head():
    publish = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["publish"]
    steps = {step.get("id") or step.get("name"): step for step in publish["steps"]}
    assert publish["if"] == "inputs.image == ''"
    assert "github.ref == 'refs/heads/develop'" in steps["Check out the complete Sage build context"]["with"]["ref"]
    assert "github.ref == 'refs/heads/develop'" in steps["image-tag"]["env"]["IS_DEVELOP"]
