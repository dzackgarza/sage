# sage constitution

The existing repository governing sources are [AGENTS.md](../../AGENTS.md), [CONTRIBUTING.md](../../CONTRIBUTING.md), [README.md](../../README.md). Preserve their requirements and the original mathematical and technical acceptance criteria.

Every authorized work unit follows the [shared native Spec Kit workflow](https://github.com/dzackgarza/ai/blob/main/spec-kit/workflows/README.md). The global policy supplies the common constitution defaults and required contribution alignment; the existing repository-specific rules govern the substantive work. The owning issue and its existing feature artifacts retain requirements, dependencies, proofs, tests and delivery evidence. No local copy of the global workflow or Frontier extension is required.

## Scope

This repository is a fork of upstream Sage. README.md and CONTRIBUTING.md are upstream Sage's and govern changes to the Sage library itself; upstream Sage development is tracked at sagemath/sage, not here ([#5](https://github.com/dzackgarza/sage/issues/5)). This constitution governs the fork's own delta: the research environment image and its provisioning (`docker/`), the `research-environment-*` recipes of the `justfile`, the `research-environment` dependency groups and their lock, the research workflows under `.github/workflows/` (`research-environment-image.yml`, `research-image-consumer.yml`, `research-564-pinned-image.yml`, `documents-image.yml`, `lean-environment-image.yml`), and `specs/`. A fork change inside the library tree (for example the Bliss linkage repair in `src/sage/graphs/meson.build`) is part of that delta and is held to these principles and to upstream's conventions together.

## Sources

| ID | Source |
| --- | --- |
| AG | [AGENTS.md](../../AGENTS.md), "Agent instructions" |
| ENV | [docker/SAGE-ENVIRONMENT.md](../../docker/SAGE-ENVIRONMENT.md) |
| WF | [.github/workflows/research-environment-image.yml](../../.github/workflows/research-environment-image.yml) and the reasons table at the end of ENV |
| #5 | [Ledger: sage research environment](https://github.com/dzackgarza/sage/issues/5) |
| #9 | [Image pull is the floor of every consumer job](https://github.com/dzackgarza/sage/issues/9) |
| #13 | One shared Lean project on the latest Mathlib (cited in ENV) |
| #22 | Document toolchain in the image (cited in ENV) |
| #23 | [Research image and consumer revision evidence](https://github.com/dzackgarza/sage/issues/23); [specs/023](../../specs/023-research-image-consumer-revisions/spec.md) |
| #24 | [Every image build installs each research repository at its main head](https://github.com/dzackgarza/sage/issues/24) |
| #37 | Research test dependencies and owner-held git sources (cited in ENV) |
| #42 | Checkouts take the shared project's `lean-toolchain` (cited in ENV) |
| #53 | [Remove the handwritten OCI registry client and image unpacker](https://github.com/dzackgarza/sage/issues/53) |
| #54 | [Remove the custom dependency merger](https://github.com/dzackgarza/sage/issues/54) |

## Core Principles

### S1. A job runs the image of what it needs, and the Sage image is complete

`ghcr.io/dzackgarza/sage:develop` is the environment this fork's consumers run Sage in. It is published for linux/amd64 only, and it carries every component the Sage environment is: this tree built with CPython 3.14, GAP with its packages, Julia with its resolved depot, the one shared Lean project, the research checkouts, and the document toolchain (`#22`). A Sage tag with fewer components is a different environment, not a smaller one, because importing the research packages loads components that their consumers do not name; the pull cost of a Sage job is reduced without removing components (`#9`).

A job that runs no Sage does not pull the Sage image: a document job uses `develop-documents`, and a Lean job uses `develop-lean`. Such an image exists only when named jobs run nothing outside it. It shares one definition with the Sage image, by a common Dockerfile stage or a common provisioning script, so that the same tool has the same version in both. [ENV "The Sage image carries every component", "The documents image", #9, #22]

### S2. One branch, one build route, recorded identity

The fork's default branch is `develop`; there is no `main`. The Sage image is built only by `research-environment-image.yml` from `develop`, and `org.opencontainers.image.revision` in its config names the source commit. A consumer pins the linux/amd64 manifest digest or follows the tag, and the two are never confused: the fetch cache is reused only when its recorded manifest matches the requested one. [AG, ENV "What the image is pinned to"]

### S3. Provisioning is owned here, once

The supported invocations are documented in ENV and are the only ones: the image as a container (a workstation with Docker, or a CI job container), or `docker/sage-image.py` on a host with bubblewrap and unprivileged user namespaces. There is no third supported path. Consumers call `docker/sage-image.py` or use the image as their job container and keep no copy of a fetch, unpack or launcher script. A distribution Sage is not this environment: its import, version or linkage failures are evidence about the host's packaging and are never reported as evidence about the image. [AG, ENV "Invocations", "What is not an environment"]

### S4. Host security settings are never changed

Neither `docker/sage-image.py` nor any workflow changes a sysctl or an AppArmor profile. A host whose kernel or AppArmor policy forbids unprivileged user namespaces is reported as unsupported, with the missing requirement named before anything runs. Every fetched layer has its digest verified. [ENV "Requirements"]

### S5. Research checkouts follow their main heads, and the image says which

Every image build, with no dispatch input, resolves each `dzackgarza` git source of `uv.lock` to the head of its main branch and installs it editable from its `/repos` checkout; `docker/research-repositories.txt` names each such repository, and the image check fails on a source of that owner the list does not name. `pyproject.toml` holds no `rev` for a research repository; a pin needs a stated reason at the pin and the owner's agreement. The image records each installed commit in `/sage/.research-revisions`, and the lock shipped in the image names the same revisions as the checkouts (`#36`, absorbed into `#24`). A git source of another owner is a dependency held to the commit the lock pins. Each research repository's test tooling is the set that repository declares (its `test` group or extra, otherwise its `dev` group); the lock is the environment. [#24 Acceptance, ENV "The Sage image carries every component", #37]

### S6. One shared Lean project on the latest Mathlib

The image carries exactly one Lean project, `mathlib4` at the head of `leanprover-community/mathlib4` master, on the toolchain that revision pins, recorded in `/opt/lean-image.json`. Every Lean checkout under `/repos` resolves Mathlib and its closure from that project and takes its `lean-toolchain`. A moved head selects a full build. A checkout that does not build against the shared Mathlib fails the image check, naming the checkout and its revision; repairing it is the owning repository's work. [ENV "Provisioning an image that is already unpacked", #13, #42]

### S7. Claims about the image state exactly what ran

The image build runs `docker/test_math_environment.py` and `docker/research-environment-check.py`; an image whose check fails is not published. A statement that an image is verified names the runs, the digest, what those runs established, and what they did not — a step skipped by runner policy or by its own condition is reported as not run, never as passed. The image's source revision and a consumer's checked-out revision are distinct facts, and evidence names both (`#23`). [ENV "Published image and what was verified", #23, specs/023]

### S8. Maintained tools own standard problems

Where a maintained tool owns a problem, the fork adapts it with a thin layer and does not reimplement it. The handwritten registry client and OCI unpacker in `docker/sage-image.py` are to be replaced by daemonless standard tooling (Skopeo, umoci) behind a launcher that keeps the image identity, mounts and command interface (`#53`); `docker/research-test-dependencies.py`'s own interpretation of dependency groups, markers and sources is to be replaced by the maintained dependency-group resolver and uv (`#54`). New provisioning code does not add to either. [#53, #54]

### S9. One writer per unpacked copy

On a host where several projects run as one user, the unpacked tree under `$HOME/sage-image/rootfs` has one writer, the project that provisioned it; others read its stamps (`/opt/bliss-repair.json`, `/opt/lean-image.json`) and take the scripts for a copy of their own. Long builds on such a host run one at a time, bounded, with their logs kept, because the effective memory limit is not observable there. [ENV "Shared hosts: one writer per unpacked copy"]

## Engineering defaults particular to this repository

The global *Constitution defaults* of the shared workflow apply and are not restated here.

- **E1. Tier 1 for the fork's delta** is the host-Python suite under `docker/tests/` (each test runs the provisioning script or workflow step it names, not a copy) together with the two checks the image build runs (S7). The upstream Sage doctest and pytest suites govern library code.
- **E2. Feedback loop.** [specs/000-feedback-loop](../../specs/000-feedback-loop/spec.md) is the one specification of this repository's focused loop, its hooks and their timing.

## Governance

This constitution states the fork's own rules; AGENTS.md, ENV and the owning issues remain the detailed sources, and where one of them and this document disagree, the disagreement is a defect to correct in the same change. Amendments follow semantic versioning: a removed or redefined principle is a major change, a new principle or a materially expanded one is minor, and wording is a patch.

**Version**: 2.0.0 | **Ratified**: 2026-12-12 | **Last Amended**: 2026-12-24
