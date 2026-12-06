# fast-hadamard-transform — CUDA extension wheel

Builds `fast_hadamard_transform` for the nvidia backends, ABI-locked to each
backend's runtime torch.
Workflow: `.github/workflows/fast-hadamard-transform-wheel.yml`.

## Why a self-build

The PyPI sdist carries **no `csrc/`** — only `setup.py` and the Python
package — so no install of it can compile the extension, with or without nvcc
(issue #1892). The GitHub tag archive has `csrc/`; that is what this line
builds from, resolved to a commit in `set-matrix` so the fetch is pinned.
Build `1.1.0.post2` or later: `v1.1.0` still uses `at::cuda::CUDAGuard`, which
torch ≥ 2.6 removed from that header, so it will not compile against 2.13.

Upstream's own prebuilt wheels stop at torch 2.10; against our 2.13 they do not
exist, and `CachedWheelsCommand` would otherwise `urlretrieve` one built for
cu12.2 regardless of the local CUDA line — hence `FORCE_BUILD`.

## The wheel

| Backends | build base | torch |
|---|---|---|
| `nvidia-cuda13.0.3` / `nvidia-cuda13.3` | `cuda:13.0.3-devel` | 2.13.0+cu130 |

Built on the nvcr **devel** image (the flash-attn / transformer-engine-nvidia
pattern); the runtime image has no nvcc. One build per CUDA line, on its lowest
minor: CUDA is forward compatible and torch's `version.cuda` is the only ABI
variable. `setup.py` hardcodes the platform tag as `linux_x86_64`, so the line
is x86_64 only — an aarch64 vendor needs its own build.

## Version and arch

Version is upstream's public `1.1.0` plus a PEP 440 local segment naming the
ABI: `1.1.0+fl.cu130.torch213`. The label is what lets a second (cuda, torch)
pair sit beside it on one index without overwriting it; consumers that care
should install the full local version, since an unpinned install takes the
highest.

`setup.py` pins its own gencode list (7.5 through 12.1, behind nvcc version
conditionals) and reads no arch env var, so the build **patches** that block
to `FHT_CUDA_ARCHS` (`80;90` = A100 / H20) and fails if the block moved or the
toolkit does not list an arch. `install_requires` declares an unpinned `torch`
(upstream's); in the runtime image the pinned torch already satisfies it, so
pip leaves it alone.

## Build

```bash
docker build \
  --build-arg BASE_IMAGE=nvcr.io/nvidia/cuda:13.0.3-devel-ubuntu24.04 \
  --build-arg TORCH_PIN=torch==2.13.0+cu130 \
  --build-arg FHT_COMMIT=e7706faf8d1c3b9f241e36860640ad1dac644ede \
  -f Containerfile packaging/fast-hadamard-transform/

cid=$(docker create <image>)
docker cp "$cid:/wheels/." ./wheels/ && docker rm "$cid"
```

The build asserts interpreter and torch, gates the wheel's filename, version,
extension `.so` and METADATA, then imports it — a broken wheel fails
`docker build` and never reaches the upload.
