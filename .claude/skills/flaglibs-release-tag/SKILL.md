---
name: flaglibs-release-tag
description: >-
  Cut formal release tags for static-version FlagLibs repos and validate the
  wheel build and catalog PR against the source tree's version. Trigger on cut
  a FlagLibs release tag / release FlagLibs wheels / catalog PR is missing
  wheel rows. NOT for: publishing other component wheels (see publish-wheel),
  building app images, or rolling an app version.
---

# FlagLibs Release Tag & Wheel Checklist

Applicable to the static-version FlagLibs repos (flagsparse, flag_blas, flag_audio, flagfft-codegen, flaggems_vllm, flaggems_sglang, flagrand, flagtensor, flagcv — anything with `scm: false` in `packaging/flaglibs/build-config.yaml`).

## Never cut a formal release tag on a branch whose version number is still a pre-release

The wheel's version comes from the source tree's own `pyproject.toml` (or `setup.py` / `setup.cfg`) for static-version packages — NOT from the git tag name. Cutting tag `v0.4.0` on a branch whose version is still `0.4.0rc1` produces a `0.4.0rc1` wheel that `gen_wheel_info.py` silently skips (pre-release / branch-head), so the catalog PR gets only a fraction of the rows and the formal release never reaches packages.yaml.

### Before cutting the tag (per repo, per release line)

1. Locate the release branch (e.g. `0.4.0-rc2` → formal release for `v0.4.0`).
2. Read `pyproject.toml` on that branch and confirm `version` is the **formal** version (`0.4.0`, no `rc` suffix, no `.dev`). If it is still an `rc`/`dev` string, fix the version on the release branch FIRST — via a normal PR, merged and verified — then cut the tag on the merge commit.
3. Never cut the tag from the previous release's tag; always cut from the release branch HEAD (or the bump-commit itself).

### Before triggering the wheel build

4. Dispatch the build with per-lib refs; use the **tag name** for `scm: true` libs (setuptools_scm derives from tags) and the **tag name** for static libs only after step 2 is done.
5. After the build run, cross-check the built wheel filenames against the expected formal versions. A wheel filename with `rc` or `dev` in it means the version bump was missed — do not upload, fix step 2 and rebuild.

### After the build and upload

6. The catalog PR (opened by the flaglibs-wheel workflow) must contain one row per formal wheel. If it contains fewer rows than expected formal releases, check the build log for `skipped` notes — a skipped row means the wheel carried a pre-release / dev version and the tag or bump was wrong. Fix and re-run; never merge a partial catalog PR as-is.
7. `packages.yaml` rows must have `desc_zh` / `desc_en` filled in before merge — amend the record PR when they are stubs.

## Historical pitfall (2026-12-28)

We bumped refs to `v0.x.0rc1`, then cut formal `v0.x.0` tags on release-branch heads whose `pyproject.toml` still said `0.x.0rc1`. Build ran fine, upload succeeded, but 9 of 11 wheels carried `rc1` / `dev1` versions and `gen_wheel_info.py` skipped all of them — packages.yaml PR #2493 recorded only 2 rows instead of 13. All 9 repos had to be version-bumped, re-tagged, and rebuilt.
