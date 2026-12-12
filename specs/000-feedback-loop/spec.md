# Feature Specification: Development feedback loop

**Feature Branch**: `000-feedback-loop`
**Created**: 2026-12-12
**Status**: Draft (records the measured current state; unmet requirements are marked)
**Input**: Global Spec Kit constitution defaults (feedback-loop spec, test tiers,
feedback cadence, timing history) applied to this fork's own delta (see the
constitution's Scope).

This is the one specification of how a change to the fork's delta — the
research image, its provisioning under `docker/`, the research recipes and
workflows — is exercised while it is being made, and the only one that states
timing. Upstream Sage's doctest and pytest suites govern library code and are
not restated here.

## Current state (measured at develop 1eb7d2713)

| Entry point | Visibility | What it runs |
| --- | --- | --- |
| `research-environment-sync` and its six parts (`-venv`, `-sage`, `-repositories`, `-lean`, `-math`, `-pip-check`) | private | the image's provisioning steps; each installs or builds |
| `test-commit` | private | central `sage.just test-commit` → `shared.just _local-check staged`: syntax checks of staged files |
| `test-push` | private | central `sage.just test-push` → `shared.just _local-check push`: syntax checks of outgoing files; no test suite |
| `setup-openmath-os` | private | installs or refreshes the OpenMath worker tools from `~/ai` |
| (none) | — | no recipe runs one test of `docker/tests/` |

The fork's own tests are the 26 host-Python modules under `docker/tests/`
(each runs the script or workflow step it names on fixtures, for example
`docker/select-build-kind.sh` in `test_build_kind_selector.py` and
`docker/sage-image.py` in `test_sage_image_fetch.py`) and the two checks the
image build runs: `docker/test_math_environment.py` (Dockerfile, under
`/sage/.venv/bin/python -m pytest`) and `docker/research-environment-check.py`
(Dockerfile, under `$SAGE_BIN`).

`pyproject.toml` `[tool.pytest.ini_options]` lists `docker` in
`norecursedirs`, so a default pytest collection skips `docker/tests/`, and no
workflow under `.github/workflows/` names `docker/tests`. The modules run only
when a contributor names them: `python3 -m pytest docker/tests/<module>.py`.

Image-build and consumer-job timing is already recorded outside the repository:
the runner's per-step times from the jobs API and the `consumer-report-<job>`
artifacts (`run.jsonl`, `junit.xml`), as
[docker/SAGE-ENVIRONMENT.md](../../docker/SAGE-ENVIRONMENT.md) "Run timings and
consumer test reports" describes.

## User Scenarios & Testing

### User Story 1 - Exercise one provisioning behavior while editing (Priority: P1)

A contributor changing one provisioning script or workflow step runs the
`docker/tests/` module that covers it and gets a pass/fail answer with a log,
without building or pulling the image.

**Independent Test**: running `docker/tests/test_build_kind_selector.py`
alone exercises `docker/select-build-kind.sh` against a stand-in `docker` and
a real git repository, and reports its result.

**Acceptance Scenarios**:

1. **Given** a checkout, **When** the contributor runs the focused recipe on
   one `docker/tests/` module or case, **Then** only that module or case runs
   and the result and log location are reported.
2. **Given** a focused run, **When** it exceeds the shared focused bound,
   **Then** it is stopped and reported as a timeout.

### User Story 2 - Hooks gate only what is leaving (Priority: P1)

Commit and push hooks check the staged and outgoing files without running a
build, an install, an image pull or a suite.

**Independent Test**: stage one Python file under `docker/` with a syntax
error and run `just test-commit`; the commit tier rejects it naming the file.

### User Story 3 - The image build is the acceptance run (Priority: P2)

A change to a path the image workflow watches builds the image, runs its two
checks, and runs the consumer jobs; their outcome and timing are read from the
run, not reproduced locally.

**Independent Test**: for a run of `research-environment-image.yml`, the jobs
API gives each step's `started_at`, `completed_at` and `conclusion`, and the
`consumer-report-<job>` artifacts give per-test durations.

## Requirements

- **FR-001**: A public focused recipe MUST run one `docker/tests/` module or
  case through the shared focused runner. *Current state: not met; every
  recipe is private and none runs `docker/tests/`.*
- **FR-002**: Focused runs MUST stay within the shared focused bound and write
  their logs under the Git common directory. *Current state: not met (no
  focused recipe).*
- **FR-003**: `test-commit` and `test-push` MUST check only staged and
  outgoing files and MUST NOT install, build, pull the image or run a suite.
  *Current state: met (central `_local-check`).*
- **FR-004**: The `docker/tests/` suite MUST run in some tier — focused on
  demand and in CI on a change to the files it covers. *Current state: not
  met; `norecursedirs` excludes `docker` and no workflow runs the suite, so a
  change that breaks a covered script is caught only if a contributor names
  the module.*
- **FR-005**: Provisioning recipes (`research-environment-*`,
  `setup-openmath-os`) MUST stay private and out of the focused loop and the
  hooks. *Current state: met.*
- **FR-006**: Image-build and consumer-job timing MUST be read from the
  runner's jobs API and the uploaded consumer reports, which no repository code
  measures. *Current state: met
  ([docker/SAGE-ENVIRONMENT.md](../../docker/SAGE-ENVIRONMENT.md)).*
- **FR-007**: Timing history of focused runs and hooks MUST be kept where the
  global default says it ships with the repository. *Current state: not met;
  the central runner keeps logs under the Git common directory and timing out
  of Git. The conflict between the global default and the central
  implementation is
  [dzackgarza/ai#84](https://github.com/dzackgarza/ai/issues/84).*

## Success Criteria

- **SC-001**: A contributor exercises any one `docker/tests/` module with a
  single public command, without building or pulling the image.
- **SC-002**: No hook runs a suite, a build, an install or an image pull.
- **SC-003**: A change that breaks a script covered by `docker/tests/` fails
  some automatic tier.

## Assumptions

- `~/ai-review-ci` and the shared focused runner are installed on the
  contributor's machine; CI provisions them itself.
- The `docker/tests/` modules need only the host's Python and the tools each
  module names (git, bash), not the image.
