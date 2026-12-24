## Mandatory shared Spec Kit workflow

Every authorized repository assignment follows the current [shared Spec Kit workflow runbook](https://github.com/dzackgarza/ai/blob/main/spec-kit/workflows/README.md) and canonical `~/ai/AGENTS.global.md`. Read both before starting or continuing work. Provision or refresh the existing shared installation as they direct, and execute the native workflow through the globally installed `speckit-flow` in the assignment's actual workspace. The shared runbook governs workflow selection, stage order, required skills, hooks, reviews and succession of existing runs.

Preserve the original acceptance, exact assigned tasks, approved planning authority and allocation, task order and prerequisites, owner pauses, existing work, and saved run evidence. Use itree for issue-owned work under the repository's existing selection authority. The issue retains original requirements and evidence; its linked approved Spec Kit feature owns executable tasks and completion. Separately assigned findings-only work does not authorize repairs to the reviewed artifact.

Use the domain research-infrastructure for image and consumer environment work; mathematical-computation for mathematical operations.

The fork's constitution is `.specify/memory/constitution.md`; it scopes itself to the fork's
research-environment delta. The development feedback loop is
`specs/000-feedback-loop/spec.md`.

# Agent instructions

Use the [shared math container](https://github.com/dzackgarza/ai-review-ci/blob/main/SAGE-CONTAINER.md#use-the-image)
(`ghcr.io/dzackgarza/sage:develop`) for Lean/elan, Sage with mypy, GAP,
Julia/Oscar, Macaulay2, and Singular. The guide covers image pull/run commands,
CI use, the host launchers, and the smaller images for a job that runs only
documents or only Lean.

The image is published from this fork's default branch, `develop`; there is no
`main`. Provisioning is owned here: [docker/SAGE-ENVIRONMENT.md](docker/SAGE-ENVIRONMENT.md)
documents the supported invocations, including `docker/sage-image.py` for hosts
without Docker, chroot or PRoot, and the check the image build runs. A
distribution Sage is not this environment — its import and version failures say
nothing about the libraries in the image — and consumers do not keep their own
provisioning copy.
