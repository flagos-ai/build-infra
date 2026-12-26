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

# build-infra

The build-and-release hub of the FlagOS software stack:

- **Vendor platform bring-up**
  - Defines and builds the base images for the accelerator backends that FlagOS supports, including vendor UMD and SDK.
  - Drives the build and verification of runtime images using a single Containerfile combined with a declarative dependency matrix (`/configs.yaml`).
  - Generate and refresh image descriptions automatically and publish them on the [release-info](https://flagos-ai.github.io/release-info/) site and harbor.baai.ac.cn container registry.
  - Maintain image changelogs and ensure image usability.
- **Package production and delivery (external)**
  - Builds and publishes wheels for major FlagOS projects at release time.
  - Builds and publishes native packages (debian, rpm) for major FlagOS projects at release time.
- **Package production and delivery (internal)**
  - Builds and maintains the builder images for projects like FlagCX, FlagTree;
  - Builds and delivers daily wheel packages for dev/test teams including FlagGems, FlagGems-vllm, FlagTree, etc.
  - Maintains pipelines for repacking upstream projects such as vLLM, megatron for ease of installation.
  - Builds and delivers dependent packages such as transformerengine, flash_attn for some platforms.

## What it builds

All artifacts are based on a single source of truth, i.e. `/configs.yaml`, which encodes the global stack release version along with dependencies, compiler pins, Python versions, image environment for each and every vendors/backends.


| Layer              | What it is                                                                                            | Ref                                              |
| ------------------ | ----------------------------------------------------------------------------------------------------- | ------------------------------------------------ |
| **Base images**    | Vendor SDK + toolchain on Ubuntu 24.04                                                                | `base/<vendor>-<backend>` Containerfiles         |
| **Runtime images** | Base + Python + FlagGems + compilers (FlagTree / Triton) + FlagCX                                     | `runtime/Containerfile` (one file, all backends) |
| **Wheels**         | FlagTree, FlagGems, FlagCX, megatron-core, vLLM/SGLang plugins, TransformerEngine, Flash-Attention, … | `packaging/<component>/`                         |
| **App images**     | Runtime + the application framework including vLLM, SGLang, Megatron-Training etc.                    | `app/vllm/`, `app/sglang/`, `app/megatron/`      |

The CI workflows in `.github/workflows/` are grouped by what they produce;
`configs.yaml` feeds every matrix, build-arg set and generated page:

```mermaid
flowchart TB
    CFG["configs.yaml<br/>single source of truth"]

    %% ── Level 1: production ──
    subgraph IMAGES["Images"]
        direction LR
        BASE["Base images"]
        RUNTIME["Runtime images"]
        BUILDERS["Builder images"]
    end
    BASE --> RUNTIME

    subgraph WHEELS["Wheels and native packages"]
        direction LR
        CORE["Core libraries<br/>FlagTree · FlagGems · FlagCX"]
        VPLUGIN["vllm-plugin-FL"]
        SGPLUGIN["sglang-plugin-FL"]
        MGPLUGIN["megatron-LM-FL"]
        TEFL["TE-FL"]
        TORCHFL["Torch-FL"]
        APPWHEELS["App wheels<br/>vLLM (repack) · Megatron"]
        OPLIBS["Operator libs<br/>flaggems-vllm · flaggems-sglang<br/>flag_attn · flagsparse · flag_blas<br/>flag_audio · flagfft-codegen"]
        NATIVE["Native packages<br/>deb · rpm"]
    end

    %% ── Level 2: app images ──
    subgraph APPS["App images"]
        direction LR
        VAPP["vLLM"]
        SGAPP["SGLang"]
        MGAPP["Megatron"]
    end

    %% ── Level 3: assurance and delivery ──
    subgraph ASSURANCE["Verification and delivery"]
        direction LR
        VERIFY["Verification"]
        DOCS["Docs and governance"]
        RELEASE["Release lanes"]
    end

    CFG --> IMAGES
    CFG --> WHEELS
    BASE --> APPWHEELS
    RUNTIME --> APPWHEELS
    BUILDERS --> CORE
    BUILDERS --> NATIVE
    CORE --> VPLUGIN
    CORE --> SGPLUGIN
    CORE --> TEFL
    CORE --> TORCHFL
    VPLUGIN --> VAPP
    SGPLUGIN --> SGAPP
    TEFL --> MGPLUGIN
    MGPLUGIN --> MGAPP
    APPWHEELS --> VAPP
    APPWHEELS --> MGAPP
    OPLIBS --> VAPP
    OPLIBS --> SGAPP
    NATIVE --> RELEASE
    WHEELS --> RELEASE
    VAPP --> VERIFY
    SGAPP --> VERIFY
    MGAPP --> VERIFY
    VERIFY --> DOCS
    DOCS --> RELEASE
```

The wheel builds fall into five groups: **Core libraries** (FlagTree the
compiler, FlagGems the operator library, FlagCX the communication library);
**Repack** (vLLM, whose upstream wheel is repacked so installs cannot
overwrite the version matrix underneath); **FlagOS plugins**
(vllm-plugin-FL, sglang-plugin-FL, megatron-LM-FL); **FlagOS offerings**
(Torch-FL, the unified wrapper over vendor torch, and TE-FL, the unified
wrapper over vendor TransformerEngine); and **Operator libs** (flaggems-vllm
for the vLLM app and flaggems-sglang for the SGLang app).


### Packages

The repo provides facilities and workflows for project packaging:

- **FlagOS wheels.** `packaging/<component>/` builds wheels for the stack's
own components and for app/plugin forks, then publishes them to the
per-vendor PyPI indexes (with a shared candidate lane for a release cycle).
- **vLLM and SGLang:** These follow a repack flow  
(`packaging/script/repack.py` + `packaging/<app>/build-and-repack.sh`): an upstream sdist is repacked inside a backend's runtime image, with its dependency METADATA rewritten. A `+flagos`  
wheel is republished so an app install cannot pollute the established package pins underneath.
- **Megatron:** is a fork-source wheel: it is built from the Megatron-LM-FL fork inside the backend's runtime image, keeping the vendor torch/triton/FlagGems matrix intact.
- **Native packages:** The **Native Deb/RPM** and **Noarch Deb/RPM** workflows
release components as `.deb` / `.rpm` packages, and
`packaging/flagcx/` additionally builds FlagCX itself in three channels —
`.deb` packages from the backend's base image, wheels for the vendor PyPI
from its runtime image, and builder-toolchain images where a runtime image
carries no device toolchain. `scripts/flagos-install.sh` installs FlagOS
from these published native-package repositories on supported Linux
distributions.
- **Builder images:** The repo also publishes package-build infrastructure:  
**FlagTree Builder** builds and publishes the per-backend builder stages of
`packaging/flagtree/`, and **FlagCX Builder** does the same for
`packaging/flagcx/` — so a wheel build runs on a published builder image
rather than reinstalling the toolchain from scratch each time.

For offline installation, `scripts/build_bundle.py` assembles the
self-contained installer bundle defined by FEP-0139; `--push` uploads it to the
FlagOS filestore.

## Daily flows

**Build an image.&#160;** In CI, **Build Base Image (manual)** and **Build Runtime Image (manual)** pick
backends (or `all`) and whether to push; a push is gated on a pending entry in
that layer's changelog, and the record step dates the entry and opens a PR.
Backend rows marked `enabled: false` in `configs.yaml` are frozen out of every
build matrix while their spec and docs remain.

**Build and publish wheels.** `packaging/<component>/` holds the build
recipes; the matching workflows build them on per-backend builder images and
upload to vendor-specific PyPI indexes. The **FlagTree Daily Wheel** and
**FlagTree RC Daily Wheel** workflows are scheduled refresh lines for the
main and release-candidate lanes. Every published wheel is recorded into
`packaging/packages.yaml` by **Record Wheel Info** — the facts
(`pypi_index`, `python`, `os`, `arch`) come from the publish step itself, not
from hand-edits. `scripts/pypi_lane.py` and `scripts/rc_pins.py` resolve the
release-candidate PyPI lane from `configs.yaml version:`.

**Daily builds for dev and test.** Beyond release-time packaging, scheduled
workflows refresh the internal wheel lines that dev and test teams consume:
**FlagTree**, **FlagGems** and **FlagGems-vllm** build nightly from their
main branches and publish to the internal PyPI indexes, so downstream apps
always test against the latest stack.

**Verify and admit a backend.** `scripts/verify_base.py` and
`scripts/verify_runtime.py` run the vendor verify command and a FlagGems op
inside the image. For app-layer admission, the **Verify Driver** workflow
walks pending app × backend × compiler cells in
`packaging/*/status_matrix.*.yaml`, runs real workloads on self-hosted nodes,
dispatches app-image builds for passes, and opens PRs with the results.
`scripts/verify-debug-loop` reproduces failed cells locally over SSH.
Cell semantics and the release procedure live in
[`docs/status-matrix.md`](docs/status-matrix.md) and
[`docs/release-workbook.md`](docs/release-workbook.md).

**Debug on a node.** Every build workflow starts with
`scripts/check_disk_space.py`, which checks the Docker/containerd data-root
filesystem before building (see [`docs/runner-disk-migration.md`](docs/runner-disk-migration.md)).
Runner labels and SSH aliases per backend come from
`.github/build-config.yml runners`, read only through
`scripts/runner_info.py`.

**Cut a release.** Bump `version:` and `flaggems:` in `configs.yaml`, tag, and
follow the release-candidate lane described in the release workbook. RC
runtime/app builds install from the candidate index instead of the release
pins, so a candidate can be built and published beside the release tag.

## Governance and consistency

- **Generated documentation.** The release-info pages, in-repo image readmes
and Harbor descriptions are generated by `scripts/docs/gen_data.py` and
`scripts/docs/gen_descriptions.py` from `configs.yaml`, the base
Containerfiles and `.github/build-config.yml`. Edit the generator or its
data sources, never the generated pages.
- **Verification status.** App × backend × compiler state is the status
matrix; `scripts/render_status_matrix.py` renders it, and a pre-commit hook
plus **Status Matrix Consistency** CI backstop block commits that drift.
- **Knowledge indexes.** `scripts/docs/check_knowledge.py` enforces that
every workflow file, skill, vendor page and doc stays reachable from the
documented entry points (**Knowledge Index** workflow).
- **Copyright / license headers.** `license-tool/scan_headers.py` audits a
repository read-only for missing or non-conforming headers;
`license-tool/add_headers.py` applies Apache-2.0 headers in dry-run or
YAML-driven mode. All source files carry the Apache-2.0 header used here.
- **Release plumbing.** Native `.deb` / `.rpm` signing is tested by
**Release Verify Self-test**; **SDK section reminder** comments on base
Containerfile PRs to keep the `sdk:` inventory in `configs.yaml` current;
`scripts/record_image.py` and `scripts/gen_wheel_info.py` share the
git/GitHub operations that turn builds into record PRs.

## Layout


| Path                       | What                                                                                                                           |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `configs.yaml`             | **Single source of truth**: vendors, backends, deps, compiler pins, Python version, image env, app launch flags, stack version |
| `base/<vendor>-<backend>`  | Base image Containerfiles (plus generated per-image readmes)                                                                   |
| `runtime/`                 | The one runtime Containerfile, its changelogs and generated descriptions                                                       |
| `app/<app>/`               | App-layer Containerfiles for vLLM, SGLang and Megatron training/RL                                                             |
| `packaging/<component>/`   | Wheel and native-package build lines; index in [`packaging/README.md`](packaging/README.md)                                    |
| `scripts/`                 | Build, matrix, verify, release and docs-generation tooling; index in [`scripts/README.md`](scripts/README.md)                  |
| `.github/build-config.yml` | Registry prefixes, per-backend runner labels, device launch flags, verify commands                                             |
| `.github/workflows/`       | All image, wheel, package, verify, docs and governance workflows                                                               |
| `docs/`                    | Hugo docs site source, status matrix, release workbook; entry point [`docs/README.md`](docs/README.md)                         |
| `license-tool/`            | Apache-2.0 copyright-header scanner and adder                                                                                  |
| `attic/`                   | Retired backend rows, kept rather than deleted                                                                                 |


Deeper contracts — image naming, the config → CI matrix → docs data flow,
the dual-compiler runtime, per-vendor PyPI indexes and agent collaboration
rules — live in [`CLAUDE.md`](CLAUDE.md) and
[`docs/agent-protocol.md`](docs/agent-protocol.md).

## Security

See [SECURITY.md](SECURITY.md) for the supported versions and how to report a
vulnerability.
