## Mandatory shared Spec Kit workflow

Every authorized repository assignment, including research, review, diagnosis, bug fixes and small source edits, uses the shared [Spec Kit workflow runbook](https://github.com/dzackgarza/ai/blob/main/spec-kit/workflows/README.md). Before work, ensure the global `speckit-flow` command and native Spec Kit project are available; use the runbook to provision missing global tools once per host. For OpenMath-assigned research-programme work, select the native workflow by the actual deliverable. Use `research-infrastructure` for the research image, provisioning and actual environment consumers. Mathematical algorithm changes use `mathematical-computation`. For other work use the applicable shared workflow in the runbook. Before a new OpenMath run, fast-forward the shared `~/ai` checkout to the current workflow source and verify the selected graph is available. Start with `speckit-flow start --workflow WORKFLOW <stable-work-unit-identity>` in the owning workspace; resume an existing run with `speckit-flow next RUN_ID`. The named domain graph owns its independent-review and delivery transitions. A delegated reviewer does not advance the author's run. Preserve the original acceptance, existing work order, and any owner pause. Use itree to select issue-owned work; execute every stage returned by the native workflow, with its required skills, global Frontier hooks, project hooks, convergence and contribution alignment, until verified delivery or a genuine recorded blocker. Do not manually select stages, start a substitute workflow, skip a stage, or copy the shared workflows or Frontier into this repository. Reuse the run and its work-unit identity on handoff. Separately assigned findings-only work has its own stable identity; it does not authorize repairs to the reviewed artifact. The existing constitution, mathematical requirements, work order and evidence obligations remain binding.

# Agent instructions

Use the [shared math container](https://github.com/dzackgarza/ai-review-ci/blob/main/SAGE-CONTAINER.md#use-the-image)
(`ghcr.io/dzackgarza/sage:develop`) for Lean/elan, Sage with mypy, GAP,
Julia/Oscar, Macaulay2, and Singular. The guide covers image pull/run commands,
CI use, and the host launchers.

The image is published from this fork's default branch, `develop`; there is no
`main`. Provisioning is owned here: [docker/SAGE-ENVIRONMENT.md](docker/SAGE-ENVIRONMENT.md)
documents the supported invocations, including `docker/sage-image.py` for hosts
without Docker, chroot or PRoot, and the check the image build runs. A
distribution Sage is not this environment — its import and version failures say
nothing about the libraries in the image — and consumers do not keep their own
provisioning copy.
