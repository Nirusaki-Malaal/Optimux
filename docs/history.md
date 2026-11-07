# Development history and provenance

The original local implementation was developed as source edits and numbered
patch series. This repository preserves those patch stages, their exact hashes,
source manifests, reproduction helpers and research notes. The patch catalog
is [patch-history.json](patch-history.json).

The existing repository commits remain unchanged. Component import commits use
the actual import date. They are explicitly labeled as imports. No author dates
were backdated, no empty commits were added and no upstream work is relabeled
as original Optimux development. There is no verified four-week, 200-300-commit
Optimux history available to import. A numbered patch stage is not represented
as an old Git commit.

Upstream source repositories and pinned revisions remain recorded in the
component recipes. Changed NVIDIA and i915 source files are included as overlays
in addition to their patches, preserving upstream notices and licenses.

## Optional reconstructed archive

`history/reconstructed-source-catalog` is a separate retrospective archive.
Its 101 non-empty commits import the current source groups and 79 original
patch artifacts. Illustrative author timestamps span November 2026 solely for
archive presentation. They are not original or estimated development dates.
Committer timestamps retain actual archive creation times. Every archive
commit and its root disclosure file identifies this distinction. Main's actual
history is preserved; no force-push is used.
