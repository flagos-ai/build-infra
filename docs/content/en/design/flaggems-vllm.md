---
title: FlagGems-vllm
weight: 91
---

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

FlagGems-vllm is the pure-Python operator companion to vllm-plugin-FL. Like
FlagGems itself it is one `py3-none-any` wheel with no container, but its
version rule is different: upstream has no scm version, only a static string
in `pyproject.toml`.

## Lanes

- **daily** off `main`: the static base plus the UTC date
  (`0.3.0.dev20261104`), published to `flagos-pypi-daily`.
- **release-cycle RC**: a named version (`0.3.0rc1.post20261216`), published
  to the candidate lane.
- **release tag**: the tag itself, built by the `flaglibs` row and published
  to `flagos-pypi-hosted`.

The dated daily sorts above the declared dev version and below the release it
precedes; the RC stamp sorts above the RC it follows and below the next one.
If a manual dispatch names a tag and the static string disagrees, the build
warns and ships the tag.

## Gates

The wheel must be `py3-none-any` at exactly the computed version, and every
`*.yaml` under `src/` must be inside it — those are the per-backend tune
configs; a wheel that loses them still imports and then finds no configs on a
node. The daily line is not recorded in `packages.yaml`, for the same reason
the FlagGems daily is not: the catalog would gain a row per day.

## Full rationale

- [packaging/flaggems-vllm/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flaggems-vllm/DESIGN.md) — the decisions, in a maintainer-facing form.
- [packaging/flaggems-vllm/README.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flaggems-vllm/README.md) — the version rule and build recipe.
