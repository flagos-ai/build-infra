# FlagCX wheels — build-infra side

Status: **both nvidia rows build a wheel that carries their device bitcode, and it has been
verified end to end on h20** — built in the row's builder image, installed into the row's runtime
image, imported, with the bitcode and its header present. Published to the vendor index; `README.md`
holds the per-row state of every row on this channel.
`DESIGN.md` is the deb line's design of record; this file is the wheel line's, and it covers only
what build-infra decides. The FlagCX-side questions — what goes inside the wheel, what the public
API is — live in [flagos-ai/FlagCX#593](https://github.com/flagos-ai/FlagCX/issues/593), not here.

## Context

The deb line ships one package per backend. A wheel line ships the same library as Python
artifacts, so what differs is not the build but the **identity, pinning and install contract** —
deb has per-package names, `Provides:`, and apt's repo/suite; pip has none of the three.

## Decisions taken

| Question | Decision |
|---|---|
| Identity axis | `(vendor, backend, python, torch backend)`. One wheel per **backend**, not per vendor |
| Chip variants | No wheel variant per chip (910B/910C) — the chip is not a build input |
| Version label | PEP 440 local version label, derived from the backend key minus its `{vendor}-` prefix |
| Install contract | Exact pin only (`==`). A `>=` range is satisfied by every variant |
| Upload target | `flagos-pypi-{vendor}` (`configs.yaml:148`) — index per vendor, artifacts per backend. A `pypi_repo` input replaces it with one named lane, for the release-cycle RC (`flagos-pypi-230`) |

## Why one wheel per backend

- **The build cannot tell same-vendor backends apart, and that is not evidence that they agree.**
  Every build-side field is identical across a vendor's backends: ascend's rows differ in
  nothing at all (`make_flag`, `make_env`, `vendor_libs`, `assert`, `arch`, `glibc_floor`), and the
  other multi-backend vendors differ only in `deb`/`apt`/`glibc_floor`, which no build reads.
  Identical fields mean FlagCX has no knob for the difference — "cannot see it", not "the same".
  (The ascend rows *are* told apart, by the builder image they build in rather than by any
  FlagCX input: 9.2.1 is the first with a different python — 3.12, the runtime image's own, so the
  wheel tag separates it — and the first whose toolkit arrives as `Ascend-cann_…` instead of
  `Ascend-cann-toolkit_…`. Both state which environment the build runs in, not what it does.)
- **The deb line declines the same gamble.** Every multi-backend vendor except ascend has exactly
  one `default_for_vendor: true` variant; ascend has none. That flag is what makes a variant answer
  to the unqualified `Provides: libflagcx-<vendor>` (`flagcx-config.py:484`), so no ascend package
  claims to stand in for another.
- What deb can do and a wheel cannot: deb ships four ascend packages because each installs into a
  per-SDK image, which resolves the SDK axis at install time. A wheel has no equivalent exit — see
  Install contract below.

## What does not vary, and why

- **The chip is not a build input.** `grep 910` is empty across `makefiles/`, `flagcx/adaptor/` and
  `flagcx/include/`; `makefiles/ascend.mk` is flat with no conditional, and only
  kunlunxin/nvidia/nvidia_gencode branch at all. The chip is selected by the driver at run time.
- **The SDK version is not a build input either — it is a link-time presence.** `ascend.mk` pins
  `DEVICE_HOME`/`CCL_HOME` to `.../ascend-toolkit/latest` and links `-lascendcl` / `-lhccl` with no
  version in the path or the soname. A wheel therefore records *that* a vendor CCL was present, not
  which one, and any version of that library can satisfy the loader.
- **What does vary** is `FLAGCX_TORCH_BACKEND` ∈ {`vendor`, `flagos`}: different torch package
  (`torch_npu` vs `torch_fl`), a `-DFLAGCX_TORCH_BACKEND_FLAGOS` compile flag, and a `libflagos.so`
  link. The Python version varies with the torch extension, since `flagcx._C` is compiled.

## The build-toolchain image (the `builder` channel)

A wheel is built *inside* the backend's runtime image, and on the nvidia rows that image carries no
device toolchain at all — measured on `flagos-runtime-nvidia-cuda13.3:2.2.0`: no nvcc, no
`cuda_runtime.h`, no `include/cccl`, no `nccl.h`, no clang. A row whose wheel must install on
physical 22.04 hosts therefore publishes one more
artifact beside the wheel: an image that can be the wheel build's environment, self-contained on
ubuntu:22.04 (so the wheel's glibc floor is 2.35, not the runtime's 2.38), under the prefix
`build-config.yml` already reserved for builder images (`registry.prefixes.builder` = `flagos-dev`,
unconsumed until now). The nvidia rows are the ones that *need* it for the toolchain; the vendor
rows need it for the floor alone — their runtime image carries the SDK already, but is 24.04, so
their wheel would link GLIBC_2.38 without a 22.04 build.

| Question | Decision |
|---|---|
| Base | **ubuntu:22.04, self-contained** — never the runtime image, never a vendor `-devel` tag |
| Contents | python + torch pin + the row's SDK + `builder.extra_apt` + clang/llvm 22 + the wheel's build-only headers (nvidia rows); python + torch pin + the vendor SDK tarball, no clang/LLVM/NCCL (vendor rows, iluvatar excepted — its SDK carries its own clang + llvm tools) |
| Which rows | Only those declaring `builder.enabled` — the nvidia rows because their runtime image lacks the toolchain, a vendor row because its wheel needs the 22.04 floor; a runtime image that already carries both the toolchain and a 22.04 floor needs none |
| Recipe | `Containerfile.builder-nvidia` for the nvidia rows; a vendor row names its own via `builder.containerfile` (`Containerfile.builder-hygon-dtk26.04` is the first) — the SDK is a tarball/run into `/opt`, not the CUDA apt repo, so the install steps are not shareable |
| Acceptance | Compiling that row's device bitcode inside the built image (nvidia rows), or importing the pinned torch against the carried SDK (vendor rows — they publish no bitcode, so the torch import is the proof the wheel build stands in for), in CI, before the push. iluvatar is the vendor-row exception: it ships bitcode too, compiled and validated by the SDK's own clang + llvm tools, so its acceptance is the torch import (its `import torch` is the SDK-floor proof) and not the nvidia `make` |

A recipe's file name states the rows it serves: `Containerfile.builder-<vendor>`
when one recipe serves a vendor's every row (the two nvidia rows share one, as
do ascend's six and metax's two), and `Containerfile.builder-<vendor>-<suffix>`
when the vendor needs more than one — where `<suffix>` is the backend key's own
tail. Two rules follow from that: the vendor token is the `configs.yaml` vendor
key, never the FlagCX adaptor family (`tsingmicro`, not `tsm`; `iluvatar`, not
`iluvatar_corex`); and once a vendor has a second recipe, *every* one of its
recipes carries its suffix, so no file silently stands for one particular SDK.

A vendor-SDK row (hygon, metax, …) that publishes a builder gets the same
self-contained 22.04 environment, but its recipe is its own file rather than
`Containerfile.builder-nvidia`: the SDK is a tarball or a `.run` unpacked into `/opt`,
and the interpreter is the row's own (hygon is python 3.10 from jammy itself, no
deadsnakes PPA), so the shared file's CUDA-apt + NCCL-extract + LLVM steps do not
apply and its nvidia-3.12 python does not either. The builder channel's *inputs*
are unchanged — `flagcx-config.py` hands the vendor row the same `BUILDER_*`
names, and `build-flagcx-builder.sh` picks the recipe from `builder.containerfile`
(empty = the shared nvidia file) — but the vendor row carries no device bitcode
(the iluvatar rows now do, via FlagCX #668, yet still verify by the torch import:
their bitcode is produced and validated by the SDK's own clang/llvm tools, which
are 22.04-clean, so the import is the only floor the nvidia `make`-and-assert
step would add), so its verification is the torch import (see
`verify-flagcx-builder.sh`) rather than the `make` the nvidia rows run. ascend is the same shape on
arm64: its vendor torch is `torch==<ver>+cpu` plus the `torch-npu` bridge, so `import torch` is
pure-CPU and the SDK-floor proof is `import torch_npu`, which dlopens the CANN toolkit libs. One
recipe (`Containerfile.builder-ascend`) serves the family because flagcx links only
`-ltorch_npu -lascendcl -lhccl`; the two 8.5.0 rows are off the wheel channel until the
adaptor stops calling APIs that SDK lacks. The toolkit alone does not ship those link-time presences —
`libhccl.so` and the canonical `<hccl/hccl.h>` come in the chip ops package, which also wires the
arch-rooted `lib64/devlib/include` links — so the recipe installs toolkit **plus** the ops package
(no nnal/ATB: the import never reaches it), and the 910b/910c split reaches the builder as the ops
installer's chip token (`builder.ops_product`, 910b vs A3). Two rows of one CANN version still
build the same wheel bytes, since the wheel links the sonames only, never the ops binaries. Four
inputs differ across rows: `sdk_version`, `toolkit_product` and `ops_product`, which together spell
the two installer filenames — the toolkit's own name changed (`Ascend-cann-toolkit_<ver>_…run` on
8.5.0, `Ascend-cann_<ver>_…run` from 9.0.0 with the toolkit inside and no separate `-toolkit` file),
so that token is stated per row like the chip token is — and `python_version`, the row's own:
3.11 through 9.0.0, 3.12 on 9.2.1, because the wheel is a `cp3X` extension and the tag has to
match the runtime image it is delivered to. sunrise is the same
shape back on amd64, python 3.10 from jammy itself, torch `2.11.0+cpu` plus the `torch-ptpu` bridge:
its SDK (TangRT/PCCL/taDNN/taBLAS, four installers) and torch are all already 22.04-clean, so the
builder is the enflame shape — toolchain floor only, no reglib work. The one thing that differs is
the SDK-floor proof: `import torch_ptpu` probes the device in a constructor and aborts device-less,
so the probe (and `verify-flagcx-builder.sh`) dlopens the two sonames FlagCX's own link names —
`libpccl.so`, `libtangrt_shared.so` — instead, and the full bridge import is left to the wheel build,
which runs with the row's device flags. tsingmicro (`Containerfile.builder-tsingmicro`) is
the same shape again: the SDK's four installers (validation suite + runtime + ccl + profiler —
libtccl's closure reaches into the profiler's lib) and torch `2.11.0+cpu` are all 22.04-clean, so
the builder is the enflame shape. Its bridge is `torch_txda`, the sunrise probe shape again — the
TXDAHooks constructor probes `txGetDeviceCount` and aborts device-less — so the SDK-floor proof is
`import txops` (the binding import that CDLLs libtxdnn RTLD_GLOBAL and imports pytxdnn without a
device probe) plus a bare dlopen of `libhpgr.so`/`libtccl.so`, with the torch_txda pin asserted by
metadata; the full import is left to the wheel build. hygon is the ideal first vendor: DTK 26.04
has no 24.04 build at all (the 24.04 base image runs the 22.04 tarball forward),
so its SDK is 22.04-clean by construction and the builder costs nothing the SDK
cannot already provide.

This is not the pre-built builder the megatron line declined. That decision's reason was that its
runtime image was already sufficient; here it is not. The builder was once the runtime image plus a
toolchain — build env == delivery env, a superset of the runtime and nothing else — but that made
the wheel's glibc floor the runtime's (24.04 → glibc 2.38), which aborts on the physical 22.04
hosts the bundle installs to. The builder is therefore self-contained on ubuntu:22.04 instead: it
installs the interpreter and torch the runtime used to provide, so the floor drops to glibc 2.35 —
forward-compatible with 24.04 — without touching the runtime or flagtree.

**Why the runtime image and not `nvcr.io/nvidia/cuda:*-devel`.** Measured on h20:

| Image | Size | nvcc | clang/llvm | NCCL | curand header |
|---|---|---|---|---|---|
| `cuda:13.3.0-runtime-ubuntu24.04` | 3.87 GB | ✗ | ✗ | ✗ | ✗ |
| `cuda:13.3.0-devel-ubuntu24.04` | 10.8 GB | ✓ | **✗** | ✗ | ✓ |
| `cuda:12.8.0-runtime-ubuntu24.04` | 5.61 GB | ✗ | ✗ | ✓ (held) | ✗ |
| `cuda:12.8.0-devel-ubuntu24.04` | 14.6 GB | ✓ | **✗** | ✓ (held) | ✓ |

Neither `-devel` tag ships any clang/llvm, so the LLVM pin below is unavoidable on any base, and
13.3's `-devel` carries no NCCL either — that apt step would not go away. The comparison above is
the old one, against the runtime image as a base; the builder is now self-contained on
ubuntu:22.04 instead, so the `-devel` question is answered the same way but for a stronger reason:
a `-devel` base (22.04 or 24.04) still has no `/flagos` and no clang, and 24.04 would reintroduce
the glibc 2.38 floor this change removes.

**The SDK, NCCL and the cccl/math headers are three separate installs.** The row's nvcc plus
`builder.extra_apt` come from the CUDA repo's ubuntu2204 suite; `builder.extra_apt` is this
channel's build-time-only increment — `libcurand-dev` (clang's `__clang_cuda_runtime_wrapper.h`
force-includes `curand_mtgp32_kernel.h`, no `cuda-nvcc` package ships it, FlagCX never calls
cuRAND), `cccl` (cub/thrust/`cooperative_groups.h`/`libcudacxx`, reached by NCCL 2.31's
`nccl_device.h` on the CCL comm-traits branch), and the four CUDA math `-dev` packages torch's ATen
headers reach at build time. The math `-dev` packages are installed unversioned — a fresh 22.04 has
nothing preinstalled to protect from an upgrade, and the wheel's `.so` links no math lib, so the
headers are consumed only for torch's transitive includes. NCCL is *not* apt at all: the exact pins
exist only in the 2404 suite (2204 carries 2.32.3), whose control block demands libc6 >= 2.38, so
the two `.debs` are `dpkg-deb -x`ed instead — the 2404-built `libnccl.so` itself links GLIBC_2.38
but is only ever linked against, never run.

**LLVM 22 is a floor, not a preference.** CUDA 13 removed `texture_fetch_functions.h`, which clang's
CUDA wrapper included unconditionally through 21, and CUDA 13.2's `crt/math_functions.h` expects the
compiler to define `_NV_RSQRT_SPECIFIER`; both fixes land in 22. Measured against CUDA 13.3: clang-20
(Ubuntu 24.04) and clang-21 (apt.llvm.org) each fail to compile the device bitcode, clang-22
succeeds. Only five binaries and clang's resource directory are taken from the snapshot tarball
(~72 MB), and clang-22 links no `libLLVM`. The tarball is fetched from the
flagos filestore (this line's one route — the reader's own oaitriton bundle has no clang, so a
fallback could not substitute), and the sha256 is checked against the pin in
`build-flagcx-builder.sh`, so the route taken does not change the artifact. The snapshot is the
flagtree `mlir` wheel's `llvm_artifact` `bin/{clang,llvm-as,llvm-dis,opt}` plus its resource dir,
with the `_NV_RSQRT_SPECIFIER` block back-ported, **rebuilt on ubuntu:22.04** (the `-2204` suffix in
the tarball name) so the compiler itself links nothing past glibc 2.34 — the 24.04-built original
linked GLIBC_2.38 and could not run on the 22.04 image the builder now is. One package that is not
the compiler's own: clang's `__clang_cuda_runtime_wrapper.h` force-includes `curand_mtgp32_kernel.h`,
which no `cuda-nvcc` package ships, though FlagCX never calls cuRAND.

**The snapshot is f6ded0be, not an official release, because the reader is the binding.** The
flagtree wheel's `libtriton.so` embeds LLVM `f6ded0be` (22.0.0git), and a `.bc` has to parse in that
reader's `parseIRFile` — the wheel ships its `libflagcx_device.bc` for flagtree to link. Bitcode
written by any newer LLVM fails there: measured with 22.1.8's `llvm-dis`, `Unknown attribute kind
(105) (Producer: 'LLVM22.1.8' Reader: 'LLVM 22.0.0git')`, and the app image then reports
`Failed to parse library` at the wheel's `.bc`. The tarball is therefore assembled from the flagtree
`mlir` wheel's `llvm_artifact` (the same clang flagtree's workflows name as
`CLANG=.../mlir/llvm_artifact/bin/clang-22`), with the `_NV_RSQRT_SPECIFIER` wrapper block
back-ported (present in 22.1.8's resource dir, absent in f6ded0be's; without it CUDA 13's
`crt/math_functions.hpp` fails to parse). `verify-flagcx-builder.sh` asserts the reader's hash
in `clang --version` so a future pin move fails loudly instead of shipping a `.bc` the reader
rejects.

The two tarballs live on the filestore under `llvm/` — `llvm-f6ded0be-clang-ubuntu-x64.tar.gz` is
the original 24.04-built one, and `llvm-f6ded0be-clang-ubuntu-x64-2204.tar.gz` is the 22.04 rebuild
this line now pins (same snapshot, same members, different build host). The `-2204` suffix is what
distinguishes them, so a pin that moved but kept the 24.04 tarball would fail the sha256 rather
than silently relink a GLIBC_2.38 compiler.

**Two fields state the row's device bitcode** (`bitcode_arch` → `BITCODE_LIB_ARCH`,
`bitcode_adaptor_flag` → `ADAPTOR_FLAG`), stated rather than derived because the only derivation
available is `makefiles/nvidia_gencode.mk`'s table, and a second copy of it here would drift.
`bindings/ir/nvidia/Makefile` never includes `makefiles/nvidia.mk`, so the comm-traits branch that
file picks for the `.so` by reading `nccl.h` can reach the `.bc` only as a value passed in — without
it the two artifacts disagree about `DeviceAPI::Window`/`Multimem`.

**The iluvatar rows state `bitcode_arch` without `bitcode_adaptor_flag`.** The `bindings/ir`
Makefiles are per-adaptor now (FlagCX #668), and the iluvatar entry in setup.py's
`BITCODE_MAKEFILES` sets `adaptor_flag_var: None` because `bindings/ir/iluvatar/Makefile` states
its own `-DUSE_ILUVATAR_ADAPTOR -DFLAGCX_COMM_TRAITS_DEFAULT` — iluvatar has no comm-traits branch
to spell, so there is no flag to pass and `FLAGCX_BITCODE_ADAPTOR_FLAGS` is never read for it. The
compiler is the SDK's own clang (`COREX_CLANG ?= $(DEVICE_HOME)/bin/clang`) and the validation is
its `llvm-dis`/`llvm-as`/`opt`/`llvm-nm`, all resolved from PATH, so the nvidia clang/LLVM 22 pin
does not apply: the SDK's clang, and its llvm tools, link at most GLIBC_2.16. The `.bc` triple is
`bi-iluvatar-ilurt`, not `nvptx64-nvidia-cuda`, so an iluvatar `.bc` is not flagtree-consumable —
the f6ded0be snapshot constraint (which exists to satisfy flagtree's `parseIRFile` reader) is
therefore moot on this row.

**Nothing goes stale.** The builder is self-contained, so a rebuilt runtime does not stale it the
way it staled the runtime-based builder — the image records no runtime digest. The floor the wheel
carries (glibc 2.35) is asserted at the artifact: `wheel-build-in-container.sh` unpacks the built
wheel and `objdump -T`s `libflagcx.so` and every `_C*.so`, failing on `GLIBC_2.38`, `GLIBCXX_3.4.31`
or higher, or any `__isoc23_*` symbol, and on a max `GLIBC_*` above 2.35. That is where a drift back
to 24.04 would surface, at the wheel, rather than on a user's host.

Pointing the wheel build at one of these images also makes part of `Containerfile.wheel` redundant:
its build-only apt list (`libgflags-dev`, `libgoogle-glog-dev`) is what the builder now carries, and
that step is paid on every `FLAGCX_REF` change today. It stays because the rows without a builder
still need it — the vendor SDK rows that have no builder yet build their wheel in the runtime
image, which carries neither header — so removing it would trade one build's copy for another's.

The builder also carries the CUDA math libraries' headers (`libcublas-dev-*`, `libcusparse-dev-*`,
`libcusolver-dev-*`, `libcufft-dev-*`), which the wheel build needs for a reason unrelated to
FlagCX: torch's own headers include them (`ATen/cuda/CUDAContextLight.h` reaches `<cusparse.h>`),
and a CUDA *runtime* image ships the libraries without the headers. They are installed at the
version of the library already in the image, read rather than written down, because apt's candidate
belongs to the newest CUDA release in the repo (13.6 while this row's toolkit is 13.3) and
satisfying it would upgrade `libcublas-13-3` out from under the environment the wheel is delivered
to.

## What the wheel carries, and where

| Path in the wheel | On which rows | What reads it |
|---|---|---|
| `flagcx/lib/libflagcx.so` | all | `flagcx._C`'s `$ORIGIN/lib` rpath, and the device API's net-construction kernels live here |
| `flagcx/_C*.so`, `flagcx/api.py` | all | `import flagcx` |
| `flagcx/lib/libflagcx_device.bc` | rows stating `bitcode_arch` | the consumer links it into its kernels (`extern_libs={...}`) |
| `flagcx/include/flagcx_device_wrapper.h` | rows stating `bitcode_arch` | the same consumer's source includes it |

Both bitcode paths are **inside the package** for the same reason the `.so` is: nothing else a
consumer can see is guaranteed to exist. A consumer locates them from `flagcx.__file__` rather than
from an install prefix, which is also what the deb line's consumers are being moved to — see the
path-resolution half of #570.

The `.so` and the `.bc` are one switch, not two: `COMPILE_KERNEL=1` — implied by any row that states
`bitcode_arch` — is what puts the device net-construction kernels into `libflagcx.so`. Without it
`flagcxDevNetSizeOf()` degrades to 0 and the `.bc` describes an empty backend, so a row that ships
the bitcode while skipping the flag ships a bitcode file with nothing in it.

### `_C.so` binds to the torch it was built against

The extension does not carry torch: `flagcxWork` derives from `c10d::Work` and overrides only some
of its virtuals, so the rest — nineteen symbols, `c10d::Work::synchronize`, `::result`, `::abort`,
`typeinfo for c10d::Work` among them — are left undefined for the loader to resolve out of whatever
torch the process has. `import flagcx` therefore fails with a bare symbol name when that torch is
older than the one the wheel was built on:

```
ImportError: /usr/local/lib/python3.12/dist-packages/flagcx/_C.cpython-312-x86_64-linux-gnu.so:
undefined symbol: _ZN4c10d4Work18blockCurrentStreamEv
```

`blockCurrentStream` is the symbol that makes this concrete, and its arrival is the measured
boundary: declared in `torch/csrc/distributed/c10d/Work.hpp` from **2.9.0** and absent in 2.6.0,
2.7.0 and 2.8.0 (read off each release's header). A wheel built on 2.10 leaves that reference, so a
container on torch ≤ 2.8 fails at the import — reported from a flagtree-owned image, which installs
flagcx for its bitcode and had no reason to match its torch.

That is a property of the extension, not of this line: the same `setup.py` produces the same
undefined references wherever it is compiled, and no version of flagcx can be built to run against
a torch the headers did not describe. Two consequences here:

- **A consumer that only wants the bitcode should not import the package.** `importlib.util.find_spec`
  locates `flagcx/` without importing it, which is how the consumer-side path resolution is written
  (see the consumer note in the plan) — and the `.bc` and the headers are plain files in the package
  directory, so nothing about this boundary applies to them.
- **The wheel states no torch requirement**, because `pyproject.toml` declares no dependencies at
  all — a deliberate earlier decision so installing flagcx cannot drag a torch in beside the vendor's
  own. The consequence is that a mismatch is refused at load rather than at install, in symbol names.
  Moving that gate into the metadata is a FlagCX-side change and would reopen the no-dependency
  decision; it is not made here.

**The bitcode switch is `bitcode_arch`.** Where a row states it, the wheel build also compiles the
`.so` with `COMPILE_KERNEL=1`, because the two are one decision: the device net-construction kernels
live in the `.so`, and a `.bc` from an `.so` without them describes a backend whose
`flagcxDevNetSizeOf()` is 0 and whose `_netContexts` stay empty. Stating one without the other is
unrepresentable rather than refused, which is why there is no separate `compile_kernel` field.

**nvcc needs `-std=c++20` for the device translation units** (measured on h20, CUDA 13.3): they
include the vendored `third-party/json`, whose `decltype`-dependent templates need C++20, and
nvcc's own default is below that. The Makefile's `-std=` is a host flag and never reaches nvcc's
front end — `-Xcompiler -std=gnu++17` fails the same way — so the standard is set through
`NVCC_PREPEND_FLAGS`, which leaves the host objects on the standard the Makefile chose. Only
`-std=c++20` was measured to work: nvcc's default, `-std=c++17` and `-Xcompiler -std=gnu++17` each
failed on `json.hpp`.

**The bitcode's `BITCODE_CXX_STD` is `gnu++17` and not the same value**, because there are two
compilers here: the `.bc` is clang's output, and NCCL 2.31's device headers use `typeof`, which
clang drops under `-std=c++17`.

**The bitcode and the headers are packaged by FlagCX's own `setup.py`**, which builds the bitcode
inside `build_extensions` (gated on `FLAGCX_BITCODE_ARCH`) and copies it, with the exported
headers, into the package before the archive is written
([FlagCX #614](https://github.com/flagos-ai/FlagCX/pull/614), first tag `v0.14.0-rc2.post2`). The
line therefore hands `setup.py` the same two facts the registry row states and adds nothing to the
wheel afterwards: the archive and its `RECORD` are written once, by the one process that knows
everything that went into them, and the name a wheel is published under is the name it was built
with.

This replaced a post-build injection step (`inject-bitcode.py`, removed here), which rewrote the
archive under the name it already had and recomputed `RECORD` in PEP 376's spelling. That step was
correct but it was a second author of an artifact: what shipped was not what the build produced,
and every row that wanted a `.bc` depended on the build system carrying a copy of FlagCX's
packaging knowledge.

**Which image the wheel is built in is derived** (`flagcx-config.py`'s `builder_image`): the
runtime image, or the builder image on a row that publishes one. The builder is self-contained on
ubuntu:22.04 — the interpreter and torch pin the runtime used to provide — so the environment the
extension is compiled in still carries what the wheel needs without inheriting the runtime's glibc
floor, and `--check --channel wheel` refuses a row that states `bitcode_arch` without a builder —
the build would otherwise run where there is no clang and fail one stage later, at the make.

**The wheel line's checks both run in the builder, and it is the only image they can run in.** Every
runtime image that will carry a flagcx wheel pins it in `deps:`, so the runtime cannot be built
until the wheel is published; a line that verified in the runtime would have to publish first, and
that is the circle this line sat in. Both stages are therefore asked against the builder: the
artifact — it installs, imports, and carries its `.so`, bitcode and metadata
(`verify-flagcx-wheel.sh --wheel <file>`); and the index — the published wheel downloads by pin,
matches the built sha256, installs and imports (`--index-url`). Neither proves the delivered set,
and neither claims to. The question "does flagcx load alongside FlagGems and the compilers" is
asked when the runtime that carries it is built: `scripts/verify_runtime.py` imports flagcx on
exactly the rows whose `deps:` pin it, and `runtime-image.yml` runs that check between the build
and the push — the first moment the delivered pairing exists, and the last at which a broken image
can be kept off the registry.

That leaves the wheel channel one image ref, not two: `builder_image` is where the wheel is
compiled and both of its checks run. A `runtime_image` here would name an image that does not exist
yet at the time the channel runs, which is what the first cut of this line got wrong — it made every
newly stood-up backend fail its publish step on a `docker pull` of a runtime that had never been
built.

## Mechanics

- **The compile is a `docker exec`, not a build step.** `docker build` gives its RUN steps no
  devices, and the wheel needs one: `plugin/torch/_build_config.py` imports torch to pick the
  extension classes, and torch's vendor bridge aborts at import when no device is visible
  (`torch_ptpu` on sunrise, `torch_txda` on tsingmicro — both measured). `Containerfile.wheel` is
  therefore the *environment* — SDK assert, the two build-only headers, the interpreter probe, the
  clone, which is the slow and cacheable half and needs no device — and `wheel-build-in-container.sh`
  is the compile, executed by `build-flagcx-wheel.sh` in a container started from that image with the
  row's `run.vendors` flags. Those are the same flags `verify-flagcx-wheel.sh` verifies in, so the
  build and the verification see the same device; a row whose adaptor tolerates a device-less build is
  unaffected, because the flags are what the verify script would have used anyway.
- **Version label** `0.13.0+cann9.0.0`, derived from the backend key the way `_build_config.py`
  derives its adaptor flag from `ADAPTOR_MAP` — never hand-written. Dropping the `{vendor}-` prefix
  was checked against all 23 backends: no two vendors collide on the remainder, so the label stays
  unambiguous even if wheels are gathered into one wheelhouse or handed to a customer.
- **The pin belongs in per-backend config, not in operator memory** — the shape `configs.yaml`
  already uses for `flaggems:` (read at `scripts/build_runtime.py:300`, recorded as the OCI label
  `flagos.flaggems` at `:326`). Recording it as a label is what makes "which backend is installed
  here" queryable after the fact.
- **A `--check` gate** in the style of `flagcx-config.py --check`: a version label without its backend
  suffix fails the build, rather than producing a wheel that silently overwrites its predecessor.
- **pip has no `Provides:`.** The deb line's "the default variant answers to the unqualified name"
  cannot be reproduced. With two variants in one index, `pip install flagcx` does not fail — it
  resolves to the higher local version. The exact pin is therefore load-bearing machinery, not a
  convention that can be left to operators.

## To verify before this is relied on

- **PEP 440 normalization, per backend key** — measured on the published rows: the label is
  published exactly as `wheel_label()` spells it (`+corex5.0.1`, `+cann9.2.1`), and nothing
  downstream sees the raw backend key. `iluvatar_corex`'s underscore already broke the deb name
  path once; `flagcx-config.py` carries that note.
- **Whether Nexus, or whatever fronts it, decodes a literal `+` in a filename to a space.** Private
  registry, so the public PyPI rule does not bind it — but it has to be observed.
- **The runtime layer, if a wheel's `.so` is ever asked to cross a vendor's SDKs.** Whether one
  SDK's `.so` loads against another's vendor library (e.g. CANN 8.5.0 vs 9.0.0's `libhccl.so`) is a
  per-vendor ABI claim that field inspection cannot answer, and it is not assumed safe. Establishing
  it for a vendor is what would let that vendor's wheel count drop; nothing here depends on it,
  because one wheel per backend routes around the question entirely.

## Depends on FlagCX — tracked in #593, not decided here

- **Whether the wheel is self-contained** (ships the native `libflagcx.so`) or the runtime/.deb
  provides the library and the wheel carries only the Python layer — #593 Q1. Either way the
  `(vendor, python, torch backend)` axes remain, because `flagcx._C` is a compiled torch extension
  with or without the library beside it.
- **The version is hardcoded** (`setup.py:210`, `pyproject.toml:7`, both `0.13.0`), so one version
  can only ever exist as one artifact — a second build from a different commit is a duplicate
  upload that the index rejects or overwrites, and there is no way to pin to a commit at all. See
  Version below; the public part of the version is FlagCX's to declare.
- Not a gap, and checked: `setup.py`'s make invocation forwards a fixed env list (`setup.py:119`)
  that omits `PLATFORM_EXTRA_SRCS` — but no platform depends on it being forwarded. cambricon and
  iluvatar_corex now set it in their own `.mk` ([FlagCX #582](https://github.com/flagos-ai/FlagCX/pull/582)),
  where the comment carries the same reasoning: `device_api/` is not globbed by the Makefile, and
  `-shared` without `--no-undefined` tolerates the unresolved `devApiBackend` until `dlopen`.

## Version — a tag names it, a branch has it typed

The deb line pins to a **tag**: `debian/changelog.sh` derives the version from the clone's own tags
and exits non-zero on anything it cannot map, so an unreproducible `.deb` is refused rather than
shipped. A wheel line built the same way would inherit that stance: tags only, no arbitrary commit.

The megatron wheel line takes the other stance — `stamp_version.py` writes
`<public>+fl.<commit-date>.g<sha>` into the checkout before building, exactly so a wheel answers
"which code is this?" without a tag existing.

**Resolved 2026-09-22: both stances, chosen by the ref.** `flagcx-wheel.yml` takes the ref per
dispatch, and setuptools_scm turns it into the version — so a release tag produces
`<the tag's version>+<row label>` (which is why the label is what tells twenty-three vendor wheels of
one commit apart), and a branch produces a `.dev<distance>` build. The version is then never typed
for a tag build: set-matrix derives each row's pin from the tag and that row's label, so one
dispatch can publish twenty-three rows. Publishing a branch build still needs `wheel_version`,
because the distance is something only the build knows.

**Bitcode follows the ref, not the row.** `backends.yaml` states `bitcode_arch` as a fact of the row,
but whether a given ref has the row's `bindings/ir` Makefile is a fact of the ref — iluvatar's landed
in `main` (FlagCX #668) after `v0.14.0` was tagged. So the `bitcode` dispatch input (default `true`)
feeds `--no-bitcode` through build and verify: a release re-publish off `v0.14.0` runs with
`bitcode=false` and ships no `libflagcx_device.bc` (v0.14.0's setup.py raises on `FLAGCX_BITCODE_ARCH`
for a non-nvidia adaptor), while the `main` dev-pin daily runs with `bitcode=true` and ships it. The
flag lives at the dispatch because it is the one place the ref is known.

The local label composes with the backend label from Mechanics, backend first
(`0.13.0+cann9.0.0.20260814.g<sha>`): PEP 440 compares local segments left to right, so leading with
the backend is what stops a range from crossing into another backend's variants. And note
`stamp_version.py`'s recorded trap — `==` matching **ignores** the local label entirely, so
`==0.13.0` resolves against every variant. The exact pin is load-bearing either way.

## Not started

- The wheel's source: which FlagCX ref or release line it builds from, and whether the line lives
  here (`packaging/flagcx/`) or in a directory of its own.

(Installing flagcx into the runtime image is no longer open: since 2026-10-22 every backend carries
its own `flagcx==0.14.1+<label>` in `configs.yaml` `deps:`, so it rides the one `DEPS` line the
runtime build already installs. `runtime/Containerfile` still names no flagcx of its own.)
