#!/usr/bin/env python3

import os
import shutil
import sys


def main() -> None:
    arguments = sys.argv[1:]
    if arguments[:3] != ["--ro-bind", "/", "/"]:
        raise SystemExit("Lake's initial read-only root bind is required")
    executable = shutil.which("bwrap")
    if executable is None:
        raise SystemExit("bubblewrap is required for Lake's comparator sandbox")
    os.execv(
        executable,
        [executable, *arguments[:3], "--tmpfs", "/run", *arguments[3:]],
    )


if __name__ == "__main__":
    main()
