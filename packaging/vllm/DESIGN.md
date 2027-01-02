# vllm-plugin-FL native wheel — design

Status: **implemented.** Six backends ship a native `vllm_fl._C` wheel (the rows of
`packaging/vllm/plugin-build.yaml`); the rest stay pure-Python. The operator-facing
companion (what each wheel is, how the label maps to a backend) lives on the docs site
under **Design → vllm-plugin-FL**; this file is the design of record — why, not what.

Goal: ship the plugin's native `weak_ref_tensor` op to every backend whose torch dispatches
tensors on the CUDA key, so vLLM cudagraph capture holds a genuinely weak reference and does
not leak VRAM per captured graph.

## Context

The pure-Python wheel carries no `vllm_fl._C`, so `vllm_fl/ops/_C_ops_registry.py` falls back
to `("weak_ref_tensor", lambda t: t)` — a **strong** reference. vLLM cudagraph capture needs a
native `torch::from_blob` weak reference to stop `GraphEntry.output` from pinning the previous
graph's pool; with the identity fallback, VRAM grows per captured graph until OOM
(flagos-ai/build-infra#1428 hygon, #1431 MetaX).

The native op is host-side only (`csrc/cuda/weak_ref_tensor.cpp` + `torch_bindings.cpp`,
registered on `c10::kCUDA` via `TORCH_LIBRARY_EXPAND`) — no device kernels, no arch. `_patch_custom_ops`
already `import vllm_fl._C` before installing the fallback, so a wheel that carries the `.so`
never installs the identity.

### Decisions taken

| Question | Decision |
|---|---|
| Who needs `_C` | Backends whose torch dispatches tensors on the CUDA key (`tensor.is_cuda()` true): real CUDA, HIP, and MACA/CUDA-alias torch. That is **nvidia×2, metax×2, hygon×2, kunlunxin**. The plugin's own `is_cuda_alike()` is NOT the discriminator — it returns `False` for hygon, which empirically needed `_C` |
| Builder image | **None.** The wheel builds in-place inside each backend's **runtime** image (`flagos-runtime-<vendor>-<backend>:<version>`) via a `bash -c` block in `vllm-plugin-wheel.yml` — no per-vendor Containerfile |
| Build run flags | Every native row starts its build container with its vendor's `docker run` flags from `.github/build-config.yml` `run.vendors`, read through `scripts/run_flags.py` (the single reader). A row's build imports torch and some backends' torch aborts at import without the device (hygon's `libamd_smi.so`), while cmake's LoadHIP finds no GPU arch without `/dev/kfd` |
| Why no Containerfile | Build env must equal delivery env: the `.so` links the exact torch/ABI/glibc the app image runs against, so the build runs *inside* that backend's runtime image rather than a separate toolchain image that could drift |
| Per-backend variation | `packaging/vllm/plugin-build.yaml` knobs, not Dockerfiles: `cmake_args` (hygon), `metax_mxcc` / `gpp_direct` (g++-direct recipes), `wire_cuda_repo` + `cuda_nvcc` + `cuda_extra_apt` (nvidia), `torch_prefix` (g++ rows), `librt_symlink` |
| Build path split | nvidia/hygon take the cmake + `find_package(Torch)` path (nvidia needs `cuda-nvcc` via apt because TorchConfig FATALs without it); metax/kunlunxin take a plain-`g++` compile of the two host-side TUs — their torch ships no nvcc and `find_package(Torch)` dies at `enable_language(CUDA)` |
| Label scheme | Native wheels carry a local label = the **bare backend name** with `-`→`.` (`+maca3.7.2.1`, `+dtk26.4`, `+xre5.37.1`); **nvidia is the exception — its single native backend needs no disambiguation, so its wheel carries no label**. No vendor prefix — the wheel already lands on a per-vendor index, so the vendor would be carried twice. Derived from the backend key by `scripts/vllm_plugin.py`, never stored: the wheel build, the app build and the docs/verify side all call it, so the label a wheel carries and the label the app pins cannot drift |
| Label on a shared lane | A shared lane — the release cycle's candidate index (`flagos-pypi-230`) — carries every flavor at one version, so a bare `==` resolves to whichever flavor sorts last (measured: cp312 picked `+xre5.37.1`, cp310 `+dtk26.4`). There **every** wheel is labelled: pure `+py3`, each native row its own label, nvidia included. `scripts/vllm_plugin.py pin/label` take `--lane <repo>`; a vendor lane behaves exactly as before |
| Wheel version base | Whatever `vllm-plugin-wheel.yml` resolves for the built ref, never inferred from the branch name: a tag ref uses the tag itself, anything else is a temp form `<base>+g<sha7>.d<UTC date>`, where `<base>` is the nearest reachable tag from `git describe --tags --abbrev=0` — not the branch's nominal line (`0.5.0-dev` produced `0.5.0rc1+…`, because `v0.5.0rc1` is nearer than `v0.5.0.dev0`). `version_base` is the escape hatch when no tag is reachable; it replaces that base. App image tags and changelog `tags:` keys carry this public version, so read it off the build log (`>>> version form: …`) before writing a pending changelog entry — a guessed base names a tag the gate cannot find. |
| App-side pin vs app tag | Two forms, deliberately different. The **pin** (`PLUGIN_FL_VERSION`, what pip installs) carries the label, so the backend gets its own `.so` rather than whichever local version is newest on that index. The **tag** carries the public version only — the repository segment already names the backend, and a label there breaks the two consumers that parse the tag's suffix (the verify driver's pin recovery, the record step's plugin-commit drift gate). `scripts/vllm_plugin.py pin/public` converts between them; `pin()` is idempotent, so a pin read off a tag can be passed straight back in |
| Wheel tag | Derived from the wheel's members, never inherited from the source `Tag` — setuptools-rust stamps the *build* interpreter's tag regardless of what compiled. Native folds to `cp3xx-linux_x86_64` (the `.so`'s EXT_SUFFIX), pure to `py3-none-any`; the vllm repack runs the same rule (`packaging/script/repack.py`), with one override: a row whose version-scoped patch is written for a single interpreter sets `python_tag` in `wheel-platforms.yaml` and its wheel folds to `cp310-none-any` instead — otherwise a backend on another python sharing the index would resolve a tree patched for 3.10. Every other row keeps `py3-none-any`, because it modified nothing interpreter-specific. `none` stays the abi segment: no compiled member claims one |
| Recording | The publish steps leave a TSV manifest per lane; `record-wheel-info.yml` merges it into `packaging/packages.yaml` and opens a review-gated PR. The pure and native lanes pass disjoint `manifest_pattern` globs so one record job never cross-downloads the other's manifests |

## Not here

- metax `mcoplib` (fused kernels) — blocked, and not on the wheel's availability: the
  wheel exists on `flagos-pypi-metax`, but its `_C` extension registers `TORCH_LIBRARY(_C)`
  the same way `vllm_fl._C` does, so importing both aborts the process at plugin load.
  Since metax builds the native plugin (`metax_mxcc` in `plugin-build.yaml`), the two
  cannot share an image until vllm_fl's `csrc/registration.h` switches to
  `TORCH_LIBRARY_FRAGMENT`.
- A plugin-side fail-safe guard (force `cudagraph_mode=NONE` when no real weak-ref provider
  exists) — upstream vllm-plugin-FL change, not this repo.

## See also

- `packaging/vllm/plugin-build.yaml` — the per-backend field contract and rationale.
- `.github/workflows/vllm-plugin-wheel.yml` — `build-native` job (the `bash -c` build block).
- Docs site: Design → vllm-plugin-FL (operator summary, links back here).
