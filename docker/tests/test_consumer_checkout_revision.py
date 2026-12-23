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
REPRODUCE = "Reproduce the stage-1"
VERIFY = "<<'VERIFY'"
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
            *consumer_checkout(),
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
        if equal and name in {"fresh", "empty", "reused", "untimed", "another"}:
            said[name] = status
    return said


def the_record_verification() -> str:
    """The step text that checks the stage records this run wrote before comparing output."""
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    runs = [
        step["run"]
        for step in jobs["consumer-records"]["steps"]
        if step.get("name", "").startswith(REPRODUCE)
    ]
    assert runs, f"no step of consumer-records starts with {REPRODUCE!r}"
    bodies = []
    for run in runs:
        assert VERIFY in run, f"the step whose run starts {run[:40]!r} verifies no stage record"
        assert run.index(VERIFY) < run.index("<<'COMPARE'"), (
            "the stage record is verified after the output comparison, not before it"
        )
        assert "/tmp/${record}.seen" in run, (
            "the step does not record which stage files were there before the script ran, so a "
            "record from an earlier run could answer for this one"
        )
        body = run.split(VERIFY, 1)[1].split("\n", 1)[1].split("\nVERIFY\n", 1)[0]
        bodies.append(body)
    assert len(set(bodies)) == 1, "the two record steps verify the stage record differently"
    return bodies[0] + "\n"


def the_record_comparison() -> str:
    """The `COMPARE` body the consumer-records steps run on each reproduced record."""
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    runs = [
        step["run"]
        for step in jobs["consumer-records"]["steps"]
        if step.get("name", "").startswith(REPRODUCE)
    ]
    bodies = []
    for run in runs:
        assert "<<'COMPARE'" in run, f"the step whose run starts {run[:40]!r} compares no record"
        body = run.split("<<'COMPARE'", 1)[1].split("\n", 1)[1].split("\nCOMPARE\n", 1)[0]
        bodies.append(body)
    assert len(set(bodies)) == 1, "the two record steps compare records differently"
    return bodies[0] + "\n"


def consumer_checkout() -> list[str]:
    """Shell lines that put the workspace at a real commit the image does not ship.

    The job checks out the repository's main branch; the image ships the commit its own build
    resolved, hours earlier. When the image already ships that commit, the one before it is
    still a commit of this repository, and still not the image's. A blobless clone fetches the
    blobs the checkout needs from the remote, as the job's own checkout does.
    """
    return [
        f"consumer=$(git -c safe.directory='*' -C {WORKSPACE} rev-parse origin/main)",
        f"shipped=$(git -c safe.directory='*' -C {SHIPPED} rev-parse HEAD)",
        "[ \"$consumer\" != \"$shipped\" ] || "
        f"consumer=$(git -c safe.directory='*' -C {WORKSPACE} rev-parse \"$shipped~1\")",
        f"git -c safe.directory='*' -C {WORKSPACE} checkout --quiet --detach \"$consumer\"",
    ]


def one_real_record(verification: str, comparison: str) -> subprocess.CompletedProcess:
    """The workflow's own steps over the one record its timed stage is the acceptance for."""
    image = os.environ.get("SAGE_IMAGE")
    assert image, "SAGE_IMAGE names the published image this test runs the steps in"
    blocks = git_configuration_and_install(jobs_installing_the_checkout()["consumer-records"])
    script = "\n".join(
        [
            "set -eu",
            f"mkdir -p {os.path.dirname(WORKSPACE)} \"$HOME\"",
            f"cp -a {SHIPPED} {WORKSPACE}",
            *consumer_checkout(),
            f"chown -R {RUNNER_UID}:{RUNNER_UID} {WORKSPACE}",
            f"cd {WORKSPACE}",
            *blocks,
            "checkout=/repos/research",
            "record=coble_TEn-dictionaries",
            'before="/tmp/${record}.seen"',
            'ls "${GITHUB_WORKSPACE}"/.timings/stages-*.jsonl 2>/dev/null > "${before}" || true',
            'PYTHONPATH="${checkout}/src" \\',
            '  /sage/.venv/bin/python "${checkout}/computations/reports/${record}.py" '
            '> "/tmp/${record}.out" 2>&1',
            "cat > /tmp/verify.py <<'VERIFICATION'",
            verification,
            "VERIFICATION",
            f"/sage/.venv/bin/python /tmp/verify.py {WORKSPACE} \"${{record}}\" \"${{before}}\"",
            "cat > /tmp/compare.py <<'COMPARISON'",
            comparison,
            "COMPARISON",
            "/sage/.venv/bin/python /tmp/compare.py "
            '"/repos/research/computations/reports/${record}-run.txt" "/tmp/${record}.out" '
            '"${record}"',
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


def record_verdicts(block: str) -> subprocess.CompletedProcess:
    """The verification's status for a fresh record, a reused one, an untimed record, another."""
    image = os.environ.get("SAGE_IMAGE")
    assert image, "SAGE_IMAGE names the published image this test runs the steps in"
    script = "\n".join(
        [
            "set -eu",
            f"mkdir -p {os.path.dirname(WORKSPACE)} {os.path.dirname(OTHER)} \"$HOME\"",
            f"cp -a {SHIPPED} {WORKSPACE}",
            f"cp -a {SHIPPED} {OTHER}",
            *consumer_checkout(),
            f"git -c safe.directory='*' -C {OTHER} checkout --quiet --detach "
            f"\"$(git -c safe.directory='*' -C {OTHER} rev-parse \"$consumer~1\")\"",
            # One stage record the library writes in each checkout, each naming that checkout's
            # own commit: the consumer's, and the commit before it.
            f"PYTHONPATH={WORKSPACE}/src {TIMED_STAGE}",
            f"PYTHONPATH={OTHER}/src {TIMED_STAGE}",
            "cat > /tmp/verify.py <<'VERIFICATION'",
            block,
            "VERIFICATION",
            "set +e",
            ": > /tmp/nothing.seen",
            f"/sage/.venv/bin/python /tmp/verify.py {WORKSPACE} "
            f"coble_TEn-dictionaries /tmp/nothing.seen; echo \"fresh=$?\"",
            f"rm -rf {WORKSPACE}/.timings",
            f"mkdir -p {WORKSPACE}/.timings",
            'head="$(git -c safe.directory=\'*\' -C ' + WORKSPACE + ' rev-parse HEAD)"',
            f": > {WORKSPACE}/.timings/stages-${{head:0:12}}-20260101T000000000000Z-1.jsonl",
            "/sage/.venv/bin/python /tmp/verify.py "
            f"{WORKSPACE} coble_TEn-dictionaries /tmp/nothing.seen; echo \"empty=$?\"",
            f"ls {WORKSPACE}/.timings/stages-*.jsonl > /tmp/all.seen",
            f"/sage/.venv/bin/python /tmp/verify.py {WORKSPACE} "
            f"coble_TEn-dictionaries /tmp/all.seen; echo \"reused=$?\"",
            f"/sage/.venv/bin/python /tmp/verify.py {WORKSPACE} "
            f"coble_isotropic_orbits /tmp/all.seen; echo \"untimed=$?\"",
            f"rm -rf {WORKSPACE}/.timings",
            f"mkdir -p {WORKSPACE}/.timings",
            f"cp {OTHER}/.timings/stages-*.jsonl {WORKSPACE}/.timings/",
            f"/sage/.venv/bin/python /tmp/verify.py {WORKSPACE} "
            f"coble_TEn-dictionaries /tmp/nothing.seen; echo \"another=$?\"",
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
    print(finished.stdout.strip())


def test_the_record_the_job_reproduces_names_the_checkout() -> None:
    verification = the_record_verification()
    finished = one_real_record(verification, the_record_comparison())
    assert finished.returncode == 0, finished.stdout[-3000:] + finished.stderr[-3000:]
    print(finished.stdout.strip())


def test_the_stage_record_names_the_checkout_the_job_installed() -> None:
    finished = record_verdicts(the_record_verification())
    assert finished.returncode == 0, finished.stderr[-3000:]
    said = verdicts(finished.stdout)
    assert said["fresh"] == "0", finished.stdout[-3000:]
    assert said["empty"] != "0", finished.stdout[-3000:]
    assert said["reused"] != "0", finished.stdout[-3000:]
    assert said["untimed"] == "0", finished.stdout[-3000:]
    assert said["another"] != "0", finished.stdout[-3000:]
    print(finished.stdout.strip())
