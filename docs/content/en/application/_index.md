---
title: Application images
weight: 40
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


**Application images** are built on top of [runtime images]({{< relref "/runtime" >}}) and
package a ready-to-run AI application together with the FlagOS stack. Each
application is published as a per-backend image, and every image has its own
page with the image reference, prerequisites, and launch commands.

Application images are named after a **generic vendor** rather than the chip
brand (for example `generic-13.3`); base and runtime images keep their real
vendor names. The "Built on" reference on each page points at the runtime image
the application was built from, under its real name.

Pick an application and a backend to see how to run it:

{{< app-catalog >}}

## Native deployments

- [ggml-fl on SpacemiT K3 (native)]({{< relref "/application/ggml-fl-spacemit-k3" >}})
