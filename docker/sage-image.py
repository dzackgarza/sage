#!/usr/bin/env python3
"""Run the published research image on a host without a container runtime.

The environment these repositories write Sage against is the image
``ghcr.io/dzackgarza/sage``: this tree with CPython 3.14, GAP, Julia/Oscar,
Macaulay2, Singular and Lean.  A container image is a filesystem and a
process, so a host that cannot run Docker, chroot or PRoot can still use it:
this script fetches the image layer by layer from the registry, verifies every
digest, unpacks it into a cache directory, and runs commands inside that tree
with bubblewrap's unprivileged user namespaces.  There is no daemon, no root
and no ptrace.

    docker/sage-image.py fetch
    docker/sage-image.py run -- sage -c 'print(ZZ(2)**10)'
    docker/sage-image.py check

``fetch`` records the index, manifest, config and source revision it unpacked;
``--digest`` pins the image and makes the cache single-use, and ``info`` prints
what the cache holds.  ``run`` passes ``--`` and everything after it to the
image, with the current directory mounted at its own path so a checkout of a
consumer repository is visible at the path its tests expect.

Fetching requires curl (``apt install curl``, ``dnf install curl``).
bubblewrap must be installed (``apt install bubblewrap``, ``dnf install
bubblewrap``) and the kernel must allow unprivileged user namespaces; ``run``
names which of the two is missing.  Where neither is available, run the job in
the image on a CI runner (see ``.github/workflows/research-image-consumer.yml``)
or on a machine with a container runtime.  A distribution Sage is not this
environment, and import failures under one say nothing about the libraries in
the image.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

REGISTRY = "https://ghcr.io"
IMAGE = "dzackgarza/sage"
REFERENCE = "develop"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "sage-image"
STAMP = "image.json"
PROGRESS = "image.partial.json"
IMAGE_COMMANDS = ("sage", "lean", "lake", "elan")
OPENMATH_PROJECTS = Path("/workspace/nucleus/work/projects")
OPENMATH_WRITER_UID = 1879048200
OPENMATH_COMMANDS = IMAGE_COMMANDS + (
    "python3",
    "pandoc",
    "quarto",
    "pdflatex",
    "xelatex",
    "lualatex",
    "latex",
    "pdf2svg",
    "latexmk",
    "kpsewhich",
    "bibtex",
    "biber",
    "dvisvgm",
)
RELEASE_FIELDS = ("image", "manifest", "config", "revision")

ACCEPT_INDEX = "application/vnd.oci.image.index.v1+json"
ACCEPT_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
ACCEPT_EITHER = f"{ACCEPT_INDEX},{ACCEPT_MANIFEST}"


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def token(image: str) -> str:
    url = f"{REGISTRY}/token?scope=repository:{image}:pull&service=ghcr.io"
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.load(response)["token"]


def blob_request(
    credentials: str, image: str, path: str, accept: str
) -> urllib.request.Request:
    return urllib.request.Request(
        f"{REGISTRY}/v2/{image}/{path}",
        headers={"Authorization": f"Bearer {credentials}", "Accept": accept},
    )


def read_json(
    credentials: str, image: str, path: str, accept: str
) -> tuple[bytes, dict]:
    with urllib.request.urlopen(
        blob_request(credentials, image, path, accept), timeout=120
    ) as response:
        body = response.read()
    return body, json.loads(body)


def resolve(credentials: str, image: str, reference: str) -> dict:
    """Return the linux/amd64 manifest and the digests that name it.

    `reference` is a tag, an index digest, or the linux/amd64 manifest's own digest:
    `info` prints all three and `--digest` takes the last. So the request accepts
    either media type and the answer says which it is -- a registry does not
    negotiate down, and asking for an *index* with an index's Accept header answers
    404 for a platform manifest that is there.
    """
    body, document = read_json(
        credentials, image, f"manifests/{reference}", ACCEPT_EITHER
    )
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    if "manifests" in document:
        entry = next(
            manifest
            for manifest in document["manifests"]
            if manifest.get("platform", {}).get("os") == "linux"
            and manifest.get("platform", {}).get("architecture") == "amd64"
        )
        _, manifest = read_json(
            credentials, image, f"manifests/{entry['digest']}", ACCEPT_MANIFEST
        )
        index_digest = digest
    else:
        entry = {"digest": digest}
        manifest = document
        index_digest = digest
    return {
        "image": image,
        "reference": reference,
        "index": index_digest,
        "manifest": entry["digest"],
        "config": manifest["config"]["digest"],
        "layers": manifest["layers"],
    }


def stamp_path(cache: Path) -> Path:
    return cache / STAMP


def read_stamp(cache: Path) -> dict | None:
    try:
        return json.loads(stamp_path(cache).read_text())
    except FileNotFoundError:
        return None


def openmath() -> bool:
    return Path.home().parent == OPENMATH_PROJECTS or OPENMATH_PROJECTS.is_dir()


def writer_owned(path: Path) -> None:
    try:
        status = path.lstat()
    except OSError as error:
        raise SystemExit(
            f"approved release path unavailable: {path}: {error}"
        ) from error
    if (
        path.is_symlink()
        or status.st_uid != OPENMATH_WRITER_UID
        or status.st_mode & 0o022
    ):
        raise SystemExit(
            f"approved release path is not exclusively writer-owned: {path}"
        )


def openmath_cache() -> Path:
    instances = tuple(OPENMATH_PROJECTS.glob("*/openmath-env"))
    if len(instances) != 1:
        raise SystemExit(
            f"expected exactly one openmath-env under {OPENMATH_PROJECTS}; found {len(instances)}"
        )
    return instances[0]


def approved_release() -> dict:
    path = openmath_cache() / "release.json"
    writer_owned(openmath_cache())
    writer_owned(path)
    try:
        release = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise SystemExit(f"approved release unavailable: {path}: {error}") from error
    if (
        not isinstance(release, dict)
        or release.get("image") != IMAGE
        or any(
            not re.fullmatch(r"sha256:[0-9a-f]{64}", str(release.get(key, "")))
            for key in ("manifest", "config")
        )
        or not re.fullmatch(r"[0-9a-f]{40}", str(release.get("revision", "")))
    ):
        raise SystemExit(f"invalid approved release: {path}")
    return release


def shared_stamp(release: dict) -> dict:
    root = openmath_cache() / "rootfs"
    writer_owned(stamp_path(openmath_cache()))
    writer_owned(root)
    try:
        record = read_stamp(openmath_cache())
        populated = root.is_dir() and any(root.iterdir())
    except (OSError, ValueError) as error:
        raise SystemExit(
            f"approved release tree unavailable: {root}: {error}"
        ) from error
    if (
        not populated
        or not isinstance(record, dict)
        or any(record.get(key) != release[key] for key in RELEASE_FIELDS)
    ):
        raise SystemExit(
            f"installed image does not match the approved release at {openmath_cache() / 'release.json'}"
        )
    return record


def shared_packages(rootfs: Path, checkout: Path, update: bool = False) -> list[str]:
    """Install Lake's native path overrides, without modifying the locked manifest."""
    workspace = next(
        (
            path
            for path in (checkout, *checkout.parents)
            if any(
                (path / name).is_file()
                for name in (
                    "lean-toolchain",
                    "lakefile.lean",
                    "lakefile.toml",
                    "lake-manifest.json",
                )
            )
        ),
        None,
    )
    if workspace is None:
        return []
    try:
        manifest = json.loads((workspace / "lake-manifest.json").read_text())
        toolchain = (workspace / "lean-toolchain").read_text().strip()
        record = json.loads((rootfs / "opt/lean-image.json").read_text())
        project = rootfs / "opt/mathlib"
        closure = json.loads((project / "lake-manifest.json").read_text())
        image_toolchain = (project / "lean-toolchain").read_text().strip()
        if (
            record["project"] != "/opt/mathlib"
            or record["revision"] != record["master_head_at_resolution"]
        ):
            raise ValueError("inconsistent Mathlib image record")
        if toolchain != record["toolchain"] or image_toolchain != toolchain:
            raise ValueError(
                f"incompatible toolchain {toolchain!r}; approved image has {record['toolchain']!r}"
            )
        if manifest.get("lakeDir", ".lake") != ".lake":
            raise ValueError("unsupported Lake directory for shared overrides")
        approved = {
            "mathlib": {
                "type": "git",
                "url": record["repository"],
                "rev": record["revision"],
            }
        }
        for item in closure["packages"]:
            name = item["name"]
            if (
                name in approved
                or not re.fullmatch(r"[A-Za-z0-9_.-]+", name)
                or name in (".", "..")
            ):
                raise ValueError(f"ambiguous shared package {name!r}")
            approved[name] = item
        expected = {}
        for item in manifest["packages"]:
            name = item["name"]
            if name not in approved:
                continue
            pin = approved[name]
            if (
                name in expected
                or item.get("type") != "git"
                or pin.get("type") != "git"
                or any(
                    item.get(key) != pin.get(key) for key in ("url", "rev", "subDir")
                )
            ):
                raise ValueError(
                    f"incompatible shared package pin {name!r} in {workspace}"
                )
            if not re.fullmatch(r"[0-9a-f]{40}", str(pin.get("rev", ""))):
                raise ValueError(f"invalid shared revision for {name!r}")
            directory = (
                "/opt/mathlib"
                if name == "mathlib"
                else f"/opt/mathlib/.lake/packages/{name}"
            )
            if not (rootfs / directory.lstrip("/")).is_dir():
                raise ValueError(f"shared package is absent: {directory}")
            expected[name] = {
                key: value
                for key, value in item.items()
                if key not in ("url", "rev", "inputRev", "subDir")
            }
            expected[name].update(type="path", dir=directory, copy=False)
        if update and expected:
            raise ValueError(
                "shared package update belongs to the approved image writer"
            )
        lake = workspace / ".lake"
        overrides = lake / "package-overrides.json"
        if lake.is_symlink() or overrides.is_symlink():
            raise ValueError(
                f"shared override destination must be private: {overrides}"
            )
        existing = (
            json.loads(overrides.read_text())
            if overrides.exists()
            else {"schemaVersion": "1.3.0", "packages": []}
        )
        names = set()
        for entry in existing["packages"]:
            name = entry["name"]
            if name in names:
                raise ValueError(f"conflicting duplicate override for {name!r}")
            names.add(name)
            if name in expected and entry != expected[name]:
                raise ValueError(f"conflicting override for shared package {name!r}")
        additions = [entry for name, entry in expected.items() if name not in names]
        if additions:
            lake.mkdir(exist_ok=True)
            existing["packages"].extend(additions)
            with tempfile.NamedTemporaryFile(
                mode="w", dir=lake, delete=False
            ) as output:
                json.dump(existing, output, indent=2)
                output.write("\n")
            os.replace(output.name, overrides)
        return list(expected)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(
            f"shared Lean manifest/readiness failed in {workspace}: {error}"
        ) from error


def progress_path(cache: Path) -> Path:
    return cache / PROGRESS


def resume_point(cache: Path, manifest: str, root: Path) -> int:
    """How many layers of `manifest` an interrupted fetch left applied in `root`.

    A fetch that dies on one layer -- a dropped transfer, a full disk -- has every
    layer before it unpacked already, and fetching them again costs the whole
    download. The record is written after each layer is applied, so a layer that was
    only partly applied is applied again from its own start, which is safe: applying
    a layer rewrites its members.
    """
    try:
        record = json.loads(progress_path(cache).read_text())
    except (FileNotFoundError, ValueError):
        return 0
    if record.get("manifest") != manifest or not root.is_dir():
        return 0
    return int(record.get("layers", 0))


def fetch_blob(
    credentials: str, image: str, digest: str, destination: Path, attempts: int = 3
) -> None:
    """Download one blob, verifying it, and retry a transfer that did not verify."""
    curl = shutil.which("curl")
    if curl is None:
        raise SystemExit(
            "curl is not installed: apt install curl (or dnf install curl)."
        )
    request = blob_request(credentials, image, f"blobs/{digest}", "*/*")
    configuration = "".join(
        f"header = {json.dumps(f'{key}: {value}')}\n"
        for key, value in request.header_items()
    )
    destination.unlink(missing_ok=True)
    for attempt in range(1, attempts + 1):
        transfer = subprocess.run(
            [
                curl,
                "--disable",
                "--config",
                "-",
                "--fail",
                "--location",
                "--silent",
                "--show-error",
                "--connect-timeout",
                "300",
                "--speed-limit",
                "65536",
                "--speed-time",
                "60",
                "--continue-at",
                "-",
                "--output",
                str(destination),
                request.full_url,
            ],
            input=configuration,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=False,
        )
        if transfer.returncode != 0:
            log(
                f"layer {digest[:19]} attempt {attempt}/{attempts}: curl exit {transfer.returncode}: {transfer.stderr.strip()}"
            )
            time.sleep(attempt)
            continue
        sha = hashlib.sha256()
        with destination.open("rb") as handle:
            while chunk := handle.read(1 << 22):
                sha.update(chunk)
        if "sha256:" + sha.hexdigest() == digest:
            return
        destination.unlink(missing_ok=True)
        log(
            f"layer {digest[:19]} attempt {attempt}/{attempts}: the transfer does not match its digest"
        )
    raise SystemExit(
        f"layer {digest} could not be fetched and verified after {attempts} attempts"
    )


def clear(directory: Path) -> None:
    for entry in directory.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink(missing_ok=True)


def layer_stream(blob: Path, media_type: str) -> tuple[object, subprocess.Popen | None]:
    """The layer's bytes as ``tarfile`` reads them, and the process producing them.

    The image is published with zstd layers -- the build passes `compression=zstd`,
    which is most of why its one 3 GB layer transfers at all -- and `tarfile` reads
    zstd only from Python 3.14. This script runs on the host's interpreter, so a zstd
    layer is piped through the `zstd` binary where the host has one, or through
    `compression.zstd` where its Python does, and handed to `tarfile` decompressed.
    Nothing is buffered whole: the largest layer unpacks to several gigabytes.
    """
    if not media_type.endswith("zstd"):
        return blob.open("rb"), None
    if shutil.which("zstd") is not None:
        process = subprocess.Popen(
            ["zstd", "--decompress", "--stdout", "--quiet", str(blob)],
            stdout=subprocess.PIPE,
        )
        return process.stdout, process
    try:
        from compression import zstd
    except ImportError:
        raise SystemExit(
            f"{blob.name} is a zstd layer, and this host has neither the zstd binary "
            "nor Python 3.14's compression.zstd: install zstd (apt install zstd), or "
            "run this script with Python 3.14 or later"
        ) from None
    return zstd.open(blob, "rb"), None


def apply_layer(blob: Path, root: Path, media_type: str) -> None:
    """Apply one OCI layer, resolving whiteouts.

    The archive is read as a stream, one member at a time, because a decompressed
    layer is a pipe: `getmembers()` would have to hold it and `extract()` would then
    find nothing behind it.
    """
    stream, process = layer_stream(blob, media_type)
    try:
        with tarfile.open(fileobj=stream, mode="r|" if process else "r|*") as archive:
            for member in archive:
                name = member.name
                base = os.path.basename(name)
                parent = root / os.path.dirname(name)
                if base == ".wh..wh..opq":
                    if parent.is_dir():
                        clear(parent)
                    continue
                if base.startswith(".wh."):
                    target = parent / base[4:]
                    if target.is_dir() and not target.is_symlink():
                        shutil.rmtree(target)
                    else:
                        target.unlink(missing_ok=True)
                    continue
                if not (
                    member.isreg() or member.isdir() or member.issym() or member.islnk()
                ):
                    continue
                if member.islnk():
                    target = root / member.linkname
                    link = root / member.name
                    link.parent.mkdir(parents=True, exist_ok=True)
                    link.unlink(missing_ok=True)
                    try:
                        os.link(target, link)
                    except OSError:
                        shutil.copy2(target, link)
                    continue
                try:
                    archive.extract(
                        member, root, filter="fully_trusted", set_attrs=True
                    )
                except OSError as error:
                    raise OSError(
                        error.errno,
                        f"cannot extract image member {member.name}: {error.strerror}",
                        error.filename or str(root / member.name),
                    ) from error
    finally:
        stream.close()
        if process is not None:
            process.wait()


def unpack(cache: Path, image: str, reference: str, digest: str | None) -> dict:
    credentials = token(image)
    resolved = resolve(credentials, image, digest or reference)
    if digest and resolved["manifest"] != digest:
        raise SystemExit(
            f"{reference} resolves to {resolved['manifest']}, not the requested {digest}"
        )
    previous = read_stamp(cache)
    root = cache / "rootfs"
    if (
        previous
        and previous.get("manifest") == resolved["manifest"]
        and root.is_dir()
        and any(root.iterdir())
    ):
        log(f"reusing {root} unpacked from {resolved['manifest']}")
        return previous

    _, config = read_json(credentials, image, f"blobs/{resolved['config']}", "*/*")
    resolved["revision"] = (
        config.get("config", {})
        .get("Labels", {})
        .get("org.opencontainers.image.revision", "")
    )
    resolved["env"] = config.get("config", {}).get("Env", []) or []
    stamp_path(cache).unlink(missing_ok=True)
    applied = resume_point(cache, resolved["manifest"], root)
    if applied:
        log(f"resuming {root}: the {applied} layers an earlier fetch applied are kept")
    else:
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
    log(
        f"{len(resolved['layers'])} layers, {sum(layer['size'] for layer in resolved['layers']) / 1e9:.2f} GB compressed"
    )
    blob = cache / "layer.blob"
    for position, layer in enumerate(resolved["layers"], start=1):
        if position <= applied:
            continue
        log(
            f"[{position}/{len(resolved['layers'])}] {layer['size'] / 1e6:.1f} MB {layer['digest'][:19]}"
        )
        fetch_blob(credentials, image, layer["digest"], blob)
        apply_layer(blob, root, layer.get("mediaType", ""))
        blob.unlink()
        progress_path(cache).write_text(
            json.dumps({"manifest": resolved["manifest"], "layers": position}) + "\n"
        )
    progress_path(cache).unlink(missing_ok=True)
    record = {
        key: resolved[key]
        for key in (
            "image",
            "reference",
            "index",
            "manifest",
            "config",
            "revision",
            "env",
        )
    }
    record["unpacked"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    stamp_path(cache).write_text(json.dumps(record, indent=2) + "\n")
    return record


def user_namespaces() -> str | None:
    """Return why unprivileged user namespaces are unavailable, if they are."""
    knob = Path("/proc/sys/kernel/unprivileged_userns_clone")
    if knob.exists() and knob.read_text().strip() == "0":
        return "/proc/sys/kernel/unprivileged_userns_clone is 0"
    probe = subprocess.run(
        ["bwrap", "--unshare-user-try", "--ro-bind", "/", "/", "--", "true"],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        reason = (
            (probe.stderr or "bwrap cannot create a user namespace")
            .strip()
            .splitlines()[-1]
        )
        apparmor = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
        if apparmor.exists() and apparmor.read_text().strip() == "1":
            reason += (
                "; kernel.apparmor_restrict_unprivileged_userns is 1, and it is the distribution's"
                " AppArmor profile for bwrap, where it is loaded, that permits it"
            )
        return reason
    return None


def runtime() -> None:
    if shutil.which("bwrap") is None:
        raise SystemExit(
            "bubblewrap is not installed: apt install bubblewrap (or dnf install bubblewrap).\n"
            "Without it and without a container runtime, run this job in the image on a CI\n"
            "runner; a distribution Sage is not this environment."
        )
    reason = user_namespaces()
    if reason:
        raise SystemExit(
            f"unprivileged user namespaces are not permitted here ({reason}).\n"
            "This host is unsupported for the no-runtime path, and this script does not\n"
            "change host policy. Run the job in the image on a CI runner or another host\n"
            "that permits them; do not substitute a distribution Sage."
        )


def comparator_invocation(arguments: list[str]) -> bool:
    return (
        len(arguments) > 1
        and Path(arguments[0]).name == "lake"
        and arguments[1] in ("check", "comparator")
    )


def direct_image_path(value: str, rootfs: Path, binds: list[str]) -> str:
    path = Path(value)
    if not path.is_absolute():
        return value
    mounted = []
    for mount in binds:
        source, _, destination = mount.partition(":")
        destination = destination or source
        mounted.append((len(Path(destination).parts), source, destination))
    for _, source, destination in sorted(mounted, reverse=True):
        base = Path(destination)
        if path == base or base in path.parents:
            return str(Path(source).joinpath(path.relative_to(base)))
    return str(rootfs.joinpath(path.relative_to("/")))


def command(
    rootfs: Path,
    arguments: list[str],
    binds: list[str],
    environment: list[str],
    directory: str | None,
    image_environment: list[str] = (),
    shared: bool = False,
) -> int:
    runtime()
    home = (
        Path.home() / ".local/state/sage-image/home"
        if shared
        else rootfs.parent / "home"
    )
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    workdir = directory or "/work"
    mounts = [
        "--dir",
        workdir,
        "--bind",
        str(rootfs),
        "/",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--bind",
        str(home),
        "/root",
    ]
    if Path("/sys").is_dir():
        mounts += ["--bind", "/sys", "/sys"]
    mounts += ["--bind", os.path.abspath(os.getcwd()), "/work"]
    bound_destinations = []
    if shared:
        mounts += ["--tmpfs", "/workspace"]
    for mount in binds:
        source, _, destination = mount.partition(":")
        source = os.path.abspath(source)
        dest = destination or source
        bound_destinations.append(Path(dest))
        mounts += ["--bind", source, dest]
    if (
        shared
        and rootfs.parent.is_relative_to(Path.home())
        and any(rootfs.parent.is_relative_to(dest) for dest in bound_destinations)
    ):
        mounts += ["--ro-bind", str(rootfs.parent), str(rootfs.parent)]
    variables: dict[str, str] = {}
    for entry in image_environment:
        key, _, value = entry.partition("=")
        variables[key] = value
    variables.setdefault(
        "PATH",
        "/sage/.venv/bin:/opt/elan/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    )
    variables["HOME"] = "/root"
    variables["TMPDIR"] = "/tmp"
    for entry in environment:
        key, _, value = entry.partition("=")
        variables[key] = value
    if comparator_invocation(arguments):
        for key, value in tuple(variables.items()):
            if key in ("PATH", "LD_LIBRARY_PATH", "PYTHONPATH", "JULIA_DEPOT_PATH"):
                variables[key] = os.pathsep.join(
                    direct_image_path(part, rootfs, binds)
                    for part in value.split(os.pathsep)
                )
            elif value.startswith("/"):
                variables[key] = direct_image_path(value, rootfs, binds)
        direct_home = Path.home() / ".local/state/sage-image/home"
        direct_home.mkdir(parents=True, mode=0o700, exist_ok=True)
        variables["HOME"] = str(direct_home)
        temporary = direct_home / "tmp"
        temporary.mkdir(mode=0o700, exist_ok=True)
        variables["TMPDIR"] = str(temporary)
        adapter = Path(__file__).resolve().with_name("sage-comparator-bwrap.py")
        if not adapter.is_file():
            raise SystemExit(f"trusted comparator adapter is missing: {adapter}")
        variables["COMPARATOR_BWRAP"] = str(adapter)
        invocation = [direct_image_path(arguments[0], rootfs, binds), *arguments[1:]]
        direct_workdir = (
            os.getcwd()
            if workdir == "/work"
            else direct_image_path(workdir, rootfs, binds)
        )
        return subprocess.run(
            invocation, cwd=direct_workdir, env=variables, check=False
        ).returncode
    argv = [
        "bwrap",
        *mounts,
        *(["--remount-ro", "/"] if shared else []),
        "--clearenv",
        "--chdir",
        workdir,
        "--unshare-pid",
        "--die-with-parent",
    ]
    for key, value in variables.items():
        argv += ["--setenv", key, value]
    argv += ["--", *arguments]
    return subprocess.run(argv, check=False).returncode


def main(argv: list[str]) -> int:
    invoked = Path(sys.argv[0]).name
    shared = openmath()
    image_commands = OPENMATH_COMMANDS if shared else IMAGE_COMMANDS
    if invoked in image_commands:
        if not shared and not stamp_path(CACHE).is_file():
            raise SystemExit(
                f"no research image in {CACHE}; provision it with "
                f"{Path(__file__).resolve()} fetch before running {invoked}"
            )
        home = str(Path.home())
        argv = ["run", "--bind", f"{home}:{home}", "--", invoked, *argv]
    parser = argparse.ArgumentParser(
        prog="sage-image.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--image", default=IMAGE)
    parser.add_argument("--reference", default=REFERENCE)
    parser.add_argument(
        "--digest", help="linux/amd64 manifest digest to pin instead of the reference"
    )
    parser.add_argument(
        "--rootfs", type=Path, help="an already unpacked image, instead of the cache"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch", help="fetch and unpack the image")
    commands.add_parser("info", help="print the digests the cache was unpacked from")
    commands.add_parser("check", help="run the image's research environment check")
    commands.add_parser(
        "readiness",
        help="check the approved shared image before assigned OpenMath work",
    )
    commands.add_parser(
        "shared-packages",
        help="verify workspace pins and print names of shared Lake packages",
    )
    commands.add_parser(
        "install-launchers", help="link sage, lean, lake and elan into ~/.local/bin"
    )
    run = commands.add_parser("run", help="run a command inside the image")
    run.add_argument(
        "--bind",
        action="append",
        default=[],
        metavar="SRC[:DEST]",
        help="mount SRC at DEST (default: its own path)",
    )
    run.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    run.add_argument("--chdir", metavar="DIR")
    options, rest = parser.parse_known_args(argv)
    if rest and rest[0] == "--":
        rest = rest[1:]
    if options.command == "run" and not rest:
        parser.error("run needs a command after --")

    if shared:
        if options.command == "fetch" and os.getuid() != OPENMATH_WRITER_UID:
            raise SystemExit("only the approved OpenMath image writer may fetch")
        if (
            options.rootfs
            or options.cache != CACHE
            or options.image != IMAGE
            or options.reference != REFERENCE
        ):
            parser.error(
                "OpenMath uses only the approved shared image; alternate roots, caches and references are not permitted"
            )
        release = approved_release()
        if options.digest and options.digest != release["manifest"]:
            raise SystemExit(
                f"requested digest {options.digest} does not match approved release {release['manifest']}"
            )
        cache = openmath_cache()
        options.cache = cache
        rootfs = cache / "rootfs"
        if options.command == "fetch" and not stamp_path(cache).exists():
            if (
                rootfs.exists()
                and any(rootfs.iterdir())
                and not resume_point(cache, release["manifest"], rootfs)
            ):
                raise SystemExit(
                    f"refusing to replace an unverified existing tree at {rootfs}"
                )
            with (cache / "image.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise SystemExit(f"another fetch is updating {cache}") from None
                if not stamp_path(cache).exists():
                    previous_umask = os.umask(0o022)
                    try:
                        unpack(cache, IMAGE, REFERENCE, release["manifest"])
                    finally:
                        os.umask(previous_umask)
        record = shared_stamp(release)
    elif options.command in ("readiness", "shared-packages"):
        parser.error(f"{options.command} requires the OpenMath shared environment")

    if options.command == "install-launchers":
        if (
            rest
            or options.rootfs
            or (not shared and options.cache != CACHE)
            or options.image != IMAGE
            or options.reference != REFERENCE
            or options.digest
        ):
            parser.error(
                "install-launchers uses the default image cache and takes no arguments"
            )
        source = Path(__file__).resolve()
        directory = Path.home() / ".local" / "bin"
        directory.mkdir(parents=True, exist_ok=True)
        for name in image_commands:
            target = directory / name
            if target.exists() or target.is_symlink():
                if target.is_symlink() and target.resolve() == source:
                    continue
                raise SystemExit(f"refusing to replace an existing command: {target}")
            target.symlink_to(source)
        print(f"Research image commands installed in {directory}")
        return 0

    if shared:
        pass
    elif options.rootfs:
        record = {}
        if options.command in ("fetch", "info"):
            parser.error(
                f"{options.command} maintains the cache; do not combine it with --rootfs"
            )
        rootfs = options.rootfs
    else:
        record = {}
        rootfs = options.cache / "rootfs"
        if options.command == "info":
            record = read_stamp(options.cache) or {}
            if not record:
                raise SystemExit(
                    f"no image unpacked in {options.cache}; run fetch first"
                )
        else:
            if options.command == "fetch" or not stamp_path(options.cache).exists():
                options.cache.mkdir(parents=True, exist_ok=True)
                with (options.cache / "image.lock").open("a") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise SystemExit(
                            f"another fetch is updating {options.cache}"
                        ) from None
                    record = unpack(
                        options.cache, options.image, options.reference, options.digest
                    )
            else:
                record = read_stamp(options.cache) or {}
            if options.digest and record.get("manifest") != options.digest:
                raise SystemExit(
                    f"the cache holds {record.get('manifest')}, not the requested {options.digest}; run fetch first"
                )

    if options.command in ("fetch", "info"):
        if shared:
            record = {
                **record,
                "shared_release": str(openmath_cache() / "release.json"),
                "rootfs": str(rootfs),
            }
        print(json.dumps(record, indent=2))
        return 0
    if not rootfs.is_dir():
        raise SystemExit(f"{rootfs} is not an unpacked image; run fetch first")
    image_environment = record.get("env", [])
    environment = getattr(options, "env", [])
    if options.command == "check":
        return command(
            rootfs,
            ["/sage/.venv/bin/sage", "docker/research-environment-check.py"],
            [],
            environment,
            "/sage",
            image_environment,
            shared=shared,
        )
    if options.command == "shared-packages":
        print(json.dumps(shared_packages(rootfs, Path.cwd())))
        return 0
    if options.command == "readiness":
        shared_packages(rootfs, Path.cwd())
        return command(
            rootfs,
            [
                "sh",
                "-ec",
                "sage --version; lean --version; lake --version; pandoc --version; quarto --version; pdflatex --version; test -x \"$(command -v pdf2svg)\"; bwrap --unshare-user-try --ro-bind / / -- true",
            ],
            [],
            [],
            None,
            image_environment,
            shared=True,
        )
    if shared and Path(rest[0]).name in ("lean", "lake", "elan"):
        if Path(rest[0]).name == "elan" and any(
            word in rest[1:]
            for word in ("install", "update", "default", "override", "toolchain")
        ):
            raise SystemExit(
                "shared toolchain changes belong to the approved image writer"
            )
        shared_packages(
            rootfs,
            Path.cwd(),
            update=Path(rest[0]).name == "lake"
            and any(word in rest[1:] for word in ("update", "--update", "-U")),
        )
    return command(
        rootfs,
        rest,
        options.bind,
        environment,
        options.chdir,
        image_environment,
        shared=shared,
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
