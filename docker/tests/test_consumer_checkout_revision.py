"""A consumer job's sage-extensions checkout names its own revision in the container (sage#43).

The runner makes the checkout as the uid of the host runner, and the job's container runs as
root. git refuses a repository that another user owns ("dubious ownership"), so
`sage_extensions.timing.current_commit` finds no checkout and each timed stage of the job
stops. This test runs the job's own `git config` steps before its install and the install,
on a checkout that another uid owns, in the published image, and then asks for the revision.

A revision says which tree a module came from only when the candidate trees hold different
commits: the image ships the sage-extensions commit its build resolved, and the job installs
one checked out from the repository. The fixture reads both, and reads the module again from
the image's own checkout, so a consumer import and a shipped one answer differently.

    SAGE_IMAGE=<image reference> pytest docker/tests/test_consumer_checkout_revision.py
    CONSUMER_WORKFLOW=<pre-fix workflow> SAGE_IMAGE=... pytest ...
"""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPOSITORY = Path(__file__).resolve().parents[2]
WORKFLOW = Path(
    os.environ.get(
        "CONSUMER_WORKFLOW", REPOSITORY / ".github" / "workflows" / "research-environment-image.yml"
    )
)
INSTALL = "Install the checked-out sage-extensions source"
VERIFY_RECORD = "Verify the stage record names the checkout the job installed"
SHIPPED = "/repos/sage-extensions"
OTHER = "/__w/other/sage-extensions"
WORKSPACE = "/__w/sage/sage"
RUNNER_UID = "1001"
TIMED_STAGE = (
    "/sage/.venv/bin/python -c "
    "'import sage_extensions.timing as timing; entering = timing.stage(\"fixture stage\", "
    "\"the checkout this record is written in\"); entering.__enter__(); "
    "entering.__exit__(None, None, None)'"
)


def jobs_installing_the_checkout() -> dict[str, list[dict[str, str]]]:
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    found = {
        name: definition["steps"]
        for name, definition in jobs.items()
        if any(step.get("name") == INSTALL for step in definition.get("steps", []))
    }
    assert found, f"no job of {WORKFLOW} has the step {INSTALL!r}"
    return found


def git_configuration_and_install(steps: list[dict[str, str]]) -> list[str]:
    install = next(index for index, step in enumerate(steps) if step.get("name") == INSTALL)
    blocks = [
        step["run"]
        for step in steps[:install]
        if "run" in step and step["run"].lstrip().startswith("git config")
    ]
    blocks.append(steps[install]["run"])
    assert all("${{" not in block for block in blocks), blocks
    return blocks


def revision_after(blocks: list[str]) -> subprocess.CompletedProcess:
    image = os.environ.get("SAGE_IMAGE")
    assert image, "SAGE_IMAGE names the published image this test runs the steps in"
    script = "\n".join(
        [
            "set -eu",
            f"mkdir -p {os.path.dirname(WORKSPACE)} \"$HOME\"",
            f"cp -a {SHIPPED} {WORKSPACE}",
            f"chown -R {RUNNER_UID}:{RUNNER_UID} {WORKSPACE}",
            f"cd {WORKSPACE}",
            *blocks,
            f"echo shipped $(git -c safe.directory='*' -C {SHIPPED} rev-parse HEAD)",
            f"echo consumer $(git -c safe.directory='*' -C {WORKSPACE} rev-parse HEAD)",
            "/sage/.venv/bin/python -c 'import sage_extensions; "
            "from sage_extensions.timing import current_commit; "
            "print(\"module\", sage_extensions.__file__); print(\"emitted\", current_commit())'",
            # The same call, reading the library out of the image's own checkout: when that
            # checkout holds the module it must answer with the image's revision, which is what
            # a shipped import of the consumer job would answer instead of the consumer's.
            f"if [ -e {SHIPPED}/src/sage_extensions/timing.py ]; then "
            f"PYTHONPATH={SHIPPED}/src /sage/.venv/bin/python -c "
            "'from sage_extensions.timing import current_commit; "
            "print(\"shipped-emitted\", current_commit())'; "
            'else echo "shipped-emitted not-shipped"; fi',
        ]
    )
    return subprocess.run(
        [
            "docker", "run", "--rm", "-u", "0",
            "-e", "HOME=/github/home", "-e", f"GITHUB_WORKSPACE={WORKSPACE}",
            image, "bash", "-c", script,
        ],
        capture_output=True, text=True, timeout=600, check=False,
    )


def reported(stdout: str) -> dict[str, str]:
    """The named values the container printed, one per line as ``name value``."""
    said = {}
    for line in stdout.splitlines():
        name, _, value = line.partition(" ")
        if name in {"module", "emitted", "shipped-emitted", "shipped", "consumer"}:
            said[name] = value.strip()
    return said


def verdicts(stdout: str) -> dict[str, str]:
    """The exit statuses the container printed, one per line as ``name=status``."""
    said = {}
    for line in stdout.splitlines():
        name, equal, status = line.partition("=")
        if equal and name in {"naming", "absent", "another"}:
            said[name] = status
    return said


def the_record_verification() -> str:
    """The step of the workflow that compares the stage record with the checkout."""
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    found = [
        step["run"]
        for job in jobs.values()
        for step in job.get("steps", [])
        if step.get("name") == VERIFY_RECORD
    ]
    assert found, f"no job of {WORKFLOW} has the step {VERIFY_RECORD!r}"
    assert "${{" not in found[0], found[0]
    return found[0]


def consumer_checkout() -> list[str]:
    """Shell lines that put the workspace at a real commit the image does not ship.

    The job checks out the repository's main branch; the image ships the commit its own build
    resolved, hours earlier. When the image already ships that commit, the one before it is
    still a commit of this repository, and still not the image's.
    """
    return [
        f"consumer=$(git -c safe.directory='*' -C {WORKSPACE} rev-parse origin/main)",
        f"shipped=$(git -c safe.directory='*' -C {SHIPPED} rev-parse HEAD)",
        "[ \"$consumer\" != \"$shipped\" ] || "
        f"consumer=$(git -c safe.directory='*' -C {WORKSPACE} rev-parse \"$shipped~1\")",
        f"git -c safe.directory='*' -C {WORKSPACE} checkout --quiet --detach \"$consumer\"",
    ]


def record_verdicts(block: str) -> subprocess.CompletedProcess:
    """The verification's exit status for a record that names the checkout, none, and another."""
    image = os.environ.get("SAGE_IMAGE")
    assert image, "SAGE_IMAGE names the published image this test runs the steps in"
    script = "\n".join(
        [
            "set -eu",
            f"mkdir -p {os.path.dirname(WORKSPACE)} {os.path.dirname(OTHER)} \"$HOME\"",
            f"cp -a {SHIPPED} {WORKSPACE}",
            f"cp -a {SHIPPED} {OTHER}",
            *consumer_checkout(),
            # A stage record the library writes in each checkout, each naming that checkout's
            # own commit: the consumer's, and the image's, which the consumer one does not hold.
            f"PYTHONPATH={WORKSPACE}/src {TIMED_STAGE}",
            f"PYTHONPATH={OTHER}/src {TIMED_STAGE}",
            "cat > /tmp/verify <<'VERIFICATION'",
            block,
            "VERIFICATION",
            "set +e",
            f"GITHUB_WORKSPACE={WORKSPACE} bash /tmp/verify; echo \"naming=$?\"",
            f"rm -rf {WORKSPACE}/.timings; GITHUB_WORKSPACE={WORKSPACE} bash /tmp/verify; echo \"absent=$?\"",
            f"mkdir -p {WORKSPACE}/.timings",
            f"cp {OTHER}/.timings/stages-*.jsonl {WORKSPACE}/.timings/",
            f"GITHUB_WORKSPACE={WORKSPACE} bash /tmp/verify; echo \"another=$?\"",
        ]
    )
    return subprocess.run(
        [
            "docker", "run", "--rm", "-u", "0",
            "-e", "HOME=/github/home",
            image, "bash", "-c", script,
        ],
        capture_output=True, text=True, timeout=600, check=False,
    )


@pytest.mark.parametrize("job", sorted(jobs_installing_the_checkout()))
def test_the_installed_checkout_names_its_head(job: str) -> None:
    finished = revision_after(git_configuration_and_install(jobs_installing_the_checkout()[job]))
    said = reported(finished.stdout)
    assert said["consumer"] != said["shipped"], (
        f"{job} installed a checkout at the commit the image ships ({said['shipped']}), so the "
        f"revision it asks for cannot say which of the two trees the import came from: {said}"
    )
    assert finished.returncode == 0, finished.stderr[-3000:]
    assert said["module"].startswith(f"{WORKSPACE}/src/sage_extensions/"), said
    assert said["emitted"] == said["consumer"], said
    # The image's checkout answers with its own revision, or it does not carry the module at
    # all -- and then a shipped import fails instead of answering with the consumer's revision.
    assert said["shipped-emitted"] in {said["shipped"], "not-shipped"}, said


def test_the_stage_record_names_the_checkout_the_job_installed() -> None:
    finished = record_verdicts(the_record_verification())
    assert finished.returncode == 0, finished.stderr[-3000:]
    said = verdicts(finished.stdout)
    assert said["naming"] == "0", finished.stdout[-3000:]
    assert said["absent"] != "0", finished.stdout[-3000:]
    assert said["another"] != "0", finished.stdout[-3000:]
