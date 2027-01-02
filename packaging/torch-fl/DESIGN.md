# torch-fl packaging — design

Status: **implemented.** `README.md` is the operator-facing companion (the
platform/build-image table and the run recipe); this file is the design of
record — why, not what. The live facts are `.github/workflows/torch-fl-wheel.yml`
(the dispatch matrix) and upstream's `cmake/flagos_platforms.json` (the wheel
labels).

Goal: expose the FlagGems operators as Torch-FL's `flagos` device on every
backend, one wheel per platform, each ABI-locked to the vendor torch and
FlagTree the backend actually runs.

## Context

Torch-FL is a device-plugin line, not a fork fork: it links vendor libtorch and
FlagTree, so a wheel built against one backend's ABI cannot serve another. That
makes this the only wheel line in `packaging/` whose build environment is
chosen per platform from **upstream's own CI images**, not from one of our
builder/runtime images.

| Property | Choice |
|---|---|
| Product | one `torch_fl` wheel per platform |
| Wheels | backend-specific, ABI-bound (vendor torch + FlagTree) |
| Version | Torch-FL's own `setup.py` (torch minor + platform `wheel_local`) |
| Build env | Torch-FL upstream's CI image for that platform |
| Distribution | per-vendor index, never `flagos-pypi-hosted` |

### Decisions taken

| Question | Decision |
|---|---|
| Why upstream CI images, not ours | Our backend images have moved past torch 2.10 (`nvidia-cuda13.3` is on 2.13), and the build refuses a torch outside `>=2.10,<2.11`. Using the image Torch-FL's own CI uses for each platform keeps the toolchain and ABI line exactly upstream's, instead of forking a parallel build environment |
| Per-platform build env, one matrix | `torch-fl-wheel.yml` hardcodes the platform/build-image/python/runner table. The `image` dispatch input overrides it for one run, and only for exactly one platform — mixing build environments in one fan-out is invalid by construction |
| Version | Computed upstream: torch minor plus the platform's `wheel_local` from `cmake/flagos_platforms.json` (e.g. `2.10.0+cuda13.3`). Nothing in build-infra types a version |
| Platform gate | Upstream's `torch-fl-preflight --check-build-env` runs in the same container as the build and fails loudly on a wheel whose build environment does not match its platform — the failure mode a wrong-image build produces is a green build with a mislabelled ABI, which is exactly what must never reach an index |
| The metax MACA 3.8.1.3 exception | The pinned upstream CI image bakes `FLAGOS_WHEEL_LOCAL=metax3.8.0` and ships MACA 3.8.0, so it can only produce `+metax3.8.0`. That wheel serves the MACA 3.8.0 line. The 3.8.1.3 backend line builds in **its own runtime image** (which carries the 3.8.1.3 SDK and leaves `FLAGOS_WHEEL_LOCAL` unset, so `setup.py` reads `maca3.8.1.3` from the platform table) and needs the row's `vendor_torch_version=2.10.0` — the `2.10` hook lists `TORCH_FL_VENDOR_TORCH_VERSION` in its `export_ci_env` call but only assigns it on its `/opt/vendor-libtorch` branch, while the runtime image takes `/flagos`; `export_ci_env` then reads every listed name through `${!name}` and aborts under `set -u` |
| Distribution | Each wheel goes to its platform's vendor index only (`flagos-pypi-nvidia`, `-ascend`, `-hygon`, `-metax`, `-mthreads`, `-thead`, `-enflame`). Never to `flagos-pypi-hosted`: the wheel is ABI-bound, and a generic index would let a mismatched install happen |
| Upload tool | `packaging/upload/upload-wheels.sh` (the shared container uploader), not twine on the runner — same reason as every other Nexus publish in this repo |
| Manifest | The build step leaves one `.wheel-info` line per wheel, and the shared `record-wheel-info` job turns it into `packaging/packages.yaml`. Unlike the daily pure-Python lines, a torch-fl publish is a catalog event, not a per-day churn event |
| `tsingmicro` / `bpu` | No wheel row: upstream carries no `pypi_lane` for them, so there is nothing to publish |
