<!--
 Copyright 2026 FlagOS Contributors

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License.
 -->

# FlagGems wheel builder

**`DESIGN.md` is the design of record** — why the pure-Python wheel needs no
container, where the cpp wheel and deb fit, and how each version is derived.
This file is only how to run it.

Builds the **pure-Python `flag_gems` wheel** from FlagGems source and uploads it
to the internal PyPI, daily.

Unlike `packaging/flagtree/` (which needs an old-glibc container to compile
native code), the pure-Python wheel is platform-independent (`py3-none-any`) and
needs **no vendor toolchain** — so this is a plain script plus a workflow.

The wheel version comes from **FlagGems' own `setuptools_scm`** (its git tags),
e.g. `flag_gems-5.4.0.dev580+gb89e0aeb8-py3-none-any.whl`. We do not inject a
version; the checkout just has to include tags.

> The per-vendor **C++ operator** wheels (`flag-gems-cpp-<vendor>`) are a
> separate, rarely-rebuilt artifact that *does* need a base image to compile —
> not built here. See `DESIGN.md` and the release path in
> `scripts/release_wheel.py` (`--package flag_gems`).

## Build

`build.sh` only builds (uploading is the workflow's job):

```sh
# from a ref (default: master)
FLAGGEMS_REF=master ./build.sh

# from a local clone, offline
FLAGGEMS_REPO=/path/to/FlagGems ./build.sh

OUTDIR=/tmp/wheels ./build.sh        # choose the output dir (default ./wheels)

# RC line: stamp this version instead of deriving one from the tags
FLAGGEMS_REF=release/v5.5.0 FLAGGEMS_RC_VERSION=5.5.0rc1.post20261211 ./build.sh
```

It clones FlagGems (with tags), runs `pip wheel . --no-deps`, and fails loudly
if the result isn't a `py3-none-any` wheel (a platform tag would mean the build
hit the C++ backend — wrong ref or packaging).

## Daily workflow (both lines)

`.github/workflows/flaggems-wheel.yml` builds the pure-Python wheel from two
lines in one matrix — they differ only in ref, version and lane, so they are
rows rather than workflows:

| Line | Ref | Version | Lane |
|---|---|---|---|
| `daily` | `master` | setuptools_scm, `<next>.dev<UTC date>` | `flagos-pypi-daily` |
| `rc` | `packaging/flaggems/rc.yaml` | `<rc>.post<UTC date>` | the candidate lane from `configs.yaml` `version:` |

- **Schedule** (daily, 01:17 UTC) → builds and **uploads** both lines.
- **Manual dispatch** → inputs `lines` (`daily`, `rc`, or both),
  `flaggems_ref`, `pypi_repo`, and `upload` (default `false`, so building from a
  branch is safe). Always uploads the wheel as a GitHub Actions artifact for
  inspection.
- Upload target: each line's own lane, unless `pypi_repo` names one.
  Auth via the org secret `NEXUS_TOKEN` (`user:token`).

The daily build is reachable from inside a runtime or app image without a
rebuild: `docker run -e FLAGGEMS_VERSION=latest` installs the newest wheel on
that line at container start (`-e FLAGGEMS_VERSION=<version>` for a release).
See `docs/content/en/usage/_index.md` ("Choosing a FlagGems version").

### The RC line

The `rc` row keeps the candidate lane advancing between RC tags without a
manual dispatch. Same idea as `flagtree-rc-daily.yml`, but one row here because
the wheel is platform-independent: no backend matrix, no builder stage.

- **Ref and version base**: `packaging/flaggems/rc.yaml` — the release branch
  and the RC the line builds on (`release/v5.5.0` / `5.5.0rc1` today). Bump
  both when the cycle cuts the next RC.
- **Version**: `<version_base>.post<UTC date>` (`5.5.0rc1.post20261211`). The
  branch tip is past the RC tag, so `build.sh`'s own derivation would read
  "next patch" (`5.5.0rc2.dev<date>`) — a build of neither this RC nor the
  next. `FLAGGEMS_RC_VERSION` stamps the version instead; a `.post` sorts
  above the RC it follows and below the next one, so `--pre` picks it up.
- **Index**: the candidate lane derived from `configs.yaml` `version:`
  (`2.3.0` → `flagos-pypi-230`), plain `flag_gems`, never a vendor index or
  daily — an RC there is what the next runtime rebuild would install as the
  release.
- **Not catalogued**: these wheels land in `packaging/packages.yaml` only if
  `gen_wheel_info.py` accepts the lane. `<rc>.post<date>` carries neither a
  `.dev` nor a `+g<sha>` marker, so the digit-only lane is what skips them —
  an RC is not a release the site offers.

## Release workflow, and the RC lane


`.github/workflows/wheel-release.yml` dispatches with `package=flag_gems` and
`ref=<tag>` (the wheel version comes from the tag) and publishes the same
`py3-none-any` wheel to every vendor index, hosted and daily, then opens the
`update-config` PR that moves `configs.yaml` `flaggems:`.

`pypi_repo` replaces that fan-out with one named repo — the release cycle's
candidate lane (`flagos-pypi-230`):

```sh
gh workflow run wheel-release.yml -f package=flag_gems -f ref=v5.5.0rc1 -f pypi_repo=flagos-pypi-230
```

Nothing then reaches a vendor index, hosted or daily, and `update-config` is
skipped. The cpp wheel follows the same input.
