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

FlagOS container image and wheel build infrastructure. Four layers are built
here for every vendor SDK line, all driven from [`configs.yaml`](configs.yaml):

| Layer | What it is | Built by |
|---|---|---|
| **Base images** | Vendor SDK + toolchain on Ubuntu 24.04 | `base/<vendor>-<backend>` Containerfiles |
| **Runtime images** | Base + Python venv + FlagGems + compilers (FlagTree / Triton) | `runtime/Containerfile` (one file, all backends) |
| **Wheels** | FlagTree, FlagGems, FlagCX, megatron-core, vllm/sglang plugins, … | `packaging/<component>/` |
| **App images** | Runtime + the app, installed single-step from the vendor PyPI wheel | `app/vllm/`, `app/sglang/`, `app/megatron/` |

📖 **Documentation: https://flagos-ai.github.io/release-info/**

The docs — supported backends, per-image environment, system package versions,
changelogs — are generated from `configs.yaml`, the `base/` Containerfiles and
[`.github/build-config.yml`](.github/build-config.yml), so they cannot drift
from the source. Edit the generator or the data, never the generated pages.

## Layout

| Path | What |
|---|---|
| `configs.yaml` | **Single source of truth**: vendors, backends, deps, compiler pins, Python version, image env, stack version |
| `base/<vendor>-<backend>` | Base image Containerfiles, one per backend |
| `runtime/Containerfile` | The one runtime Containerfile, parameterised by `scripts/build_runtime.py` |
| `app/<app>/` | App-layer Containerfiles (vllm, sglang, megatron training + rl) |
| `packaging/<component>/` | Per-component wheel and native-package lines; index in [`packaging/README.md`](packaging/README.md) |
| `scripts/` | Build, matrix, verify and docs scripts; index in [`scripts/README.md`](scripts/README.md) |
| `.github/build-config.yml` | Registry prefixes, per-backend runner labels, device flags, verify commands |
| `.github/workflows/` | All build/release/verify workflows — manual trigger, not push-driven |
| `docs/` | Hugo docs site, status matrix, release workbook; entry point [`docs/README.md`](docs/README.md) |
| `license-tool/` | Apache-2.0 header scanner / adder |

Deeper contracts — image naming, the config → CI matrix → docs data flow, the
dual-compiler runtime, per-vendor PyPI indexes — live in [`CLAUDE.md`](CLAUDE.md).

## Quick start

Preview then build a base image (pick a live backend — a backend with
`enabled: false` in `configs.yaml` is frozen and built by no matrix):

```bash
python scripts/build_base.py nvidia-cuda13.3 --dry-run   # print the docker command
python scripts/build_base.py nvidia-cuda13.3 --push      # build + push
```

Build a runtime image on top of it:

```bash
python scripts/build_runtime.py nvidia-cuda13.3 --dry-run
python scripts/build_runtime.py metax-maca3.10.1.11 --flaggems 5.4.0   # pin FlagGems
```

Inspect what CI would build:

```bash
python scripts/generate_matrix.py                        # every buildable backend
python scripts/generate_matrix.py nvidia-cuda13.3 metax-maca3.10.1.11
```

In CI, base and runtime images are built by the **Build Base Image (manual)** and
**Build Runtime Image (manual)** workflows: pick backends (or `all`) and whether
to push. A push is gated on a pending entry in that layer's changelog.

## Adding or updating a backend

- **Add a vendor / SDK line**: base Containerfile → `configs.yaml` block →
  `build-config.yml` runner label and device flags → matrix smoke → runtime
  verify → app layer. See the [vendor onboarding guide](https://flagos-ai.github.io/release-info/contribution/onboarding/).
- **Bump deps, compiler or SDK**: change `configs.yaml` only; the matrices,
  build args and docs all derive from it.

Cell-level verification state (app × backend × compiler) is recorded in
[`docs/status-matrix.md`](docs/status-matrix.md); release procedure is
[`docs/release-workbook.md`](docs/release-workbook.md).

## Security

See [SECURITY.md](SECURITY.md) for the supported versions and how to report a
vulnerability.
