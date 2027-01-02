# FlagOS-Compressor packaging — design

Status: **implemented.** `build.sh` is the whole build; this file is the design
of record — why, not what. The live facts are `.github/workflows/flagos-compressor-wheel.yml`
(the manual dispatch and its gates).

Goal: publish FlagOS-Compressor, the checkpoint-conversion and quantization
tool, as a pure-Python wheel on the hosted index, from an upstream release tag.

## Context

FlagOS-Compressor is pure Python and small (~100 KB, no C extension), so this
is the simplest packaging line in the repo: a plain venv script, no container,
no per-backend matrix, no version derivation.

| Property | Choice |
|---|---|
| Product | one `flagos_compressor` wheel |
| Wheel shape | `py3-none-any`, no platform tag |
| Version | static in upstream's `pyproject.toml` |
| Build env | GitHub-hosted runner, throwaway venv |
| Ref | an upstream release tag (manual dispatch, default `v0.1.0`) |
| Distribution | `flagos-pypi-hosted` |

### Decisions taken

| Question | Decision |
|---|---|
| No container | `py3-none-any` needs no vendor toolchain and carries no glibc floor — the same reason `packaging/flaggems` and `packaging/flaggems-vllm` are venv scripts |
| Manual-only | `workflow_dispatch` only, no schedule. The wheel is a release artifact, not a daily: a build off `main` would have nothing to publish (the version is static), and the publish event is what `packaging/packages.yaml` records |
| Tag-driven ref | The dispatch names a tag (or branch/commit) and the build clones it. This is how a release moves: the tag changes, the wheel version does not have to be re-derived |
| Wheel-shape gate | `build.sh` fails loudly unless the result is `py3-none-any`. The workflow re-checks the set that upload will send, so a non-pure wheel can reach neither upload nor the manifest |
| Upload | The shared `packaging/upload/upload-wheels.sh` container uploader, not twine on the runner — the same publish path as every other Nexus target in this repo |
| Manifest | Wired into `record-wheel-info`: a publish leaves one `.wheel-info` line per wheel and the shared job turns it into `packaging/packages.yaml`. Unlike the daily pure-Python lines, a compressor publish is a catalog event, not a per-day churn event |
