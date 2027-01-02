---
title: FlagOS-Compressor
weight: 92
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

FlagOS-Compressor is a pure-Python, ~100 KB checkpoint-conversion and
quantization tool. It is the simplest packaging line in the repo: one
`py3-none-any` wheel, built from an upstream release tag, published to the
hosted index.

## How it moves

The wheel workflow is manual-only. A dispatch names the upstream ref (usually
a release tag), the build clones it and produces a wheel whose version is the
static string in that ref's `pyproject.toml`. There is no schedule and no
per-backend matrix — this is a release artifact, not a daily, and a publish
event is what `packages.yaml` records.

## Full rationale

- [packaging/flagos-compressor/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flagos-compressor/DESIGN.md) — the decisions, in a maintainer-facing form.
- [packaging/flagos-compressor/build.sh](https://github.com/flagos-ai/build-infra/blob/main/packaging/flagos-compressor/build.sh) — the build and its wheel-shape gate.
