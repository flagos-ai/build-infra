# FlagGems-vllm packaging — design

Status: **implemented.** `README.md` is the operator-facing companion (how to
run the build, what the workflow inputs mean); this file is the design of
record — why, not what. The live facts are `packaging/flaggems-vllm/build.sh`
(the version rule and the two gates) and `.github/workflows/flaggems-vllm-wheel.yml`
(the lanes and their schedule).

Goal: ship FlagGems-vllm, the pure-Python operator companion to
`vllm-plugin-fl`, on the same three lanes FlagGems itself uses — a daily build
off `main`, a release-cycle RC line, and a release tag — without letting one
lane's version ever shadow another's.

## Context

FlagGems-vllm is **pure Python** and has no scm-generated version: upstream
declares a static string in `pyproject.toml`. That makes the packaging a plain
venv script (`py3-none-any`, no container), like `packaging/flaggems`, but with
a version rule of its own.

| Channel | Product | Built how |
|---|---|---|
| daily | `flaggems_vllm-<base>.dev<UTC date>-py3-none-any.whl` | plain script (`build.sh`), no container, off `main` |
| RC | `flaggems_vllm-<rc>.post<UTC date>-py3-none-any.whl` | same script, version named by `rc.yaml` |
| release | `flaggems_vllm-<tag>-py3-none-any.whl` | the `flaggems_vllm` row of `packaging/flaglibs`, from the release tag |

### Decisions taken

| Question | Decision |
|---|---|
| Version source | The static `pyproject.toml` string, never invented. An upstream release tag ships the tag (per `packaging/flaglibs/docs/decisions.md` D4). Anything else — the daily off `main` — strips the dev suffix from upstream's `X.Y.0-devN` line and appends the UTC date, producing `0.3.0.dev20261104`: it sorts above the declared dev version and below the release it precedes, which is what a build off the development line should be |
| Why a static version at all | FlagGems reads its version from git via `setuptools_scm`; FlagGems-vllm has no scm. Reading a tag or a dated stamp out of a declared string is the only thing upstream's own versioning can support |
| Tag vs. declared-string mismatch | When a manual dispatch names a tag and the static string disagrees, `build.sh` prints a WARNING and ships the tag. Upstream currently has one such tag (`v0.2.0`'s commit declares `0.1.0`); the `flaglibs` row ships the string, so the two lines name the same ref differently until upstream re-tags — nothing here depends on that being fixed |
| Version injection | Written into the throwaway clone's `pyproject.toml`, never upstream, and written back to be read — `[tool.*]` sections also carry `version =` lines, and a rewrite that landed on one of those would silently build the static value |
| RC line version | Named outright by `rc.yaml` (`<version_base>.post<UTC date>`), not derived. The RC line's ref is a release branch whose tip is past the RC tag; deriving from it would read the tip as another daily of a line that already has an RC. The `.post<date>` stamp sorts above the RC it follows and below the next one — the same stamp `packaging/flaggems` uses, for the same reason |
| Wheel-shape gate | The build fails loudly unless the result is `py3-none-any` at exactly the version above. A platform tag means the build hit a C++ backend; a different version means the rule missed the field the build backend reads |
| Config-completeness gate | Every `*.yaml` under `src/` must be in the wheel — those are the per-backend tune configs shipped via `[tool.setuptools.package-data]`. A wheel that loses them still imports and then finds no configs on a node, so the gate is a comparison against the source tree, not a count (the count is a property of the ref: v0.1.0 carries four) |
| Distribution | Daily → `flagos-pypi-daily` only. RC → the candidate lane (`flagos-pypi-230`) only. Release (the `flaglibs` row) → `flagos-pypi-hosted`. None replaces another — the same relationship `flaggems-wheel.yml` and `wheel-release.yml` have |
| Not in `record-wheel-info` | The daily line is excluded from the auto-catalog for the same reason the FlagGems and FlagTree dailies are: the catalog would gain a row per day. See `docs/wheel-info.md` |
