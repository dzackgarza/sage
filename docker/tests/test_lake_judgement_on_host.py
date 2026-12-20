"""The lake launcher runs export-only judgements with Lake's sandbox as the only bwrap level (sage#56).

`lake check --paranoid` and `lake comparator --paranoid` start a `bwrap` sandbox for
every kernel checker. Ubuntu's `bwrap-userns-restrict` AppArmor profile denies every
child of `bwrap` the capabilities that a second `bwrap` needs, so the launcher, which
runs Lake inside the image under its own `bwrap`, made every kernel fail with
"No permissions to create a new namespace". The two judgements that read only exports
load no workspace, so the launcher runs the image's Lake on the host instead.

The image's Lake is stood in for by a script at the image's `/opt/elan/bin/lake`. It
records the user namespace it runs in and the `ELAN_HOME` it was given, then starts
`COMPARATOR_BWRAP` with the argument list of Lake's `buildSandboxArgs`
(src/lake/Lake/CLI/Check.lean, Lean v4.37.0-rc2), as `env -i`, and exits with its status.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
SCRIPT = REPOSITORY / "docker" / "sage-image.py"

LAKE = """#!{python}
import json, os, subprocess, sys
sandbox = [
    "env", "-i", os.environ["COMPARATOR_BWRAP"],
    "--ro-bind", "/", "/",
    "--tmpfs", "/home", "--tmpfs", "/root", "--tmpfs", "/run/user", "--tmpfs", "/tmp",
    "--dir", "/tmp/home", "--dev", "/dev", "--proc", "/proc", "--clearenv",
    "--tmpfs", "/run", "--tmpfs", "/var",
    "--setenv", "HOME", "/tmp/home",
    "--unshare-all", "--die-with-parent", "--new-session", "--chdir", "/",
    "--", "/bin/true",
]
status = subprocess.run(sandbox).returncode
with open({record!r}, "w") as record:
    json.dump(dict(arguments=sys.argv[1:], user_namespace=os.readlink("/proc/self/ns/user"),
                   elan_home=os.environ["ELAN_HOME"], sandbox=status), record)
sys.exit(status)
"""


def namespaces_permitted() -> bool:
    probe = subprocess.run(
        ["bwrap", "--unshare-all", "--ro-bind", "/", "/", "--", "true"],
        capture_output=True,
        check=False,
    )
    return probe.returncode == 0


requires_bwrap = pytest.mark.skipif(
    not namespaces_permitted(), reason="this host cannot start a bwrap sandbox"
)


@requires_bwrap
@pytest.mark.parametrize(
    "arguments",
    [
        ["check", "--from-export", "statement.ndjson", "--paranoid"],
        [
            "comparator", "--config", "proved.json",
            "--challenge-from-export", "proved.ndjson",
            "--solution-from-export", "solution.ndjson", "--paranoid",
        ],
    ],
    ids=["check", "comparator"],
)
def test_an_export_judgement_runs_the_image_lake_on_the_host(tmp_path, arguments):
    cache = tmp_path / "cache" / "sage-image"
    elan = cache / "rootfs" / "opt" / "elan"
    (elan / "bin").mkdir(parents=True)
    (cache / "image.json").write_text("{}\n", encoding="utf-8")
    record = tmp_path / "lake.json"
    lake = elan / "bin" / "lake"
    lake.write_text(LAKE.format(python=sys.executable, record=str(record)), encoding="utf-8")
    lake.chmod(0o755)
    launcher = tmp_path / "bin" / "lake"
    launcher.parent.mkdir()
    launcher.symlink_to(SCRIPT)

    completed = subprocess.run(
        [str(launcher), *arguments],
        cwd=tmp_path,
        env={**os.environ, "XDG_CACHE_HOME": str(tmp_path / "cache")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    ran = json.loads(record.read_text(encoding="utf-8"))
    assert ran == {
        "arguments": arguments,
        "user_namespace": os.readlink("/proc/self/ns/user"),
        "elan_home": str(elan),
        "sandbox": 0,
    }
