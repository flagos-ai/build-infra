---
name: flagtree-wheel
description: >-
  FlagTree wheel build-line operations: editing packaging/flagtree/backends.yaml
  (daily/rc rows), switching a backend's tracked ref, and handling version
  mismatches. Trigger on: flagtree daily / flagtree wheel / backends.yaml /
  version_base / switch flagtree ref / flagtree version mismatch.
---

# FlagTree wheel build line

FlagTree wheels are built from source per backend; the build lines are declared
in `packaging/flagtree/backends.yaml` and consumed by `flagtree-builder.yml`,
`flagtree-wheel-daily.yml` and `flagtree-rc-daily.yml`.

Read first:
- `packaging/flagtree/backends.yaml` header comment (field semantics)
- `packaging/flagtree/DESIGN.md` (why, not what)
- `packaging/flagtree/README.md` (operator walkthrough)

## Rules

### 1. `version_base` must match the pinned `ref`

The `daily.version_base` field sets the public version segment of daily wheels
(`<version_base>.dev<UTC date>`). It **must equal** the version that the pinned
`daily.ref`'s upstream `get_flagtree_version()` declares (in FlagTree's
`python/setup_tools/setup_helper.py`, or root `setup.py` on older commits).

When switching a backend's `ref` to a different line, `version_base` must be
recalculated **in the same commit**. Leaving it at the old line's value produces
wheels whose version label contradicts their content (e.g. tag says `0.7.1` but
`import triton` reports `3.5.1` from the `0.7.0` line).

**Evidence:** 2026-11-23~12-01, ascend 9.2.1 daily published 9 wheels tagged
`0.7.1.dev*` while the pinned ref was still on `triton_v3.5.x` (base version
`0.7.0`). The mismatch was invisible in the version string alone; only
on-node `triton.__version__` exposed it.

### 2. Version mismatch → delete, never re-publish

If a published daily wheel's actual content does not match its version label
(check: `import triton; triton.__version__` inside the wheel's environment),
the correct action is to **delete the mislabeled wheel** from the index, not to
rebuild-and-rename. The content belongs to a different line; renaming does not
fix what is inside.

After deletion, confirm the index no longer carries the mislabeled version.

### 3. One backend per PR for drift fixes

Contract-drift fixes (cache key renames, stage assertions, builder rebuilds)
follow one-backend-one-PR discipline, same as `update-backend`. A new tarball
must be uploaded to filestore (`flagos-filestore/flagtree-deps`) by the user
before the builder can consume it.

## Related skills

- `update-backend` — build-layer changes that propagate through images
- `publish-wheel` — publishing a finished wheel to a vendor index
- `node-ops` — on-node verification mechanics
