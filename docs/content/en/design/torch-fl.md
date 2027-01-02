---
title: torch-fl
weight: 90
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

Torch-FL ships one device-plugin wheel per backend. The wheel exposes the
FlagGems operators as a custom PyTorch device (`flagos`) and links the
vendor's libtorch and FlagTree, so each platform gets its own ABI and its own
vendor index — never the generic hosted index.

## How a wheel is built

The build runs inside the image Torch-FL's own CI uses for that platform, not
one of our runtime images: our backend images have moved past torch 2.10, and
the build refuses a torch outside `>=2.10,<2.11`. The per-platform build
image, Python tag and runner are fixed in the wheel workflow's matrix; the
`image` dispatch input overrides it for one run, and only for exactly one
platform.

The version is Torch-FL's own: torch minor plus the platform's
`wheel_local` (e.g. `2.10.0+cuda13.3`). Nothing in build-infra types a
version. The build fails loudly if the wheel's build environment does not
match its platform — upstream's own preflight gate — which is what a
wrong-image build would silently produce.

## The metax exception

The pinned upstream CI image for metax bakes `FLAGOS_WHEEL_LOCAL=metax3.8.0`
and ships MACA 3.8.0, so it produces `+metax3.8.0`. The MACA 3.8.1.3 backend
line instead builds in **its own runtime image** (which carries the 3.8.1.3
SDK and leaves `FLAGOS_WHEEL_LOCAL` unset) and passes the vendor torch ABI
explicitly, because the hook's unset indirect variable aborts the runtime
image's env setup.

## Full rationale

- [packaging/torch-fl/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/torch-fl/DESIGN.md) — the decisions, in a maintainer-facing form.
- [packaging/torch-fl/README.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/torch-fl/README.md) — the platform/build-image table and the run recipe.
