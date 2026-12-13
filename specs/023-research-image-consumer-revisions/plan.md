# Implementation plan: Research image and actual consumer revision evidence

Authority: [#23](https://github.com/dzackgarza/sage/issues/23), source revision `954defbe46efcd096167c1494fd25865482f047e`, issue updated 2026-12-05T13:31:53Z. The original issue retains its complete acceptance.

Use .github/workflows/research-environment-image.yml, Dockerfile, actual package sync and installed-source attribution at its owner. The duplicate checkout failed in run 42870898584 (4365edbea6); attribution failed in run 45574583023 (648dbc4921d7). Current source already adds safe.directory to consumer workspaces and separates the consumer CI image in 819ef8c8. Read [actual successful run 47289136473](https://github.com/dzackgarza/sage/actions/runs/47289136473) at `819ef8c8391f8e810d7b192f54143630d42255c3` and its job records before any change. The publish job 144894705859 and the no-runtime (144935470661), consumer-mathematics (144935470739), consumer-records (144935470772), consumer-chamber (144935470790), consumer-certify (144935470861) and consumer-contracts (144935470936) jobs all report success at that run. Inspect their actual source/image/consumer revision records and pinned package reuse evidence. Reconcile the originally failed tuple with those exact successful inputs; a subsequent planning-only commit does not itself require another image build. Reuse actual accepted publication only for the exact source and consumer inputs it exercised.

Inspect the actual sage-extensions timing.current_commit() evidence and existing consumer source-revision assertions. Repair only demonstrated remaining failures with real focused reproduction. Use existing Actions image and consumer acceptance evidence; do not repeatedly download the 12 GB image, substitute PRoot ownership or run whole image builds in the edit loop. Preserve earlier blocked-worker evidence at its exact environment boundary.

## Focused repair of the publication input (T003)

The full-image publication at 2d161d4f17c (run 48984101064) failed revision-equality acceptance: it records label
`3edbd1172030665ab485ff56ed56ad5ee5340551` and installed Mathlib
`f1d23bf8abfec4356d6244d4312d37a6d53bc89a`. The real-Git red regression
`test_build_uses_revision_resolved_before_master_moves` at 6f817ccae5a
reproduces the selection/provisioning race. Repair the existing publication
input, not the consumer interface. In the workflow, validate the resolved
Mathlib master SHA once, use it as the OCI label and pass it to the existing
build selector and Buildx build argument. Both full and incremental
Dockerfiles consume that value at the existing Lean provisioning RUN, so
its cache identity follows that immutable input. The selector compares the
base label to the supplied SHA, not a second remote lookup. Provisioning uses
the supplied 40-hex SHA; when the argument is absent (documented manual
provisioning), resolve master once as before. Empty or malformed supplied
values fail. Preserve the shared project's existing checkout, toolchain,
official-cache and closure checks; document the existing invocation accurately.
The existing mechanism follows [Docker build cache invalidation](https://docs.docker.com/build/cache/invalidation/) and [build-push-action v6 build arguments](https://github.com/docker/build-push-action/blob/v6/README.md#inputs).

Verify the unchanged red regression turns green, add a selector regression
with the selected SHA distinct from the later remote head, and check manual
resolution and invalid explicit inputs. Integrate the recovered bccc248f4bd
repair with the two corrections accepted by independent design review in native
run 65698a18, retaining unrelated develop changes. Hosted CI, not a rack
Sage/Lean build, performs the actual publication. Read the exact build-selected
SHA, OCI label, /opt/lean-image.json revision, Mathlib HEAD and each consumer
manifest from that full artifact; require equality, the pinned toolchain and
actual Lean build/import success. The existing workflow's
`consumer-revision-evidence` job pulls the full artifact by its published digest,
checks its actual OCI labels and source marker, runs the same Lean check used
in the producer, and runs the recovered distinct-revision fixture against that
artifact. Each checkout must build a temporary `import Mathlib` module with
its own Lake configuration (`lake build …:olean`), not merely elaborate a file
with `lake env lean`; failure names its checkout and revision. The separate
CI-image jobs remain required. The existing image-reference dispatch can repeat
consumer acceptance for the immutable full-image digest and exact source revision.

The selector regression runs actual `docker buildx imagetools inspect` against a
published image and actual Git operations against GitHub, with the recorded
Mathlib SHA distinct from the later remote head. The historical selector must
fail and the repaired selector must succeed on that real boundary (H02).

This integration is the external publication prerequisite of the existing
850a0fdf assignment; it does not replace that assignment or its distinct
shipped-versus-consumer-checkout timing fixture. Preserve T001–T003 and
all original #23/#43 acceptance; a source checkpoint, local dry-run, or
green CI-image job does not complete them. Record the exact published source,
image digest and hosted job evidence at #23.
