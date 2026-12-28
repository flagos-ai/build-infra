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

# FlagTree wheel builders

Containerfiles that build **FlagTree wheels** for a backend from source, so the
wheel is self-owned and reproducible — and an A/B baseline against the vendor's.

The `nvidia-cuda` / `amd` / `metax` / `sunrise` / `iluvatar` / `enflame` /
`mthreads` / `kunlunxin` / `evas` builders start from a plain Ubuntu 22.04
(old glibc: the resulting `libtriton.so` must load on 22.04 nodes).
The `ascend-cann9.0.0` / `ascend-cann9.2.1` set's builder
stage instead starts from **the backend's runtime image**, because FlagTree's
Ascend build needs CANN on the build machine — see the section below.
`ppu` is a plain Ubuntu **24.04**: its vendor wheel is a 24.04 build already, so
there is no older floor to buy (see its section).

| File         | Target             | Base                        |
|--------------|--------------------|-----------------------------|
| `nvidia-cuda`| FlagTree for NVIDIA, builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `amd`        | FlagTree for AMD (ROCm), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `metax`      | FlagTree for MetaX (MACA), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `sunrise`    | FlagTree for Sunrise (PTPU), builder + wheel | Ubuntu 22.04 + clang/lld 14 |
| `iluvatar`   | FlagTree for Iluvatar (CoreX), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `enflame`    | FlagTree for Enflame (GCU), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `hcu`        | FlagTree for Hygon (DTK 26.04), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `hcu-dtk2610`| FlagTree for Hygon (DTK 26.10), builder + wheel | Ubuntu 22.04 + DTK 26.10 (cp312) |
| `tsingmicro` | FlagTree for Tsingmicro (TX8), builder + wheel | Ubuntu 22.04 + staged clang 22 |
| `mthreads`   | FlagTree for Moore Threads (MUSA), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `mthreads-musa5.3.0` | FlagTree for Moore Threads (MUSA 5.3.0), builder + wheel | Ubuntu 22.04 (cp312) |
| `kunlunxin`  | FlagTree for Kunlunxin (XPU), builder + wheel | Ubuntu 22.04 (glibc 2.35) |
| `ppu`        | FlagTree for T-Head PPU 2.1.0, builder + wheel | Ubuntu 24.04 |
| `evas`       | FlagTree for EVAS E200, builder + wheel | Ubuntu 22.04 (glibc 2.35, cp310) |
| `ascend-cann9.0.0` | FlagTree for Ascend, CANN 9.0.0 (aarch64 / cp311), builder + wheel | `flagos-runtime-ascend-cann9.0.0` |
| `ascend-cann9.2.1` | FlagTree for Ascend, CANN 9.2.1 (aarch64 / cp312), builder + wheel | `flagos-runtime-ascend-cann9.2.1` |

The `metax` builder was written because MetaX's own wheel
(`flagtree==0.6.1+metax3.6` on the host index) is built on Ubuntu 24.04 and links
`libtriton.so` against `GLIBC_2.38` + `GLIBCXX_3.4.32`, which do not exist on
22.04 — the client aborts before `main()` with `version 'GLIBC_2.38' not
found`. The MetaX LLVM and `metaxTritonPlugin.so` are themselves clean, so a
plain 22.04 rebuild is enough (no symbol patching, no static libstdc++).

The vendor's current wheel no longer has that problem — `0.7.0+metax3.6` peaks at
`GLIBC_2.34` — but it is still built with debug info: `libtriton.so` is 793.7 MB
with all eight `.debug_*` sections, against 218.6 MB for the Release build here,
which is the whole of the 425.2 MB vs 204.6 MB wheel difference. It also carries
no `Source-Commit`. So the two things this builder now buys are **size** and
**provenance**, and both are gated: a post-build **objdump gate fails the build**
if any 22.04-incompatible symbol (`GLIBC_2.38`, `GLIBCXX_3.4.31/32`,
`__isoc23_*`) reappears in `libtriton.so`, and the smoke test fails without the
`Source-Commit` carrier in the wheel metadata. It pre-stages the prebuilt MetaX
deps (LLVM, plugin, triton toolkits) into FlagTree's offline cache so the build
wires its own inputs instead of fetching them.

The file is split the way `nvidia-cuda` is: `--target builder` is the build
machine (apt toolchain, python 3.12, the three prebuilt inputs) and is published
by `flagtree-builder.yml` to the builder prefix, while the default target clones
the ref and compiles on top of it. Passing the published stage as
`BUILDER_IMAGE` turns the first half into a no-op through the marker guard, so a
warm build pays for the clone and the compile only.

It also **pins pybind11** (`PYBIND11_SPEC`, default `pybind11==3.0.1`) because that
is an ABI contract, not just a dependency. The prebuilt `metaxTritonPlugin.so` is
compiled against pybind11 internals **v11**; `libtriton.so` and the plugin share
pybind11 type registries only when their internals versions match. FlagTree
requires only `pybind11>=2.13.1` (no upper bound), so an unpinned build pulls
pybind11 3.1.0 — which bumped the internals version to **v12** — and the wheel
imports fine but fails on real MetaX hardware at kernel-compile time with
`metax.load_dialects(ctx)` → `TypeError: incompatible function arguments`. The
internals version alone is not enough either: 3.0.1, 3.0.3 and 3.0.4 all declare
v11, but 3.0.4 changed the internals constructor, which crashes the prebuilt
bindings in the pybind11 dispatcher. That last fact is upstream's, recorded in
**`xpu.py`**'s `_PYBIND11_INTERNALS_TO_PIP` (`11: pybind11==3.0.1`) — a table
about xpu's own prebuilt SDNN objects, not about metax: `metax.py` has no
pybind11 table at all, so the exact release here is read off *our* measurement of
the plugin (v11) plus that constructor note. The CI smoke test (`import triton`)
runs on a GPU-less box and cannot catch any of it, so the gate additionally
**compares libtriton's pybind11 internals against the plugin's** (verified on
metax124: v11 → `test_abs.py` 36/36 pass; v12 → 36/36 fail).

Both the pin and the gate live in the wheel stage, not the builder: a child
stage inherits a parent's `ARG` under BuildKit but not under Docker's legacy
builder, so an arg declared only above is empty on the runners that use the
latter. The gate compares rather than asserting a literal — the plugin is the
contract, and reading it back means the pin and the gate cannot drift apart.

It also **stages a slice of the MACA SDK**, because FlagTree 0.7.1 turned
FlagPrism (its profiler/debugger) **on by default for the metax backend**
(upstream #1496), and FlagPrism's metax path needs the SDK: a configure-time
`find_path(... REQUIRED)` for `mcpti/mcpti.h` and `mcr/mc_runtime_api.h`, and a
link-time `find_library` for `libmcpti` / `libmcruntime`. Without it `cmake`
aborts before a single object compiles, which is what reddened the metax daily
the first night after #1496 landed (the daily tracks `main`). The slice is
copied from the backend's own base image — the SDK the runtime ships, so the
headers cannot drift from it — and is kept to the 224 MB the two interfaces
actually read: the full `include/` closure (103 MB; `mcpti.h` and `mcr/` pull in
`maca.h`, `common/`, `EGL/`) and the six libs `libmcruntime` loads (121 MB),
versus `/opt/maca/lib`'s 7.3 GB. Their glibc floor is 2.14 / GLIBCXX 3.4.22, so
the 22.04 symbol gate stays green. The copy is a `COPY --from`, so unlike the
marker-guarded cache above it re-materialises on a warm build; the cost is a
224 MB layer off the cached base image, not a re-download. One real consequence:
FlagPrism links `libmcruntime` into `libtriton.so`, so `import triton` now needs
`/opt/maca/lib` on the loader path — present in the metax runtime image, but a
new coupling for the daily wheel installed anywhere else.

## Builders

Some of these Containerfiles split their build environment into a `--target
builder` stage: everything that does not depend on the FlagTree ref being built
(apt toolchain, interpreter, prebuilt LLVM / plugin / triton toolkits, staged
into FlagTree's offline cache). All seventeen have one. For `nvidia-cuda`, `amd`,
`metax`, `sunrise`, `iluvatar`, `enflame`, `hcu`, `hcu-dtk2610`, `tsingmicro`,
`mthreads`, `mthreads-musa5.3.0`, `kunlunxin` and `evas`
the stage starts from a bare `ubuntu:22.04` and is the `BUILDER_IMAGE` default,
and for `ppu` from a bare `ubuntu:24.04` (see its section); for the
ascend pair its cold value is the backend's runtime image, which is why
`backends.yaml` marks those rows `base_image: runtime` and the builder line
resolves their `BUILDER_IMAGE` from `generate_matrix.py --runtime` instead of
letting the Containerfile default.

`.github/workflows/flagtree-builder.yml` publishes all of them in one matrix —
one job per entry in `backends.yaml`, which is where a backend's build-line facts
live: its Containerfile, the image repository the stage is published under, the
runner it builds on (by `runners_from`, a key into
`.github/build-config.yml` — the labels themselves live only there), the disk
budget, and which extra proof the stage needs. That proof
is either a `verify_stage` name — a step in the workflow, for a stage holding
something a path list would state too weakly (the ascend pair asserts the
runtime image's CANN line and version; `amd` asserts the staged LLD that
`third_party/amd` `find_package()`s; `sunrise` and `metax` report their prebuilt
plugin's md5 prefix, which is what FlagTree compares it against) — or a `verify`
block, which is the same assertions as data: the interpreter, the executables,
the paths. The two combine: the ascend rows use the named step for the CANN
install and a `verify` block for the tree they stage on top, because the three
CANN lines stage different trees. The block is rendered by one generic step, so
a backend staged like its predecessors needs a row and no workflow step at all.
`enflame`, `hcu`,
`hcu-dtk2610`, `tsingmicro`, `mthreads`, `mthreads-musa5.3.0`, `kunlunxin`,
`ppu` and `evas` are the nine of
those; the six named steps each say something a path list cannot.
`flagtree-wheel-daily.yml` reads the same file for its rows. Adding a backend is
one entry, not a new workflow and not a second job.

The stage is tagged with the stack version (`configs.yaml` `version:`), so it is
flat: a rebuild overwrites it. The wheel lines build on top of it.

### The staging list is checked against upstream

What a stage holds is FlagTree's own list: `cache.store()` calls in
`python/setup_tools/utils/<backend>.py`, one per prebuilt input. We transcribe
that list into `ARG ..._TARBALL` defaults so the wheel build never reaches the
network, and `scripts/check_flagtree_contract.py`
(`.github/workflows/flagtree-contract.yml`, daily 00:47 UTC) compares the two.

It is a check rather than a convention because FlagTree resolves a cache entry
by *name* and `setup_helper.check_file()` treats any existing path as a hit, so
the two ways the list can go stale fail very differently:

- **The key moved** (upstream renamed the entry, as sunrise's LLVM did in
  `#1625`, or the xpu SDNN objects in `#1488`). Our staged copy is not found,
  FlagTree falls through to its own download, and a runner whose proxy cannot
  reach ks3/bcebos fails with `The download failed, probably due to network
  problems!` — a version skew wearing a network error. Both rows went red for
  three days that way.
- **The key stayed and the version moved** (iluvatar's `v0.6.1` → `v0.7.0` in
  `#1618`, mthreads' `v0.7.1`). Our older tree is adopted silently; the wheel
  builds, stays green, and carries the older LLVM. Nothing else would notice.

Fixing either is the same two steps: put the new tarball on the filestore
(`resource.flagos.net/repository/flagos-filestore/flagtree-deps`), update the
row's `ARG ..._TARBALL`, and republish its builder stage with
`flagtree-builder.yml`. The check names the row and both spellings; its
`LLVM-HASH` verdict covers the `nvidia` / `amd` / `ppu` shape, where a
`LLVM_SYSPATH` row's staged hash has to be the one `cmake/llvm-hash.txt` names.
It compares the `daily.enabled` and `rc.enabled` rows by default, since those are
the stages the two lines rebuild — a row on both is compared against each ref,
because one builder image has to satisfy both; a row on neither is named with
`--rows`.

The same run also resolves each row's `runners_from` key against
`.github/build-config.yml runners` (the `RUNNERS` verdict). Both flagtree lines
would fail at plan time on an unknown key, but only a dispatch would show it;
this catches it on the PR and before the daily.

## Enflame builder (`enflame`)

Same reason and shape as `metax`: the vendor's enflame wheel is built on a newer
distro and drags symbols a 22.04 client cannot load, so this stage is a bare
`ubuntu:22.04` with a deadsnakes python 3.12 and the prebuilt inputs staged into
FlagTree's offline cache.

**The vendor toolkit deb is one of those inputs, and it is not optional.** This
backend's `third_party/enflame/backend/toolkit.py` raises *at import* when
`/opt/triton_gcu` is absent —

```python
datadir = os.getenv("TRITON_GCU_PATH") or "/opt/triton_gcu"
if not os.path.exists(datadir):
    raise Exception("Cannot find data directory in " + datadir)
```

— and `backend.py` imports it, so any client that imports the enflame backend
needs that directory. It is created by the vendor's `triton-gcu` deb
(`./opt/triton_gcu/**`, 3.3 GB unpacked), which `base/enflame-*` installs — so
the runtime images have it and a bare build machine does not. That is the whole
difference between a wheel that imports in the field and one that does not, so
the builder stage stages the deb the same way it stages LLVM and unpacks it with
`dpkg-deb -x … /`. The wheel stage's smoke test then imports the backend for
real: with the deb absent, `toolkit.py` raises there, where before it raised in
a user's process.

The deb is per-`tops` (`…cc.1.9.29` vs `…cc.4.1.6`) while one Containerfile
serves both, so `TRITON_GCU_DEB` (and `FILE_STORE`, the store the base image
reads) default to the deb `base/enflame-tops1.9.29` itself installs and a 4.1.6
build overrides both. Enflame is the only backend here whose vendor module raises
at import time — metax, iluvatar, sunrise, hcu, mthreads, tsingmicro and xpu all
raise inside functions — which is why this staging is a hard requirement rather
than a convenience.

**No pybind11 pin and no plugin tarball.** `enflame.py` ships no
`register_cache` pybind11 table and no prebuilt `.so` is an ABI counterparty —
every binding in this wheel is compiled here from one pybind11 — so there is
nothing for a pin to agree with. The gate asserts what enflame.py does declare:
the GCU tools, both core libraries and both python bindings, by basename.

**Two settings that are the vendor's.** `TRITON_APPEND_CMAKE_ARGS=-DCMAKE_BUILD_TYPE=Release`
and the `Source-Commit` carrier in `setup.cfg`, which is the same
`.git`-before-`pip wheel` route `metax` takes to a clean date version.

**The release wheel comes from `flagtree-wheel.yml` with `target=enflame`**, which
builds `0.7.1+enflame3.6` as plain `flagtree` into `flagos-pypi-enflame` — the
name and version `configs.yaml` pins. `prepare` maps the target to the
`enflame-tops1.9.29` row for its runner labels and vendor index, and passes no
`BUILDER_IMAGE`, so this stage cold-builds from bare `ubuntu:22.04`. A
`tops4.1.6` build needs `TRITON_GCU_DEB` and `FILE_STORE` overridden, which this
workflow has no input for; it is a local build today.

## Hygon builder (`hcu`)

The same shape as `enflame` — bare `ubuntu:22.04`, apt toolchain, the backend's
prebuilt LLVM and the shared triton toolkits into FlagTree's offline cache — with
these differences.

**It is the system python 3.10, not a deadsnakes 3.12.** `configs.yaml` pins
`hygon-dtk26.04` at python 3.10, so the wheel has to wear `cp310`; 22.04 ships
that interpreter, so there is no PPA to wire by hand.

**No vendor SDK, no clang, no apt LLD.** `hcu.py`'s `install_extension` is a
no-op and `third_party/hcu/backend/include/hip/**` is tracked in git, so nothing
outside the staged LLVM is needed to compile — and hcu is on cmake's gcc flag
list, not the clang one. LLD is a `find_package(LLD REQUIRED CONFIG)` in
`third_party/hcu/CMakeLists.txt`, resolved against `LLD_DIR`, which CMakeLists
defaults to `${LLVM_LIBRARY_DIR}/cmake/lld`; the staged LLVM ships that config
there, and the archives it names (`liblldCommon.a`, `liblldELF.a`, ...) under
`lib/` — `LLDTargets.cmake` carries no `IMPORTED_LOCATION`, so the CMake package
and the archives it points at both have to be present and are not in the same
directory. No `lld-14` package is staged. The same tree supplies `bin/FileCheck`,
which CMakeLists copies into the wheel.

**One apt package the staged LLVM does require.** The 188a510 tree is built with
zstd support, so its `LLVMExports.cmake` and `LLDTargets.cmake` list
`zstd::libzstd_shared` in `INTERFACE_LINK_LIBRARIES`, and the `Findzstd.cmake`
inside that tree creates the target only from a libzstd it can locate — header
and `libzstd.so` both. `find_package(LLVM)` on its own never reads those files,
so the builder stage passes without it and only the wheel build's configure
fails, on a target that was never made. `libzstd-dev` is what supplies them;
22.04's `libzstd.so.1` is the runtime soname alone. The wheel's `libtriton.so`
consequently gains a `NEEDED libzstd.so.1`, which both hygon runtime images
carry. The `b0ca808` tree predates the zstd-enabled build and needs none of it.

**The staged inputs are keyed by name, and one key carries the revision.**
FlagTree adopts a cache under the name it asked for and re-downloads from the
vendor's ks3 bucket otherwise, so every staged name has to be exactly `hcu.py`'s.
The LLVM's is `hcu-llvm22-<commit>-glibc2.35-...`, so it moves when the LLVM
commit moves: `main` has named `188a510` since FlagTree `65094ea8` (the TLE-raw
work), while the tag `configs.yaml` pins for the 26.04 runtime still names
`b0ca808`. This stage therefore holds **both** trees, so the daily (which tracks
`main`) and the release build (which builds the tag) each find theirs; a stage
holding one sends the other's build to ks3, which is how run 41994270870 failed
under the CI proxy.

The second entry is a different kind of key. `libdushmem_device_gfx936.bc` is a
single file, matched by `md5_digest` (`f6260239`, the first 8 hex characters)
rather than by directory name, and its `copy_dst_path` is `/opt/dtk/dushmem/lib/`
— FlagTree copies it out of the cache at build time, so the stage only has to
hold it in the cache, and the 26.04 stage needs no DTK for that. The builder
asserts the digest, which is what fails the build if upstream rotates the blob
without moving the pin.

**Two settings that must stay unset.** The LLVM entry short-circuits on
`LLVM_SYSPATH` (`pre_hook=check_env(...)`), so exporting it
sends the build to the vendor's ks3 bucket instead of the staged tree; and
`TRITON_OFFLINE_BUILD` makes `get_thirdparty_packages` raise unless
`JSON_SYSPATH` is set too. Staging the cache without either variable is what
lets FlagTree's own hook run and export the paths.

**No pybind11 pin.** As with enflame, no prebuilt `.so` is an ABI counterparty,
so the gate has nothing to read a pin off. It asserts the invariant instead:
`libtriton.so` and every other tagged `.so` in `triton/_C` carry the same
pybind11 internals version as the `pybind11` the build installed.

**Not on the daily line's release path.** The daily publishes `flagtree-hcu` at
`<base>.dev<date>`, a different distribution and version, so the
`flagtree==0.7.0+hcu3.6` this backend's runtime pins never comes from it. That
version comes from `flagtree-wheel.yml` with `target=hcu`, which `prepare` maps
to the `hygon-dtk26.04` runtime row for the hygon runner label and the
`flagos-pypi-hygon` index. It passes no `BUILDER_IMAGE`, so like `iluvatar` it
cold-builds from bare `ubuntu:22.04` — this stage needs no published builder.

The two hygon targets are one FlagTree line at two interpreters, and the split is
forced by the vendor's own wheels rather than by anything here: `dtk2604` ships
torch/apex/flash-attn/triton for cp310 only and `dtk2610` for cp312 only, so a
venv on either line can install only that line's flagtree. Their pins no longer
agree — `0.7.1a1+hcu3.6` for 26.10, `0.7.0+hcu3.6` for 26.04 — because the
clang-18 each base image carries takes one `numRecords` width in
`llvm.amdgcn.make.buffer.rsrc`: the 26.10 base's `5f9d5e` build only i64, which
FlagTree emits from 0.7.1a1; the 26.04 base's `dtk_llvm.run` build only i32,
which 0.7.0 emits. Each pin is the one its own base can compile, so a pin moves
only together with that line's aillvm package.

**Verified on a BW1000 node** (hygon25, 2026-10-20). The wheel built on the
published builder imports on the `flagos-runtime-hygon-dtk26.04` image and runs
a real kernel: `import triton` reports triton 3.6.0 with `backends == ['hcu']`,
the driver resolves `GPUTarget(backend='hip', arch='gfx936', warp_size=64)`, and
a vector-add kernel returns `max diff 0.0` against torch's own result. No DTK is
needed at import time — `HIPUtils.__init__` is reached lazily on the first launch,
and the image supplies it there.

## Hygon builder (`hcu-dtk2610`)

The 26.10 twin of `hcu`: same triton deps, same `FLAGTREE_BACKEND=hcu`, so
everything in the `hcu` section above still holds — same `install_extension`
no-op, same `LLVM_SYSPATH`-must-stay-unset rule, same no pybind11 pin. It
stages the `188a510` tree and the dushmem blob, the two inputs the tag it
builds names; it needs no second tree, because unlike `hcu` it has no daily
tracking `main`. Three differences.

**A deadsnakes 3.12, not the system 3.10.** The 26.10 runtime pins python 3.12
(`torch==2.13.0+dtk2610` is cp312-only), so the wheel has to wear `cp312` or the
runtime's `pip install flagtree==0.7.1a1+hcu3.6` cannot resolve it. The PPA is
wired by hand, same as `enflame`: `add-apt-repository` resolves through
Launchpad's REST API and the runner's proxy answers that CONNECT with 500.

**The DTK 26.10 SDK is installed in the stage.** The 26.04 builder stages no SDK
— HIP headers are tracked in git and DTK is launch-time only (dlopen) — but the
dushmem entry's `copy_dst_path` is `/opt/dtk/dushmem/lib/`, which hcu.py writes
during the build, so this stage installs the `DTK-26.10-Ubuntu22.04-x86_64.tar.gz`
tarball into `/opt/dtk-26.10` (`/opt/dtk` symlink), mirroring the flagcx
`builder-hygon-dtk26.04` twin. It is not what compiles the wheel, and the smoke
test still imports the wheel without sourcing it.

**`libzstd-dev` is an apt line here, not an LLVM choice.** The `188a510` tree's
`LLVMExports.cmake` puts `zstd::libzstd_shared` in `INTERFACE_LINK_LIBRARIES`,
and LLVM's own `Findzstd.cmake` — shipped inside the staged tree — creates that
target only from a located libzstd, so the wheel build's configure dies on a
target that was never made. The `b0ca808` tree predates the zstd-enabled build
and needs none of it; the resulting `libtriton.so` gains a NEEDED entry on
`libzstd.so.1`, which both hygon runtime images carry.

**Not on the daily line yet.** `daily.enabled` is false until a build here has
been verified on the backend's own nodes, the same gate every new backend goes
through. The dist_name `flagtree-hcu-dtk2610` is reserved so the 26.10 line never
collides with the 26.04 `flagtree-hcu` project.

**The cp312 release wheel comes from `flagtree-wheel.yml` with
`target=hcu-dtk2610`**, which builds `0.7.1a1+hcu3.6` as plain `flagtree` into
`flagos-pypi-hygon` — the name and version `configs.yaml` pins for the 26.10
runtime. `prepare` maps the target to the `hygon-dtk26.10` runtime row for its
runner labels and vendor index, and passes no `BUILDER_IMAGE`, so this stage
cold-builds from bare `ubuntu:22.04` like `iluvatar`. A daily wheel does not
substitute for it: that line publishes `flagtree-hcu-dtk2610` at
`<base>.dev<date>`, a different project and version. The sibling `target=hcu`
builds the 26.04 line's cp310 at `0.7.0+hcu3.6` — the two targets and why the
version is shared are in the `hcu` section above.

## Tsingmicro builder (`tsingmicro`)

The same shape as `hcu-dtk2610` — bare `ubuntu:22.04`, apt toolchain, the
backend's prebuilt inputs into FlagTree's offline cache — with these differences.

**It is a deadsnakes python 3.12.** `configs.yaml` pins `tsingmicro-tsm5.6.3` at
python 3.12 (torch 2.13.0 is cp312-only), so the wheel has to wear `cp312`; 22.04
ships only 3.10, so the deadsnakes PPA is wired by hand (Launchpad's REST API
hits the proxy's 500).

**Two prebuilt trees, not one.** `tsingmicro.py` registers two caches,
`tsingmicro-llvm22` and `tx8_deps`, and both are staged: the first is the LLVM the
backend compiles with, the second is the vendor's `TX8_DEPS_ROOT` (the Xuantie
RISC-V toolchain the crt links its runtime with, the profiling library
`driver.py` hard-links at import, and `rcsfw_include_interface.cmake`, which
`third_party/tsingmicro/CMakeLists.txt` `include()`s). FlagTree matches a cache
by directory name, so each tarball is unpacked with `--strip-components=1` onto
the exact key — the vendor's own roots are `tsingmicro-llvm22/` and `tx8_deps/`,
but relying on that would break the day either tarball is repacked.

**Two LLVM majors, because the cache key carries it.** The 3.6 line names its
tree `tsingmicro-llvm22` and 3.7 names `tsingmicro-llvm23`; upstream publishes
no 23 tarball at the URL it declares (ks3 answers 404), so
`flagos-filestore/flagtree-deps/tsingmicro-llvm23-x64_v0.8.0.tar.gz` is a mirror
of the vendor LLVM 23 tree the base image already bakes in
(`flagos-filestore/tsingmicro/llvm-23-ubuntu-x64.tgz`, same sha256, rooted at
`./`). The mirror keeps the vendor's bytes, so the 23 tree is bzip2 where the
other staged inputs are gzip: it is extracted without `-z` and `bzip2` is
installed for it. Both are staged, and the wheel stage reads the key off the
ref's own `setup_tools/utils/tsingmicro.py` rather than a Containerfile default — 3.5's
module declares no cache at all, which is what the `LLVM_KEY` fallback is for.

**The staged clang has to reach cmake through PATH.** `FlagTreeOptions.cmake`
selects `clang`/`clang++` for this backend by bare name, with no PATH
manipulation of its own (unlike `mthreads`), so no apt clang is installed at all
and the staged `bin` is prepended in the wheel stage. The crt and the profiler
are compiled with an absolute `${LLVM_SYSPATH}/bin/clang` through the same
variable, so both stages end up on one compiler.

**No import smoke test.** The other builders install their wheel and import it.
This one cannot: `third_party/tsingmicro/backend/driver.py` imports `torch_txda`
at module level, `import triton` reaches it through backend discovery, and
`torch_txda` aborts unless the TX8 device nodes are present — a docker build can
never be handed `/dev/accel`. The build instead asserts what it can: that the
wheel installs, and that `tsingmicro-opt`, `tx-profiler` and `libvr.a` are in it
at a plausible size. That assertion is not decoration —
`install_extension` prints a warning and *continues* when the CMake build tree did
not produce one, so a wheel missing `tsingmicro-opt` (482 MB) would otherwise be
built, gated and published. The import itself is verified on the backend's own
node, with the devices attached.

**Two settings that must stay unset.** Same as `hcu`, and for the same reason:
each of `tsingmicro.py`'s two cache entries short-circuits on the variable its
post-hook would export (`LLVM_SYSPATH`, `TX8_DEPS_ROOT`), so exporting either
sends the build to the vendor's ks3 bucket instead of the staged tree.

**Verified on a TX8110 node — the previous cp310 line** (tsm-249, 2026-10-21);
the cp312 rebuild for `tsm5.6.3` is not yet re-verified on a node. The cp310
wheel built on the published builder imports on the
`flagos-runtime-tsingmicro-tsm260610` image and runs a real kernel:
`import triton` reports triton 3.6.0 with
`backends == ['tsingmicro']`, the driver resolves
`GPUTarget(backend='txda', arch=1, warp_size=16)`, and a vector-add kernel
returns `max diff 0.0` against torch's own result. The runtime image already
carries the vendor's flagtree at `/opt/flagtree` on `PYTHONPATH`, so the check
installs the wheel to its own directory and prepends it — a bare `import triton`
would resolve to the vendor tree and prove nothing. The container needs
`--device /dev/accel --device /dev/accel_drv_mgr`; without them `torch_txda`
aborts at import, which is the same reason the build stage has no smoke test.

## Mthreads builder (`mthreads`)

The same shape as `hcu` — bare `ubuntu:22.04`, apt toolchain, the backend's
prebuilt inputs into FlagTree's offline cache — with these differences.

**The two musa lines are one FlagTree line at two interpreters.** The
`mthreads` file is the 4.3.6/5.2.0 lines' `cp310` (the 22.04 system python, and
what `configs.yaml` pins for both), and `mthreads-musa5.3.0` is the 5.3.0
line's `cp312` (torch 2.13.0 is cp312-only) — the same split, and the same
reason, as the `hcu`/`hcu-dtk2610` pair above. The two files do **not** publish
the same version: the cp310 file stays on `0.7.0+mthreads3.6`, while the cp312
file publishes `0.8.0rc1+mthreads3.6` because the cp312 wheel of 0.7.0 cannot
compile `tl.dot` on this line at all — its LLVM rejects
`llvm.musa.sqmma.desc.half`'s operand type, so every matmul fails to translate
to LLVM IR (the pointer and tensor-descriptor forms alike, in the plain runtime
with no plugin loaded). Both versions stay on the index, so a `==` pin still
selects by interpreter: the `cp310` wheel installs on neither 5.3.0 runtime —
pip refuses it with "not a supported wheel on this platform" — and the `cp312`
file of 0.7.0 is the broken one that 5.3.0 must not install.

**Two prebuilt trees, and the local binary moves on its own.** `mthreads.py`
registers `mthreads-llvm22` and `mthreads_local_binary`. The first is the LLVM
the backend compiles with; the second is the vendor's `llc` and `ld.lld`, which
`compiler.py` resolves by bare name. Neither is pinned to the other, and FlagTree
adopts a cache by *directory* name without comparing versions — so both tarballs
are `ARG`s, and one file holds one snapshot per key however many refs it builds.
`main` names v0.7.1 for both and both files stage that pair; the tag the cp312
file publishes (`0.7.0+mthreads3.6`) still names v0.6.1 and adopts the staged
v0.7.1 tree silently — the same trade the cp310 file made when it moved.

**No apt clang.** `FlagTreeOptions.cmake` puts the staged LLVM's `bin` on PATH and
names its `clang`/`clang++` as this backend's compilers, so an apt clang would be
a second one the build never looks at — and it copies the staged `FileCheck` into
the wheel.

**No pybind11 pin.** As with enflame and hcu, no prebuilt `.so` is an ABI
counterparty, so the gate asserts the invariant instead: `libtriton.so` and every
other tagged `.so` in `triton/_C` carry the same pybind11 internals version as the
`pybind11` the build installed.

**Verified on an MTT S5000 node** (2026-10-21). The wheel built on the published
builder imports on the `flagos-runtime-mthreads-musa5.2.0` image and runs a real
kernel: `import triton` reports triton 3.6.0 with `backends == ['mthreads']`, the
`Source-Commit` URL is in its metadata, and a vector-add kernel returns
`max abs err: 0.0`. Like tsingmicro, the runtime image already carries the
vendor's flagtree at `/opt/flagtree` on `PYTHONPATH`, so the check installs the
wheel to its own directory and prepends it — a bare `import triton` would resolve
to the vendor tree and prove nothing. The container needs
`--device /dev/mtgpu.0 --device /dev/dri` (the flags `build-config.yml` records
for this vendor); the driver imports no MUSA library at module scope, so the
import alone does not need them, but the kernel launch does.

**The `cp312` release wheel comes from `flagtree-wheel.yml` with
`target=mthreads-musa5.3.0`**, which builds `0.8.0rc1+mthreads3.6` as plain
`flagtree` into `flagos-pypi-mthreads` — the name and version `configs.yaml`
pins for the 5.3.0 runtime. The sibling `target=mthreads` builds the cp310 file
of the 0.7.0 line into the same index for the 5.2.0 line, off this file. Both
`prepare`-map to a runtime row for their runner labels and vendor index, and
pass no `BUILDER_IMAGE`, so each cold-builds from bare `ubuntu:22.04`.

The ref is upstream's `0.8.0rc1+triton3.6` tag (commit `6454fed4`), passed as
the dispatch's `flagtree_version`; the wheel version is
`0.8.0rc1+mthreads3.6`, i.e. our own label, not the ref's name. Both the
Containerfile default and the dispatch spell them separately — a ref string is
not a wheel version (`get_flagtree_version` would append `+git<sha>` to it).

**Verified on the same MTT S5000 node** (2026-11-15), at the version this line
published then. The wheel built from the cold `ubuntu:22.04` stage —
`flagtree-0.7.0+mthreads3.6-cp312-cp312-linux_x86_64.whl`, 117,754,837 B, gate
green (`libtriton.so` 22.04-clean at max GLIBC_2.34, pybind11 internals v12
uniform across `_C`) — and on the `flagos-runtime-mthreads-musa5.3.0` image it
installs under the 3.12 interpreter the runtime carries, `import triton`
reports triton 3.6.0 with `backends == ['mthreads']`, and the same vector-add
kernel returns `max abs err: 0.0` on an `MTT S5000`. Same wheel-to-its-own-directory
install and same `--device /dev/mtgpu.0 --device /dev/dri` flags as the cp310 row.

**That wheel cannot compile `tl.dot`, which is why 0.8.0rc1 replaced it**
(probed 2026-12-14). A 20-line ptr-dot kernel and its tensor-descriptor form
both die on the 5.3.0 runtime at IR translation, with or without the plugin
loaded: `llvm.musa.sqmma.desc.half` expects `ptr addrspace(3)` while the staged
llc sees an `i16`. The 0.8.0rc1 wheel built from the same staging
(`flagtree-0.8.0rc1.post20261214+mthreads3.6-cp312-cp312-linux_x86_64.whl`,
candidate lane) compiles both forms, and the daily `0.7.1.dev20261214` fixes it
too — so the tag itself moved, not our staging. `0.8.0rc1+mthreads3.6` is the
same ref, built through `flagtree-wheel.yml` into the vendor index, with the
gate above green (`flagtree-0.8.0rc1+mthreads3.6-cp312-cp312-linux_x86_64.whl`,
128,276,380 B). vLLM 0.32.0's F path then served Qwen3-4B to `" Paris. ..."`
on the rebuilt runtime.

**On the daily line**, under its own dist_name `flagtree-mthreads-musa5.3.0` so
the 5.3.0 line never collides with the `cp310` `flagtree-mthreads` project. It
builds on the published stage (`flagtree-builder-mthreads-musa5.3.0`, pushed
2026-11-16), which stages the v0.7.1 pair above; the cp312 release wheel is
built cold, from the same v0.7.1 pair.

## Kunlunxin builder (`kunlunxin`)

The same shape as `mthreads` — bare `ubuntu:22.04`, apt toolchain, the backend's
prebuilt inputs into FlagTree's offline cache, the 22.04 system python 3.10 and
therefore a `cp310` wheel — with these differences.

**Twelve prebuilt inputs — ten plus both revisions of the two bundles — and the
cache is matched by directory name.** `xpu.py` fetches each into
`~/.flagtree/xpu/<name>` and renames the extracted root to that name, so staging
is extract plus `mv`, not a plain untar. Several of those names carry the version
they hold (`xtdk-llvm19_20261013`, `xpu-sdnn-objects_v0.3.6.9.*`,
`xpu-python-impl-so_v0.3.6.9.*`), and the printf runtime shares its tarball root
with the LLVM 19 toolchain while landing as `xtdk-llvm19-printf` — the cache
name and the tarball root are different things and only the former is what
FlagTree looks up. The triton toolkits tarball is the one exception: it is rooted
at `.triton/` and gets `--strip-components=1`.

**The SDNN object bundle and the Python implementation ship in two revisions.**
One builder image serves three refs, and they do not agree on the bundle: `main`
declares `xpu-sdnn-objects_v0.3.6.9.2` / `xpu-python-impl-so_v0.3.6.9.5` since
FlagTree #1797, while the `0.7.1+xpu3.6` tag (the Containerfile's default ref)
and `release/v0.8.0-triton3.6` still declare `9.1` / `9.2`. The cache key is the
name with the version in it, so the two sets do not collide: both are staged and
each ref finds its own — no selector is needed, unlike `sunrise`, whose plugin
lands on one fixed path and therefore has to pick a set per rebuild. Both
revisions' tarballs are rooted at the same directory (`xpu-sdnn-objects/`,
`xpu-python-impl-so/`), so each is extracted and renamed before the next lands,
and both cache names are asserted at the end of the stage.

**The frontend is an environment variable, so the variable has to stay unset.**
Both LLVM cache entries short-circuit on `LLVM_SYSPATH`
(`pre_hook=check_env`) — a value there does not merely skip the staged tree, it
sends the build to the vendor's URL — and it is also what selects the leg:
public LLVM is the validated one and what `llvm-pub22` stages, XTDK the
fallback behind `TRITON_USE_XTDK_FRONTEND`. Neither is set here, so the entries
run and export the paths themselves. `llvm_trust` is staged and ordered first
regardless: it is the only package carrying `xpu3-elfconv-triton`.

**pybind11 is pinned to one patch release, 3.0.1.** The backend compiles
against prebuilt SDNN objects, which embed pybind11 internals **v11** — a tag
3.0.1 and 3.0.4 both provide. Only the patch release distinguishes them: 3.0.4
changed the internals constructor (pybind11 #5870) and SIGSEGVs in the
dispatcher, so the gate compares `pybind11.__version__` against the pin and not
just the internals tag. FlagTree names this same release in its own
`_PYBIND11_INTERNALS_TO_PIP` table.

**No apt `patchelf`.** The backend resolves it from `PATH` first and then from
the copy the public-LLVM tarball bundles; the bundled one is what the vendor's
own CI takes, so a second one would only add a way for the two to differ.

**No `TRITON_APPEND_CMAKE_ARGS=-DCMAKE_BUILD_TYPE=Release`**, unlike `metax`,
`mthreads` and `tsingmicro`. Kunlunxin's published vendor wheel is built the
default way (rel-with-asserts), and the optimization level is not a packaging
detail for a compiler — this builder reproduces the vendor build rather than
diverging from it. The price is a much larger wheel.

**`xre-Linux-x86_64` keeps its name.** The backend reaches it through a
hardcoded `/xpu/` path in `xpu.py` rather than through the cache key, so the
directory has to be there under exactly this name whatever `FLAGTREE_BACKEND`
says — which is why the row asserts the *directory* and not a file inside it.

**Verified on a P800 node** (2026-10-22). The wheel built on the published
builder imports on the `flagos-runtime-kunlunxin-xre5.37.1:2.3.0` image with
`backends == ['xpu']` and a `Source-Commit` in its metadata. Like the other
backends whose runtime image carries the vendor's flagtree at `/opt/flagtree`
on `PYTHONPATH`, the check installs the wheel to its own directory and prepends
it — a bare `import triton` would resolve to the vendor tree and prove nothing.

The kernel check is the one thing about this backend that does not look like
its siblings: **this stack's torch is a CUDA-alias build, so the P800 is
reached through `torch.cuda`, not `torch.xpu`** — `torch.cuda.get_device_name()`
reports `GPU` and `get_device_capability()` `(8, 6)`, and `torch.randn(device=
"xpu")` raises `Torch not compiled with XPU enabled`. What makes the backend
*active* is still FlagTree's own xpu one, so the proof is a vector-add kernel
launched through `torch.cuda` tensors returning `max abs err: 0.0`. The
container needs `--device /dev/xpu0 --device /dev/xpuctrl`.

## NVIDIA builder (`nvidia-cuda`)

`nvidia-cuda` splits its build environment from the ref the way `metax` does.
For this backend there is a second reason: it is also the row the daily builds,
so the split is what lets a daily run pay for the clone and the compile only.

```
ubuntu:22.04 ──> builder   apt toolchain + python 3.12 + prebuilt LLVM
                   │        published to flagos-dev by flagtree-builder.yml
                   ▼
                flagtree   clone the ref, compile triton, /wheels/*.whl
                           flagtree-wheel-daily.yml builds this on the published stage
```

**What the split removes.** A cold build spends its first minutes on `apt-get` +
deadsnakes python, then pulls the LLVM bundle — 1.23 GB, the flakiest network
step of the run — unpacks it, and only then reaches the clone. Built on the
published stage, none of that runs again: the layer is already in the base image
and the marker guard makes the instruction a no-op. On a day whose wheel is
already published there is nothing to build at all, and the run stops before
occupying the runner (see the skip below).

**It does not make the build fast.** The wall is compiling triton/MLIR against
that LLVM, not fetching it, and nothing here removes it. What the split buys is
that the apt/python/LLVM cost is paid when *it* changes rather than on every
build, and that a warm build's failure surface is the network clone and the
compiler.

**The LLVM comes from `flagtree-deps`, not upstream.** The same tarball is mirrored
at `flagos-filestore/flagtree-deps/` (where the other FlagTree builders stage their
prebuilt inputs); `DEPS_BASE`, `LLVM_HASH` and the tarball and directory names
derived from it are one `ARG` block. FlagTree consumes it through **`LLVM_SYSPATH`** —
the documented knob for a pre-installed LLVM, which its own CI uses for the
thrive backend. This is *not* the offline-cache mechanism `metax` / `sunrise` /
`iluvatar` use: those stage into `~/.flagtree/<backend>/` and rely on a
`register_cache` hook in FlagTree's per-backend module, and the default (nvidia)
backend has no such hook. It follows that **`TRITON_OFFLINE_BUILD` must stay
unset here** — on this backend it demands eight CUDA toolkit directories that
nothing stages, plus an offline directory holding FlagPrism and flagcx, and the
build fails without them.

**Nothing validates `LLVM_SYSPATH`.** A staged tree is trusted and used silently,
so a tree of the wrong revision would surface — at best — as a cmake error deep
in triton. The builder stage therefore leaves the hash it staged at
`/opt/flagtree-build-env.llvm`, and the wheel build checks three things against
it before compiling anything: that a record exists at all (a base image without
one did not come from the builder stage), that `LLVM_SYSPATH` really holds an
LLVM install tree (which is what catches `LLVM_HASH` being bumped here without a
republish), and that the record equals the `cmake/llvm-hash.txt` of the source
just cloned. Bumping `LLVM_HASH` means republishing the builder; the pin has
moved twice in the last six months upstream, so this is a real gate rather than
decoration.

**The two ways to build.** `flagtree-wheel-daily.yml` passes the published stage
as `BUILDER_IMAGE`, and the stage's marker file (`/opt/flagtree-build-env.ready`,
written last) turns its own earlier work into a no-op. A `docker build` with no
`--build-arg BUILDER_IMAGE` (the `flagtree-wheel.yml` sequence, and every local
build) defaults to `ubuntu:22.04` and stages the environment from scratch — the
same image, just without the pre-staged layers. The daily's `builder_image` input
takes either spelling, so the cold path is available on the runner too, without
waiting for a republished builder.

**The `flagtree` Python package is optional.** The 0.8.0 release lines differ:
triton3.5 and triton3.6 ship `python/flagtree/__init__.py`, while
`release/v0.8.0-triton3.7` is triton-only and leaves `python/flagtree` out.
The build runs `patch-flagtree-version.py` and asserts the installed
`flagtree.__version__` only when the source carries that module; otherwise it
checks that `python/triton/__init__.py` exists and verifies the triton-only wheel
through `triton` plus the distribution metadata.

**The source commit is recorded, not encoded.** After the clone, before `.git`
is removed, the build reads the commit with `git rev-parse --short=8` and writes
a `setup.cfg` into the clone carrying it as a `Project-URL`:

```ini
[metadata]
project_urls =
    Source-Commit = https://github.com/flagos-ai/flagtree/commit/87918b76
```

FlagTree ships no `setup.cfg` of its own — the build **fails** if one ever
appears, rather than silently overwriting it — and setuptools merges the file
into the `setup()` call on its own, so this reaches the wheel METADATA without
changing a line of FlagTree source. The alternatives were measured and rejected:
a hand-written `PKG-INFO` does not survive into METADATA, and appending to the
`egg_info` output does not either.

**FlagCX is built out, not in.** The build exports `USE_FLAGCX=OFF` to make sure that
the wheel carries no built FlagCX: no `libflagcx.so`, no `libflagcx_device.bc` and no
`flagcx_wrapper.py`. That is what the smoke test asserts, by those three names — not by
a `flagcx` substring, because upstream `main` also ships a plain-Python
`triton/experimental/_flagcx_config.py` that goes into every wheel whatever the switch
says. The runtime installs the `flagcx` package and, once FlagTree falls back to it
(upstream [#1393](https://github.com/flagos-ai/FlagTree/pull/1393)), uses that library
over the vendored copy. Until that merges the wheel carries no `flagcx_wrapper` either,
so TLE keeps distributed support off whether or not the package is installed.

Removing `.git` to make the version clean: FlagTree's `get_git_commit_hash()` appends
`+git<sha8>` whenever `git rev-parse` answers, which is why the SHA has to be read
*before* the removal. Read it back with `pip show -v`, not from the version.

## AMD builder (`amd`)

Unlike `metax` and `iluvatar`, the glibc argument is **not** why this line exists:
the vendor's `0.7.0+amd3.6` wheel was built on 22.04 too (its `libtriton.so`
carries `GCC: (Ubuntu 11.4.0-1ubuntu1~22.04.3)`, requires no symbol above
`GLIBC_2.34`, and is 892 MB against this build's 890 MB — same compiler, same
build type). What it does not carry is **provenance**: its METADATA has no
`Source-Commit`, and its `Wheel-Version` says only `setuptools (79.0.1)`. So this
line's reason is self-ownership and the `Source-Commit` record — plus the same
structural one every backend has: `amd` is one of FlagTree's default backends, so
a container that compiles it compiles `nvidia` too, and the CUDA redists have to
be staged for `setup.py` whichever backend the wheel is for.

```
ubuntu:22.04 ──> builder   apt toolchain + python 3.12 + LLVM f6ded0be + triton deps
                   │        published to flagos-dev by flagtree-builder.yml
                   ▼
                flagtree   clone the ref, compile triton (FLAGTREE_BACKEND=amd)
                           /wheels/*.whl, cp312
```

**No ROCm SDK is staged.** The `amd` backend vendors the hip/hsa/roctracer
headers it compiles against and opens `libamdhip64` at run time through
`ROCM_PATH` / `hipconfig` / `ldconfig` — so the build machine needs none of the
ROCm stack the runtime image carries. What it does need that `nvidia-cuda` does
not is **LLD**: `third_party/amd/CMakeLists.txt` asks for it explicitly
(`find_package(LLD REQUIRED CONFIG PATHS "${LLD_DIR}")`) and `triton_amd.cc`
includes `lld/Common/Driver.h`. The staged LLVM carries both (`lib/cmake/lld` and
`include/lld`), which is also why this row has its **own** `verify_stage` step
rather than the `verify` block: "the LLD config is present" is not something a
path list should be the only assertion for, and the nvidia step has no reason to
assert it.

**Staging the CUDA side without a CUDA SDK.** `setup.py` copies the CUDA redists
out of `~/.triton/nvidia/{cudart,cupti}` when the nvidia backend is in the build,
so those two caches come from the shared `build-deps-triton_3.6.x` tarball the
other bare-ubuntu stages already use — not from
`developer.download.nvidia.com`, which is the fetch this avoids.

**What the build gives up: `proton`.** `TRITON_BUILD_PROTON=OFF`, because the
profiler is not part of what the runtime uses. Measured on-node rather than
assumed: the wheel installs into the `amd-rocm7.2.4` runtime, `triton.profiler`
is unimportable, and `torch.compile` — inductor's `proton_profiling` branch is
the one consumer that references it — produces results identical to the vendor
wheel's tree (`maxdiff=1.526e-05` on both, 9/9 ops in the sweep). The A/B also
accounted for every other difference from the vendor wheel — its 182 extra files
are exactly three things: 164 under `triton/backends/nvidia/{include,bin}` that
`get_excluded_package_data()` drops by design for a non-nvidia build, 15 under
`triton/profiler/`, and the three proton files (`bin/proton`,
`bin/proton-viewer`, `triton/_C/libproton.so`). Nothing exists on our side that
the vendor wheel lacks.
`PYBIND11_SPEC=pybind11==3.0.1` is what makes that A/B
possible at all — it reproduces the vendor wheel's `pybind11` internals v11, so
the two `libtriton.so` are drop-in counterparts. The build asserts that
(`__pybind11_internals_v11`).

**One behavioral difference, and it is the intended one.** The vendor wheel's
`triton/FLAGTREE_BACKEND` is an **empty** file, so `_discover_backends()`
enumerates every entry point and the tree reports `['amd', 'nvidia']`; the active
one is then decided at run time by `driver.is_active()`. This build's exports
`FLAGTREE_BACKEND=amd` like every other row except `nvidia-cuda`, so the marker
carries `amd` and the tree reports `['amd']` — the backend is named at build time
rather than probed. Both resolve to `amd` on an amd node; the difference only
shows if someone tries to drive `nvidia` from this wheel.

**No `Release` override, unlike `nvidia-cuda`.** `TRITON_APPEND_CMAKE_ARGS` stays
unset for the reason `kunlunxin` gives: an optimization level is not a packaging
detail for a compiler, and this line's point is to be a counterpart of the vendor
wheel. The measurements agree — the two `libtriton.so` differ by 2.5 MB out of
~891 MB and carry the same 8 debug sections. The 22.04 objdump gate still runs,
so what the wheel may carry is bounded even at the default build type.

**On the daily line.** The first `main` wheel was A/B'd against the vendor one in
the `amd-rocm7.2.4` runtime (2026-11-13), the same way the tag build was before
it: identical `maxdiff` on all nine ops and on `torch.compile`, and a file delta
that is the design's — the nvidia payload `get_excluded_package_data()` drops,
`triton/profiler`, and proton — rather than a difference in the amd code.
`configs.yaml` declares `flagtree_daily: flagtree-amd`, so
`-e FLAGTREE_VERSION=latest` reaches the line from this backend's runtime image.

## PPU builder (`ppu`)

For provenance, and only that: the vendor's `0.7.0+ppu3.6` wheel on
`flagos-pypi-thead` carries **no `Project-URL` at all**, so nothing in it names
the commit it was built from.

Not a glibc line, and so **not** a 22.04 build unlike every other bare-ubuntu
stage: the vendor wheel is a 24.04 build itself — its `libtriton.so` carries
`GCC: (Ubuntu 13.3.0-6ubuntu2~24.04.1)` and needs `GLIBC_2.38` /
`GLIBCXX_3.4.32` — so there is no older floor to buy. This stage is a plain
`ubuntu:24.04` with the distro's own python 3.12 in a venv at
`/opt/build-venv` (24.04's interpreter is PEP 668 externally-managed, and every
install here is a build tool), no deadsnakes PPA.

**No PPU SDK is staged, and none is needed.** `third_party/ppu` compiles against
libc/std headers only (its `acblas_*.h` declare the handful of HGGC types they
name), nothing `find_package()`s a PPU component, and `$PPU_HOME` / `libhggc.so`
/ `ppu-llc` are all resolved lazily at kernel-compile and launch time — on the
node, where the SDK is.

**What it does need is `amd`'s staging.** `ppu` is in FlagTree's
default+extend codegen group, so `TRITON_CODEGEN_BACKENDS` is
nvidia + amd + ppu: the build compiles `third_party/amd`, which
`find_package(LLD REQUIRED CONFIG PATHS "${LLD_DIR}" NO_DEFAULT_PATH)`s and
includes `lld/Common/Driver.h`; and `setup.py` copies the nvidia backend's CUDA
redists out of `~/.triton/nvidia/{cudart,cupti}`. The stage therefore takes the
same two inputs `amd` does — LLVM `f6ded0be` (which is also what
`cmake/llvm-hash.txt` names on upstream's `main`) and
`build-deps-triton_3.6.x-linux-x64.tar.gz`, whose `json/` also supplies the
`nlohmann/json.hpp` proton and the PPU headers include.

`TRITON_BUILD_PROTON=OFF`, as on `amd` / `sunrise` / `iluvatar`. `USE_FLAGCX=OFF`
for the reason every row gives, and one more: `ppu` is not in FlagTree's
`FLAGCX_SUPPORT_BACKENDS`, so the flagcx submodule is never fetched for it.

**On the daily line.** The first `main` wheel was A/B'd in the
`thead-ppu2.1.0` runtime against the vendor `0.7.0+ppu3.6`: identical `maxdiff`
on the nine-op sweep and on `torch.compile` (`add`/`mul`/`relu` exact, the rest
between 7e-09 and 8e-02 on both trees — the matmul gap is the reference
matmul's own fp32 accumulation order, not a backend difference). The file delta
is the design's: the vendor wheel carries the 15 `triton/profiler/*` entries
that `TRITON_BUILD_PROTON=OFF` drops plus `triton/flagtune/runtime/graph_benchmark.py`,
and this wheel carries main-tree additions the 0.7.0 tag predates
(`triton/experimental/tle/...`, `triton/spec/metax/...`). `configs.yaml` declares
`flagtree_daily: flagtree-ppu`, so `-e FLAGTREE_VERSION=latest` reaches the line
from this backend's runtime image.

## Iluvatar builder (`iluvatar`)

Same reason as `metax`: the vendor's own wheel is built on Ubuntu 24.04. Measured
on `flagos-pypi-hosted`'s `flagtree==0.7.0rc2+iluvatar3.6` (cp312):

| Object | max GLIBC | max GLIBCXX | `__isoc23_*` |
|---|---|---|---|
| `triton/_C/libtriton.so` | **2.38** | **3.4.32** | 1 |
| `triton/_C/iluvatarTritonPlugin.so` | 2.29 | 3.4.26 | 0 |

22.04 is glibc 2.35 / gcc 11.4 (GLIBCXX 3.4.30), so a 22.04 client aborts before
`main()`. Rebuilt here, `libtriton.so` comes out at **GLIBC 2.34 / GLIBCXX
3.4.30 / no `__isoc23_`**, which is what the gate asserts. pybind11 is pinned to
internals **v12** (`PYBIND11_SPEC=>=3.1,<3.2`, resolving to 3.1.0) because this
wheel replaces the vendor's and must stay on the ABI the vendor's other objects
carry — the vendor wheel's `libtriton.so`, `flagtree/debugger/_native` and
`flagtree/profiler/_native` all embed v12. Unlike `metax` and `sunrise` there is
no prebuilt `.so` in *this* build to compare against (the plugin is compiled from
source in the same pass, and neither the staged LLVM nor the triton toolkits
carry a pybind11 tag), so the gate reads `PYBIND11_INTERNALS_VERSION` out of the
*installed* pybind11 and compares — the pattern `verify_ascend_wheel.py` uses.

**Two stages, one file.** `--target builder` is the build machine — apt
toolchain, python 3.12, the pre-staged iluvatar LLVM and triton toolkits — and is
what `flagtree-builder.yml` publishes to
`harbor.baai.ac.cn/flagos-dev/flagtree-builder-iluvatar-corex4.5.0:{version}`;
the default target is the wheel build on top of it. No stage of this file
installs CoreX: a plain 22.04 toolchain is what produces the wheel, and the
vendor SDK belongs to the runtime images.

**The wheel leaves this line.** The builder line publishes the stage and nothing
else: a wheel is a wheel line's deliverable, so one version never has two
uploaders. The upload path for this backend is `flagtree-wheel.yml` with
`target=iluvatar`, where `prepare` maps the target to the `iluvatar-corex4.5.0`
runtime row for its runner labels and vendor index while still passing no
`BUILDER_IMAGE` — this stage cold-builds from bare `ubuntu:22.04`.

**The plugin is linked in, not shipped.** This backend builds `triton_iluvatar.cc`
as an object and links it into `libtriton.so` (`add_triton_plugin` in
`third_party/iluvatar/CMakeLists.txt`), so there is no separate
`iluvatarTritonPlugin.so` as the vendor wheel has. The gate therefore asserts the
plugin's symbol (`translateLLVMIRToILUVATAR`) is *in* `libtriton.so` rather than
asserting a second file.

**Only binary artifacts are pre-staged.** `iluvatar-llvm22` (which the backend's
`register_cache` hook wires up as `LLVM_SYSPATH`) and the triton toolkits (where
FlagPrism finds json) come off our own filestore. Third-party **source** trees —
FlagPrism here, flagcx elsewhere — are not staged at all: FlagTree's own resolver
clones them during the build, so there is nothing for this file to pin and
nothing to go stale when upstream moves. `TRITON_OFFLINE_BUILD=1` is the vendor's
own setting for this backend and is what makes setup.py reject a dependency whose
syspath is unset — the check that keeps the staging honest.

The tarballs are staged **under the names upstream asks for**, and that name is
the only coupling: the LLVM version moves with the ref — FlagTree declares it in
`python/setup_tools/utils/iluvatar.py` and its own cache check adopts whatever is
at `~/.flagtree/iluvatar/iluvatar-llvm22-x86_64` — so a version bump is a rename
here and a republish, with the definition and the usage in the same snippet.
Nothing asserts the tarball's bytes: what the artifact *is* follows from its
name, and an md5 here would only fail after the fact, on an artifact nobody
chose.

**The gate is a file, not a heredoc.** It was written `RUN python - <<'PY'`,
which on Docker's **legacy builder** — what the CoreX nodes run — never reaches
python's stdin: the step runs an empty program and exits 0. It printed nothing,
and a wheel missing an assertion target built "successfully". It now writes
itself to `/tmp/gate.py` with `printf` and runs that, which behaves the same on
both builders. Anything meant to fail a build has to be exercised on the builder
the job actually runs on.

**The commit rides in the metadata.** As for `metax`: `.git` is removed before
`pip wheel` so the version comes out clean, and the commit read just before that
is carried as a `Project-URL: Source-Commit` line (mechanism above).

## Sunrise builder (`sunrise`)

Same reason as `metax` and `iluvatar`: the vendor's sunrise wheel is built on
Ubuntu 24.04 and drags `GLIBC_2.38` + `GLIBCXX_3.4.32` into `libtriton.so`, which
a 22.04 client cannot load. It is also the only builder here whose interpreter is
the base's own python 3.10 — sunrise builds against clang/lld 14 and ships a
`cp310` wheel — so its gate and smoke test are written for `python3.10`.

**clang/lld is a correctness requirement, not a preference.** Upstream builds
this backend with `TRITON_BUILD_WITH_CLANG_LLD=1` and it is load-bearing:
`cmake/FlagTreeOptions.cmake` lists the gluon-compiling backends for
`-Werror -Wno-attributes -Wno-comment -Wno-error=odr` but omits sunrise, which
falls into the else-branch `-Werror -Wno-covered-switch-default` — a clang-only
option. Under gcc-11 that option is unrecognized, so `-Werror` is fully armed and
`gluon_ir.cc`'s `GluonLayouts` (pybind11 `handle` fields of hidden visibility)
fails with `-Werror=attributes`. Upstream never sees it because its own sunrise
recipes always build with clang, which is also why this file stages clang/lld 14
with the unversioned symlinks `setup.py` and `-fuse-ld=lld` look for.

**Two stages, one file**, the `metax` shape: `--target builder` is the build
machine (apt toolchain, python 3.10, the prebuilt sunrise LLVM + plugin + triton
toolkits) and is what `flagtree-builder.yml` publishes to
`harbor.baai.ac.cn/flagos-dev/flagtree-builder-sunrise:{version}`; the default
target clones the ref and compiles on top of it.

**Three prebuilt inputs, staged by the names upstream asks for.** Unlike
`nvidia-cuda`, this backend has a `register_cache` hook
(`python/setup_tools/utils/sunrise.py`) that resolves its inputs out of
`~/.flagtree/sunrise/` — so the stage unpacks the LLVM and plugin tarballs there
under the cache keys `sunrise_<llvm package>` / `sunriseTritonPlugin.so`, and
the triton toolkits into `~/.triton`. Upstream moved the LLVM's key in #1625
(`sunrise_llvm22_dev_release` → `sunrise_llvm-ff67ef55-triton-v3.6.x`) while the
tarball root kept the old name, so the stage renames it on extraction. The
plugin `.so` is md5-gated to `f5fd6472`, the digest upstream itself declares; the
LLVM tarball is not, for the reason `iluvatar`'s is not.

**Two key sets, because the release tag never moved.** `main` and the 0.8.0 rc
line declare the keys above; the `0.7.0+sunrise3.6` tag, which `configs.yaml`
still pins, predates #1625 and declares the old ones
(`sunrise_llvm22_dev_release` + `llvm-71bd243f-triton-v3.6.x.tar.gz`,
`sunriseTritonPlugin_v0.6.0.4.tar.gz` md5 `4c77b8c0`). Both plugins land on the
same `sunriseTritonPlugin.so` path, so no single builder image serves both: the
stage carries both sets as ARGs and `DEP_KEYS=legacy` selects the tag's, while
the default `current` (and the published builder image) keeps serving `main`.
A `legacy` build over the published image re-runs the stage — the readiness
marker holds the four values, which differ between the sets.

**The LLVM tree is a full clang install.** `sunrise_llvm-ff67ef55-triton-v3.6.x`
carries `bin/clang` **and** `lib/cmake/mlir`, and its `stpu/bitcode/*.bc` is what the
cache's `post_hook` copies into `third_party/sunrise/backend/lib` — all three are
asserted by the builder line's `sunrise` stage check, because a stage missing any
of them builds a different wheel rather than failing.

**pybind11 is pinned to `==3.1.0`, not to a range.** The prebuilt
`sunriseTritonPlugin_v0.7.0.1.so` embeds pybind11 internals **v12**, and
upstream's `sunrise.py` maps v12 to exactly `pybind11==3.1.0` — its
`check_pybind11_abi()` compares the patch release, not just the internals
version, for the same reason `xpu.py` does. That table is on `main`, and the
`legacy` plugin (`v0.6.0.4`) matches it too — both are v12 — so the pin holds for
either key set. Against `0.7.0+sunrise3.6`, whose `sunrise.py` has only
`register_cache` and no table, the value reaches this build from upstream's rule
while the enforcement is ours: the gate reads the internals out of both the
prebuilt plugin and the freshly built `libtriton.so` and fails if they differ.
Same v12 as `iluvatar`, opposite of `metax`, whose plugin is v11.

**The wheel ships the `tang` alias.** Upstream renamed `triton.language.extra.tang`
to `ptpu`; `flag_gems <=5.3.4` still imports the old spelling, so the build
symlinks `ptpu -> tang` inside the backend's `language/` tree and the gate asserts
both directories are in the wheel.

**Two settings that are the vendor's, not ours.** `TRITON_BUILD_PROTON=OFF` (the
backend has no profiler) and `TRITON_OFFLINE_BUILD=1`, which makes `setup.py`
abort on a third-party package whose `*_SYSPATH` is unset — the check that keeps
the staging honest. What is staged for `~/.triton` is the triton-deps tarball,
rooted at `.triton/` and therefore unpacked with `--strip-components=1`.

## Evas builder (`evas`)

FlagTree's `evas` backend (EVAS E200) is in upstream `main` under
`third_party/evas`, and the vendor ships no Triton of its own — but no index
carries a wheel built from it, so this line is the only source of one. There is
also no upstream tag to pin or to name the version after: the default ref is a
`main` sha, and `FLAGTREE_WHEEL_VERSION` is a constant (`0.8.0+evas3.6`) — the
release line's convention of `<base>+<backend><triton minor>`, with the base
taken from what upstream declares on the ref.

**The stage needs nothing from the EVAS SDK.** It is a bare `ubuntu:22.04` with
the system python 3.10 — the interpreter the vendor's SDK wheels are built
against — and LLVM `f6ded0be` from the filestore, which is what
`cmake/llvm-hash.txt` names on `main`. FLIR is deliberately not staged: it is a
moving tree that FlagTree's own resolver clones at the commit the ref pins, and
a copy here would go stale on the first upstream bump. Only `evas` is compiled
(`TRITON_BUILD_PROTON=OFF`, no foreign backend in the wheel).

Upstream's `verify_release_evas.sh` is not the gate, and
`verify_evas_wheel.py` says why: two of its Stage-1 checks fire on a correct
wheel (it rejects the `triton/spec/` symlinks every FlagTree wheel carries, and
byte-greps `.so` files for `.debug_info`, which survives in `.strtab` on a
Release build). The script reproduces its sound half — install outside the
checkout, assert the backend registers, lower a TTIR module to linalg/memref —
and adds the `Source-Commit` carrier and version checks.

## Ascend builders (`ascend-cann9.0.0` / `ascend-cann9.2.1`)

The Ascend lines differ from the builders above in one structural way: **their
builder stage's cold base is the backend's own runtime image**, not a plain
Ubuntu — so their `BUILDER_IMAGE` default is a registry ref rather than
`ubuntu:22.04`, and a cold build pulls that image. They are also named after
the backend rather than the FlagTree line they build, so the Containerfile name,
`flagtree-wheel.yml`'s `target` and `generate_matrix.py`'s backend name are one
string.

FlagTree's Ascend build reads the CANN version *on the build machine* and uses it
to select the AscendNPU-IR branch/commit (`python/setup_tools/utils/ascend.py`,
`ASCEND_NPU_IR_PINS`); AscendNPU-IR is then compiled from source into the build
and the Ascend plugin links CANN's BiShengIR dialects. Building on
`flagos-runtime-ascend-cann{9.0.0,9.2.1}` makes that pairing automatic —
the pin follows the CANN the wheel will actually run against — and the image is
already a complete toolchain for the build (a 3.11 or 3.12 venv with
pip/ninja/pybind11, gcc/make/cmake/binutils, git/curl/tar, torch + torch_npu).
The `9.0.0` stage therefore adds no apt step; `9.2.1` adds exactly one
(`libzstd-dev`, see the table's note below). Same rule as the Megatron wheel
builder: build env == delivery env.

**Two stages, one file**, the shape the other four have. `--target builder` is
the runtime image plus the two prebuilt inputs staged into FlagTree's offline
caches, and is what `flagtree-builder.yml` publishes; the default target clones
the ref and compiles on top of it. The cold/warm knob is the same `BUILDER_IMAGE`
arg every other backend uses — pointed at the published stage, the staging below
the marker guard is a no-op, which is what spares a warm build the ~2.4 GB of
prebuilt deps (LLVM 2198.6 MiB + triton deps 238.0 MiB on the 9.0.0 line).

Both stages are **published** (2026-10-18, `flagtree-builder.yml` run
39130538293 with `push: true`; the `9.2.1` row on 2026-11-10, run 42778955533).
Manifest digests, as the registry reported them on push:

```
flagos-dev/flagtree-builder-ascend-cann9.0.0:2.3.0  sha256:c8ec13f3b309902bbfddcbc02929e93b81d9de863da325af033d8f5cfe7a006c
flagos-dev/flagtree-builder-ascend-cann9.2.1:2.3.0  sha256:0ff5feb379c4b01271f76346890e20f36e6d1e69e75aa5c97395c30afc0f4f75
```

The push step then reads each ref back and compares the served image against the
local one, so what a wheel line pulls is the image this repo built.

| | `ascend-cann9.0.0` | `ascend-cann9.2.1` |
|---|---|---|
| Base image | `flagos-runtime-ascend-cann9.0.0:{version}` | `flagos-runtime-ascend-cann9.2.1:{version}` |
| Interpreter | py3.11 (`cp311`) | py3.12 (`cp312`) |
| FlagTree branch (default) | `triton_v3.5.x` (build dir = repo root) | `triton_v3.5.x` (build dir = repo root) |
| Prebuilt LLVM | `llvm-7d5de303-…-compat_v0.6.0` (python311) | `llvm-7d5de303-…-compat_v0.7.0` (python312) |
| triton build deps | `build-deps-triton_3.5.x-linux-aarch64` | `build-deps-triton_3.5.x-linux-aarch64` |
| Wheel version | `0.7.0+ascend3.5` | `0.8.0+ascend3.5` |

The default ref is a **vendor release branch, not `main`**: each CANN line
tracks its own (3.5 for both CANN 9.0.0 and 9.2.1, 3.6 for the other vendors'
backends) and none follows upstream's tip. The wheel's version label carries
the vendor's `+ascend3.5` spelling — that is what the `configs.yaml` pins and
the backend docs reference — while the file is named after the backend.

**Both rows are on the 3.5 line; 9.2.1 is the one cp312 build on it.** The
9.2.1 runtime pins python 3.12 (torch 2.13.0 is cp312-only), so its LLVM is
the `python312-compat` tree: the mlir python_packages must match the
interpreter, which is why the 9.0.0 line's python311 tarball cannot be reused.
Both trees ship a clang driver, so the builder installs none; `libzstd-dev` is
there for the CMake exports (`LLVMExports.cmake` / `LLDTargets.cmake` list
`zstd::libzstd_shared` in `INTERFACE_LINK_LIBRARIES`, and the tree's
`Findzstd.cmake` only creates the target from a libzstd it can locate). The
python312 tree is on `flagtree-deps` beside the other one, so
`check_flagtree_contract.py` can compare what the builder stages.

**Why 9.2.1 spent three weeks on the 3.6 line (2026-11-28 – 2026-12-16).** The
3.5 wheel wrote MLIR bytecode v6, and this CANN's stock `bishengir-opt` 2.0.0
cannot read it for kernels that cast an integer to a pointer — vLLM's
`_apply_write_kernel` is one (#1929). Moving the row to the 3.6 line was a
workaround, and it cost the image the vendor's own toolchain: the base had to
carry CANN 9.0.0's `bishengir-opt` 1.1.0 in place of 9.2.1's 2.0.0. The real
fix landed upstream as `6241616c` — the writer is pinned to bytecode v4, the
version a reader from a drifted HIVM revision can parse — and it is on both
`triton_v3.5.x` and `release/v0.8.0-triton3.5`. With it, the stock 2.0.0
parses the compiler's output, the base carries no replacement component (the
swap was removed in #2186), and the row is back on the line its CANN pins.

**No `LLVM_SYSPATH` here, and that is the contract, not an omission.** The
3.6 line's staged tree was named `llvm-f6ded0be-4ca23101-ubuntu-arm64`, a key
the ref did not ask for by that name, so the wheel stage had to hand FlagTree
the path or it re-downloaded 1.32 GB on every build (the 2026-12-13 RC run
truncated it three times and failed the row). On the 3.5 line the staged
tarball *is* the cache key — `setup_helper.py` declares
`llvm-7d5de303-…-python312-compat` and `build-deps-triton_3.5.x-linux-aarch64`
by exactly those names — so `check_file()` finds both under `~/.flagtree` and
`~/.triton` and the build proceeds without a download. The wheel stage still
compares the ref's `cmake/llvm-hash.txt` against `LLVM_HASH`, so a ref that
moved to another LLVM fails loudly instead of silently building against the
staged tree.

`TRITON_BUILD_NPUIR` is deliberately **not** set to `OFF`: the 3.5 line
compiles AscendNPU-IR from source (its `ascend.py` pins the branch by the CANN
it detects on the build machine), and switching the stage off would drop the
dialects the vendor toolchain links. The `OFF` belongs to the 3.6 line's
gitcode delivery.

Notes that apply only here:

- **`PYTHONPATH` must be dropped during the build, the gate and the smoke test.**
  The runtime image's `/etc/profile.d/zz-flagos.sh` puts the *vendor* FlagTree
  (`/opt/flagtree`) on `PYTHONPATH` in every bash shell, so a naive
  `import triton` imports the vendor wheel. The source is cloned to
  `/opt/flagtree-src` (never `/opt/flagtree`), and the smoke installs into
  `/opt/wheel-test` and asserts `triton.__file__` plus the distribution version.
  `verify_ascend_wheel.py` is run with `PYTHONPATH=` for the same reason: its
  internals check has to read the pybind11 the build installed, not the vendor
  flagtree's tree.
- **Two build-time pins, two different contracts.** `PYBIND11_VERSION` (default
  `3.0.3`) is an ABI contract with the runtime: an unpinned install pulls 3.1.x,
  which imports fine but breaks at kernel-compile time on hardware.
  `NANOBIND_VERSION` (default `2.4.0`) is a contract with the prebuilt LLVM
  instead — its `MLIRDetectPythonEnv.cmake` asks for 2.4, and nanobind 3.x
  rejects that request, failing the build in cmake. Both are named `_VERSION`,
  not the `_SPEC` of the older builders: ARG splits on the first `=`, so
  `ARG X==3.0.3` would hand pip `pybind11=3.0.3`.
- **The internals gate compares, it does not pin.** A pybind11 internals version
  written as a literal here would be a second place for the pin to live and drift
  from. Instead the gate reads `PYBIND11_INTERNALS_VERSION` out of the
  *installed* pybind11's own `internals.h` — the way FlagTree's own
  `_installed_pybind11_internals()` does — and fails if `libtriton.so` or any
  other shipped `.so` disagrees with it.
- **The CANN version is a gate, not decoration**: `CANN_VERSION` is compared
  against the toolkit found in the image, so a wrong `BUILDER_IMAGE` fails the
  build instead of producing a wheel built against the wrong CANN. The gate reads
  the install-info file the image actually ships — flagtree reads only
  `ascend_toolkit_install.info`, which CANN 9.0.0 does not ship, so the 3.5 build
  logs `CANN version not detected` and takes its default pin (the cann9.0.0 line,
  correct for this image, and the gate is what proves it).
- **The source commit travels in a `setup.cfg` carrier**, like `nvidia-cuda`:
  neither branch ships a `setup.cfg` and neither `pyproject.toml` has a
  `[project]` table, so the file the build writes merges into METADATA on its
  own; `verify_ascend_wheel.py` asserts the resulting `Source-Commit`
  `Project-URL` is there exactly once — the contract the `daily:` row below
  relies on.
- **The prebuilt LLVM bundles are newer than the source they compile.** Each
  builder carries a `TRITON_APPEND_CMAKE_ARGS` workaround for a hard error that
  comes from the bundle rather than from flagtree: 3.5's FlagPrism
  does not compile without `<cstdint>`. See the Containerfiles for the specifics.
- One wheel serves both 910B and 910C per CANN version: only the ops package
  differs between the chips, and the AscendNPU-IR pin depends on the toolkit
  version alone — matching the vendor, which ships a single `+ascend3.5` wheel.
- The wheel version is **ours**, not the vendor's release label: it says which
  FlagTree line the wheel came from. A release publishes the clean version (no
  date), which is what `configs.yaml`'s `==` pin selects; the daily line carries
  the UTC date so a daily build is distinguishable from the release.
- The base image is the runtime image at the stack version (`configs.yaml
  version:`), which a version bump reaches later than the base images. Until it is
  published, `flagtree-wheel.yml`'s `base_image` input takes another tag of the
  same CANN line (e.g. a previous stack version). Blank = the derived runtime image, which is
  what a real build must use. That input reaches the build as
  `--build-arg BUILDER_IMAGE`, the same arg every other backend's cold base uses.
- **The proxy is the runner's, like every other builder.** The targets declare
  `http_proxy` / `https_proxy` / `no_proxy` and `flagtree-wheel.yml` relays all
  three verbatim; git, curl and pip read them on their own, and nothing in the
  build probes reachability or decides for the runner which endpoints are direct.
  A host a build must reach directly is therefore named in the runner's
  `no_proxy`, not in this tree.
- **`$ASCEND_HOME` is a symlink.** It resolves to
  `/usr/local/Ascend/ascend-toolkit/latest -> /usr/local/Ascend/cann`, and the
  install-info files sit two levels below it under `aarch64-linux/`. A `find`
  starting at it needs `-H`: without it `find` reports the link and stops, so a
  probe silently finds nothing (the builder line's `ascend` stage check failed
  this way in 39125616448). `verify_ascend_wheel.py` is unaffected — Python's
  `open` follows symlinks on its own.
- Both builders share `verify_ascend_wheel.py`, COPYed into the build rather than
  a heredoc: the CANN nodes still run Docker's legacy builder.
- Build cost on the CANN nodes: ~26 min per backend, most of it compiling
  AscendNPU-IR and triton at `MAX_JOBS=32`.
  The github clone is the variable part — when it retries, the run is that much
  longer, whatever the egress was doing.
- `upload=true` works from the CANN nodes (exercised 2026-09-17: both wheels are in
  `flagos-pypi-ascend`, beside the vendor's). Those runners run pip 22.0.2, which
  has no `--break-system-packages`, so the plain `pip install --upgrade twine
  pkginfo` fallback is the branch that actually runs there.
- **Both rows are on the daily line, on the 3.5 branch.** The daily does not
  build upstream's `main` here: ascend's fixes land on the 3.5 line, and each
  `daily:` row names that branch as `ref`. That is the same shape as every
  other backend's row — what differs is only that the ref is a vendor line
  rather than `main`. A date-stamped wheel of a branch that did not move is
  still a wheel of a new date, and the commit it was built from travels in its
  METADATA.
- **Their wheel tags are `cp311`/`cp312` on `aarch64`, not the `cp312`/`x86_64`
  of the `ubuntu:22.04` stages.** The build machine is the CANN runtime image,
  so the interpreter is the one that image ships. The `daily.wheel_tag` a row
  declares
  is checked against what the build produced, so a wrong one fails the run rather
  than publishing a wheel no CANN node can install.
- **The distribution name may be dotted, and that reaches the index.** A row may
  publish under `flagtree-ascend-cann9.0.0`, whose canonical (PEP 503) form is
  `flagtree-ascend-cann9-0-0` — dots are separators, not part of the name. Nexus
  serves only the canonical spelling, and a wheel's file name is a third string
  again (`flagtree_ascend_cann9_0_0-…`, `bdist_wheel`'s escaping). The plan job
  derives both, which is why the daily's skip probe reads
  `…/simple/flagtree-ascend-cann9-0-0/` rather than the declared spelling alone.
  Consumer-side any spelling works: pip, and `importlib.metadata`, normalize it
  themselves. `configs.yaml flagtree_daily` therefore spells these two rows the
  canonical way — the name is handed to pip, and this way what is written down
  is what the index actually serves.

## Build

Run from inside this folder:

```sh
podman build -t flagtree-build:0.7.0 -f nvidia-cuda .

# behind a proxy:
podman build --build-arg http_proxy=$http_proxy --build-arg https_proxy=$https_proxy \
             --build-arg no_proxy=$no_proxy \
             -t flagtree-build:0.7.0 -f nvidia-cuda .

# nvidia-cuda's build machine on its own, and then a wheel build on top of it:
docker build --target builder -t flagtree-builder-nvidia-cuda:ci -f nvidia-cuda .
docker build --build-arg BUILDER_IMAGE=flagtree-builder-nvidia-cuda:ci \
             -t flagtree-build:0.7.0 -f nvidia-cuda .

# ascend pair: aarch64 only, and the builder stage's cold base is the backend's
# runtime image (pulled from the registry if absent). The build clones github.com
# and fetches prebuilt deps, so the same three proxy args apply.
docker build -t flagtree-ascend-cann9.0.0:0.7.0 -f ascend-cann9.0.0 .

# ...and the same split as nvidia-cuda above, on the published stage:
docker build --target builder -t flagtree-builder-ascend-cann9.0.0:ci -f ascend-cann9.0.0 .
docker build --build-arg BUILDER_IMAGE=flagtree-builder-ascend-cann9.0.0:ci \
             -t flagtree-ascend-cann9.0.0:0.7.0 -f ascend-cann9.0.0 .

# amd: bare ubuntu, no ROCm on the build machine.
docker build -t flagtree-amd:0.7.0 -f amd .
docker build --build-arg BUILDER_IMAGE=flagtree-builder-amd:ci -t flagtree-amd:0.7.0 -f amd .

# ppu: bare ubuntu:24.04, no PPU SDK on the build machine.
docker build -t flagtree-ppu:0.7.0+ppu3.6 -f ppu .
docker build --build-arg BUILDER_IMAGE=flagtree-builder-ppu:ci -t flagtree-ppu:0.7.0+ppu3.6 -f ppu .
```

Useful build args (see the Containerfile for the full list):

- `FLAGTREE_VERSION` — FlagTree git branch/tag/sha to build; also the wheel version
  string (default `0.7.0` for `nvidia-cuda`, `0.7.0+amd3.6` for `amd`,
  `0.7.0+metax3.6` for `metax`,
  `0.7.1a1+iluvatar3.6` for `iluvatar`, `0.7.0+sunrise3.6` for `sunrise`,
  `0.7.0+ppu3.6` for `ppu`). This
  is the single version knob, and each default is the release the stack pins in
  `configs.yaml`: the wheel's version is what a client's `pip` ends up with, so
  the two are meant to agree.
  The ascend rows name it `FLAGTREE_REF`: their build machine is the backend's
  runtime image, whose `zz-flagos.sh` takes `FLAGTREE_VERSION` as a pip version
  request, so a branch name there reaches `pip install flagtree==triton_v3.5.x`
  and fails the build before the clone runs.
- `FLAGTREE_WHEEL_VERSION` — wheel version string; defaults to `FLAGTREE_VERSION`,
  so you normally only set `FLAGTREE_VERSION`. Every builder here ends up with a
  clean version (no `+git<sha>`): every builder here drops `.git` before
  `pip wheel`, and `FLAGTREE_PYPI_KEY`
  (md5-gated in FlagTree's `setup.py`) is the other route for a caller that holds
  the secret.
  On the ascend pair it defaults to `FLAGTREE_BASE_VERSION` too (the ref and the
  wheel label are two separate knobs there, but a release still publishes the
  clean version; only the daily line adds its date).
- `FLAGTREE_WHEEL_NAME` — the distribution name FlagTree's `setup.py` publishes
  under. Default `flagtree`; the daily line sets `flagtree-<backend>` (see below).
- `FLAGTREE_PYPI_KEY` — unlocks the clean version (md5-gated in FlagTree's
  `setup.py`). Set by no caller in this repo.
- `BUILDER_IMAGE` — the staged builders (every Containerfile here has one). The
  image stage 1 builds on; defaults to `ubuntu:22.04` (the cold build) except on
  `ppu`, which defaults to `ubuntu:24.04`, and on
  the ascend pair, whose cold base is the backend's runtime image and is therefore
  a registry ref. Pointing it at the published builder stage makes stage 1 a no-op
  — see the builder sections above. This is also the arg `flagtree-wheel.yml`'s
  `base_image` input reaches the build as.
- `DEP_KEYS` — `sunrise` only: `current` (default) stages the keys `main` and the
  rc line declare, `legacy` the ones the `0.7.0+sunrise3.6` tag still asks for.
  Reachable from `flagtree-wheel.yml`'s `dep_keys` input.

`nvidia-cuda`, `metax`, `enflame`, `tsingmicro` and `mthreads` build in `Release`
mode (`TRITON_APPEND_CMAKE_ARGS`), which strips `libtriton.so` (840 → ~150 MB)
and drops asserts; the rest keep upstream's default build type, because an
optimization level is not a packaging detail for a compiler and the vendor wheel
being matched was built that way (`kunlunxin` and `amd` say so in their own
files). Note the contrast with `amd`: it has no `Release` override, so its wheel
is the largest this line produces (~890 MB `libtriton.so`, 359 MB wheel). A smoke
test installs the freshly built wheel and imports
`triton`, failing the build if the wheel is broken. `nvidia-cuda` additionally
patches `python/flagtree/__init__.py` after the clone, and it, `amd` and the
ascend pair record the source commit (see below).

## Daily builds

`.github/workflows/flagtree-wheel-daily.yml` builds one wheel per day and
publishes it to `flagos-pypi-daily`, one distribution per backend that has an
enabled `daily:` row — `flagtree-nvidia`, `flagtree-metax`,
`flagtree-iluvatar`, `flagtree-sunrise`, `flagtree-enflame`, `flagtree-hcu`,
`flagtree-tsingmicro`, `flagtree-mthreads`, `flagtree-mthreads-musa5.3.0`,
`flagtree-kunlunxin`, `flagtree-amd`, `flagtree-ppu`, `flagtree-evas` and the
ascend pair today.
The release line (`flagtree-wheel.yml`, manual) is untouched: it keeps
publishing plain `flagtree` to the vendor indexes.

The version is a date, and nothing else:

```
flagtree_nvidia-0.7.1.dev20261015-cp312-cp312-linux_x86_64.whl
^^^^^^^^^^^^^^^ ^^^^^^^^ ^^^^^^^^
distribution    release  .dev date
```

**Consumer command.** With the backend in the distribution name, pip does the
ranking:

```sh
pip install --pre flagtree-nvidia   # newest nvidia daily, always
pip install --pre flagtree-metax    # newest metax daily, always
pip install flagtree-nvidia         # same thing today: no stable version of this name exists
pip uninstall flagtree-nvidia       # before switching back to the release name
```

`--pre` is the safe form — without it pip accepts pre-releases only while no
stable version of the name exists. Nothing under `flagtree-nvidia` is stable, so
both spellings resolve to the newest daily; a stable release of that name, if
one is ever published, would flip the no-`--pre` form over to it. What a plain
`pip install flagtree` gets is unaffected either way: dailies live under a
different name.

Inside a runtime or app image, `-e FLAGTREE_VERSION=latest` runs the nvidia
line's equivalent of the first command — the distribution name is read from the
image itself (`configs.yaml flagtree_daily`, written to
`/etc/flagos/flagtree-daily` at build time), so the caller names no backend and
the wheel lands in `/opt/flagtree` the same way a requested release does. It is
applied once per container: later shells reuse it, the next container re-fetches.
The `pip uninstall` above is not needed there — the tree is replaced wholesale,
and the dist-info changes name with it.

**Which commit is this?** Not from the version — from the wheel's metadata:

```sh
pip show -v flagtree-nvidia | grep Source-Commit
# Project-URL: Source-Commit, https://github.com/flagos-ai/flagtree/commit/87918b76

python -c "import importlib.metadata as m; \
           print(m.metadata('flagtree-nvidia').get_all('Project-URL'))"
```

Why the pieces sit where they do:

- **The date goes in the public segment, as `.dev`.** That is the only placement
  that is both a pre-release (so a plain `pip install flagtree` keeps resolving
  to the release) and numerically *above* the release it leads, so "newest
  daily" is version comparison rather than date-eyeballing. A dated release
  segment (`0.7.0.20261015`) is not a pre-release and would be picked by a plain
  `pip install flagtree`, shadowing the release; `0.7.0.dev<date>` sorts *below*
  `0.7.0`.
- **Nothing else is in the version.** The backend is the distribution name, and
  a backend token in the local segment cannot be matched anyway: a `==`
  specifier carrying a local label matches that whole segment exactly, and `dev`
  inside a local label compares as text — measured: `==0.7.1+nvidia3.6` matches
  neither `0.7.1+nvidia3.6.dev20261015` nor `0.7.1.dev20261015+nvidia3.6`, and
  `==0.7.1.*+nvidia3.6` is not even a valid specifier. With each backend its own
  project, `+nvidia3.6` repeats what the name already says.
- **The commit is metadata, not a filename.** FlagTree appends `+git<sha8>` to
  whatever version it is handed, so the only way to a date-only version is the
  `metax`/`sunrise`/`ascend` route: drop `.git` before `pip wheel`. The sha is
  read from `.git` first and written into the clone's `setup.cfg`, which
  setuptools merges into `setup()` on its own — that is what puts
  `Project-URL: Source-Commit, …` in the METADATA, with no line of FlagTree
  source changed (see the NVIDIA build section above).

Three knobs per backend, all in `packaging/flagtree/backends.yaml`'s `daily:`
block: `version_base` (the release this daily leads — move it when `configs.yaml`
moves on), `dist_name` (names the wheel) and `ref` (the FlagTree line that row
tracks — upstream's `main` everywhere but the ascend pair, which tracks its own
`triton_v3.5.x` (9.0.0) and the 3.6 line (9.2.1)). `ref` is declared rather than taken from the
Containerfile's own default, which is the vendor release a local build
reproduces. `wheel_tag` is the interpreter and platform the wheel wears: `cp312`
on the deadsnakes stages, `cp310` on sunrise (its 22.04 system python) and
`cp311`/`aarch64` on the ascend pair (its CANN runtime image).

**One distribution, three spellings of its name.** `dist_name` is what
`setup.py` is handed (`flagtree-ascend-cann9.0.0`); the file on the index is
`bdist_wheel`'s escaping (`flagtree_ascend_cann9_0_0-0.7.0.dev<date>-cp311-cp311-linux_aarch64.whl`);
the index path is the PEP 503 canonical form (`flagtree-ascend-cann9-0-0`). The
plan job derives the second and the third from the first, so the skip probe and
the filename gate agree with what lands — for the dashed names the three happen
to coincide, which is why nothing here noticed until a dotted one arrived.

**The cron skips a day that has already been published; a manual run never
does.** The version is known without a build — it is the UTC date — so the plan
job probes that row's index listing for today's filename and drops the row
before any build runner is occupied, with nothing for Nexus to reject. A
same-day cron re-run is skipped; a new UTC day always builds, even when the ref
has not moved, because the wheel for a new date is a new wheel. What it was
built from is in its METADATA, not in its name. The decision is per row, so a
backend already published today neither occupies its runner nor holds up another
backend.

The manual dispatch is the escape hatch for a fix merged after 01:37, so skipping
it would defeat the only reason it exists. It publishes the same version the cron
did, and the upload replaces the file — Nexus on this server has redeploy
enabled, so a duplicate is a replacement rather than a 400. A second manual run
that day replaces the first the same way. One consequence to know about rather
than discover: a consumer holding the already-fetched wheel in a warm pip cache
keeps it, since neither the version nor the URL changed.

**The date is the version, so a missed day does not come back.** The plan
computes `<version_base>.dev<today's UTC date>` and takes no date input; a
dispatch made later publishes the later date. An unpublished day is therefore a
permanent gap in that backend's daily line — 2026-10-18 is one, for every
backend, because the plan's 404-tolerance line was written to stdout and took
`matrix.json` with it, leaving the build matrix empty (#1411).

**A failed plan must not read as a green day.** The plan reaches the build job
through `$GITHUB_OUTPUT`, and an empty matrix *skips* the build job rather than
failing it — so a plan that dies still concludes the run `success`. The matrix is
therefore assigned to a variable before it is written: `matrix="$(jq -c . …)"`
carries jq's exit status into `set -e`, where the one-line
`echo "matrix=$(jq …)"` discards it. Both flagtree lines emit the matrix this way
(#1411's second half).

**And it builds on the published builder stage** (see the NVIDIA builder section
above): the `builder_image` input takes an override, and blank means the ref
derived from `build-config.yml` + `configs.yaml`. `ubuntu:22.04` is the cold path
and the fallback for before the builder has been published.

**Which rows it builds.** The schedule always builds every enabled row. A manual
dispatch may name rows instead, through the `backends` input — which is what
keeps a one-backend check from occupying every other backend's runner, and is
how a row is exercised before `enabled` is flipped (naming a row reaches a
disabled one, since `enabled` says whether the *schedule* builds it). An unknown
name fails the plan rather than dropping the row: an empty matrix skips the
build job and still concludes the run green.

**Caveat for consumers.** `flagtree`, `flagtree-nvidia` and `flagtree-metax` all
install the top-level `triton/` and `flagtree/` packages, and none declares
`Obsoletes`/`Provides`, so pip treats them as unrelated projects and installing
one over the other clobbers files rather than replacing. Uninstall the old name
first.

## RC line daily

`.github/workflows/flagtree-rc-daily.yml` builds the same wheels from the cycle's
release branch instead of `main`, and publishes them as plain `flagtree` to the
candidate index (`flagos-pypi-230`) so testers get upstream's branch fixes as they
land. Rows are the `rc:` blocks in `backends.yaml`.

```
flagtree-0.8.0rc1.post20261209+amd3.6-cp312-cp312-linux_x86_64.whl
         ^^^^^^^^ ^^^^^^^^^^ ^^^^^
         this RC  .post date  backend label
```

- `.post<date>` sorts above the RC it follows and below the next
  (`0.8.0rc1 < 0.8.0rc1.post20261209 < 0.8.0rc2`); a `.dev` would sort below it.
- The backend is the local label because the lane carries every flavor at one
  version under one name; nvidia is the only wheel without one. Consumers pin
  the whole version.
- The label names the ref's triton line (`+tsingmicro3.7`), not the
  Containerfile's default, and is recomputed when a dispatch overrides the ref.
- The index follows `configs.yaml`'s `version:`, so a new cycle never publishes
  into the previous lane. These builds stay out of `packages.yaml`
  (`docs/wheel-info.md`).
- Same builder stage as the daily, so `check_flagtree_contract.py` compares a
  row against both its `daily.ref` and its `rc.ref`.
- **Both ascend rows are on the 3.5 branch.** 9.2.1 and 9.0.0 both build
  `release/v0.8.0-triton3.5` on the RC line, because the 3.5 line is where
  ascend's fixes land and upstream cut that cycle's branch from it. Their wheel
  tags stay per-row (`cp312` / `cp311`) on `aarch64`, as on the daily.
  `base_image: runtime` is no obstacle — those rows publish a builder
  stage like every other row, and the rc line pulls the same one the daily does.
- **`evas` is on the line because an RC runtime image needs a wheel the lane
  carries** (`scripts/rc_pins.py` refuses the row otherwise, rather than
  installing the release wheel into an image tagged as an RC). Its branch has
  `third_party/evas`; `release/v0.8.0-triton3.7` does not, which is why the row
  pins 3.6 — the same line its daily's `main` carries today.

Both lines' matrices are planned by `scripts/flagtree_plan.py --line daily|rc`.

### `print(flagtree.__version__)`

When a ref ships `python/flagtree/__init__.py` (3.5 and 3.6 do; 3.7 does not),
upstream's module is `from triton import __version__`, so it reports the Triton
line the build forked (`3.6.0`) and never the wheel's own version.
`packaging/flagtree/patch-flagtree-version.py` rewrites it — inside the build,
after the clone and before `pip wheel`, with a grep gate so the build fails loudly
if upstream's module moves on — to read
`importlib.metadata.version("flagtree-nvidia")`, falling back to the Triton line
when the distribution is not installed. The fork is not modified.

The source commit is deliberately not added a second time here: it lives in
`Project-URL: Source-Commit` in the same dist-info the module already reads its
version from, so one lookup answers both "which FlagTree" and "which commit".

## Extract the wheel

The wheel is written to `/wheels` in the image:

```sh
id=$(podman create flagtree-build:0.7.0)
podman cp $id:/wheels ./wheels
podman rm $id
```
