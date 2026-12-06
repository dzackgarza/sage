# Implementation plan: Research image and actual consumer revision evidence

Authority: [#23](https://github.com/dzackgarza/sage/issues/23), source revision `954defbe46efcd096167c1494fd25865482f047e`, issue updated 2026-12-05T13:31:53Z. The original issue retains its complete acceptance.

Use .github/workflows/research-environment-image.yml, Dockerfile, actual package sync and installed-source attribution at its owner. The duplicate checkout failed in run 42870898584 (4365edbea6); attribution failed in run 45574583023 (648dbc4921d7). Current source already adds safe.directory to consumer workspaces and separates the consumer CI image in 819ef8c8. Read actual successful run 47289136473 at 819ef8c8 and its job records before any change. Reuse actual accepted publication only for the exact source and consumer inputs it exercised.

Inspect the actual sage-extensions timing.current_commit() evidence and existing consumer source-revision assertions. Repair only demonstrated remaining failures with real focused reproduction. Use existing Actions image and consumer acceptance evidence; do not repeatedly download the 12 GB image, substitute PRoot ownership or run whole image builds in the edit loop. Preserve earlier blocked-worker evidence at its exact environment boundary.
