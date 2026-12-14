# torch-fl — Torch-FL device-plugin wheel

FlagGems operators exposed as a custom PyTorch device (`flagos`). The wheel is
**backend-specific**: it links the vendor's libtorch and FlagTree, so each
platform gets its own wheel and its own vendor index. It never goes to
`flagos-pypi-hosted`.

- Upstream: `https://github.com/flagos-ai/Torch-FL`, release branch **`2.10`**
  (tag `v2.10.0`). The branch names the PyTorch minor line; the build pins
  `torch>=2.10,<2.11`.
- Version: computed by its own `setup.py` — torch minor plus the platform's
  `wheel_local` from `cmake/flagos_platforms.json` (e.g. `2.10.0+cuda13.3`).
  Nothing here types a version.
- Workflow: `.github/workflows/torch-fl-wheel.yml`.

## Build environment: the upstream CI images

Our backend images cannot build this line: most have moved past torch 2.10
(`nvidia-cuda13.3` is on 2.13), and the build refuses a torch outside
`>=2.10,<2.11`. Each platform therefore builds inside the image Torch-FL's own
CI uses for that platform, referenced exactly as upstream pins it.

| platform | vendor index | wheel local | python | build image |
|---|---|---|---|---|
| `cuda` | `flagos-pypi-nvidia` | `cuda13.3` | cp312 | `flagos-dev/pytorch-plugin-fl@sha256:eea3302e…` |
| `ascend` | `flagos-pypi-ascend` | `cann9.0.0` | cp311 | `flagtree/flagtree-ascend3.5-910c-py311-cann9.0.0-ubuntu22.04-aarch64:202608-torch2.10.0-vllm0.20.2` |
| `dcu` | `flagos-pypi-hygon` | `dtk2604` | cp310 | `flagos-dev/pytorch-plugin-fl:manual-20260816-dcu-ci` |
| `metax` | `flagos-pypi-metax` | `maca3.8.1.3` | cp312 | `flagos-dev/pytorch-plugin-fl:manual-20260731-metax-dev` |
| `musa` | `flagos-pypi-mthreads` | `musa5.2.0` | cp310 | `registry.mthreads.com/mcconline/musa-pytorch-release-public@sha256:13f7375a…` |
| `ppu` | `flagos-pypi-thead` | `ppu2.0.0` | cp312 | `flagos-dev/pytorch-plugin-fl:manual-20260811-ppu-dev` |
| `gcu` | `flagos-pypi-enflame` | `tops1.9.10` | cp312 | `flagtree/flagtree-enflame3.6-py312-torch2.10.0-ubuntu24.04@sha256:fadc6e46…` |

`tsingmicro` and `bpu` carry no `pypi_lane` upstream, so they have no row.

The `image` dispatch input overrides the table for one run, one platform at a
time. The metax row needs it: its pinned CI image bakes `FLAGOS_WHEEL_LOCAL` to
`metax3.8.0` and ships MACA 3.8.0, so it can only produce `+metax3.8.0`. The
MACA 3.8.1.3 wheel is built in that backend's own runtime image
(`flagos-runtime/flagos-runtime-metax-maca3.8.1.3:2.2.0`), which carries the
3.8.1.3 SDK and leaves `FLAGOS_WHEEL_LOCAL` unset — so `setup.py` takes
`maca3.8.1.3` from the platform table above.

That image also needs the row's `vendor_torch_version`: the `2.10` hook lists
`TORCH_FL_VENDOR_TORCH_VERSION` in its `export_ci_env` call but assigns it only
on its `/opt/vendor-libtorch` branch, while the runtime image takes the
`/flagos` branch — and `export_ci_env` reads every listed name through
`${!name}`, which aborts under `set -u`. The row hands in `2.10.0`, the ABI the
hook's other branch declares and the line the image's vendor torch asserts.

## Build

Inside the platform image, from the cloned branch:

```bash
bash .github/scripts/set_env.sh --platform <platform>   # sets FLAGOS_ACCELERATOR
python -m build --wheel --no-isolation
python scripts/tools/torch-fl-preflight --wheel dist/*.whl \
  --platform "$FLAGOS_ACCELERATOR" --check-build-env
```

The preflight is upstream's own gate: it fails on a wheel whose build
environment does not match its platform, which is the failure mode a
wrong-image build produces (a green build with a mislabelled ABI).

## Publish

`upload` defaults to false. When set, the wheels go to each platform's vendor
index through `packaging/upload/upload-wheels.sh` (never twine on the runner),
and the step leaves one manifest line per wheel; the shared record job turns
them into `packaging/packages.yaml`.
