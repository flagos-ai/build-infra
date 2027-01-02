#!/usr/bin/env python3

# Copyright 2026 FlagOS Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Collect pending (⬜) verification cells from the app status matrices.

The verify driver's plan job reads the status matrix YAMLs, collects every ⬜
(待验证) cell, and emits a matrix JSON of {app, backend, compiler, compiler_path,
image, verify_script, verify_args} — one entry per (app, backend, compiler) cell.
A cell is collected at the app's *primary* scenario: the layer its verify
script actually exercises end-to-end (install + import + workload — serve for
vllm, mock-data pretrain for megatron_training) — inference for vllm,
training for megatron_training. megatron_rl is *never* collected: its rl
scenario is upstream-blocked (MLF #116 + flash-attn wheel), so every rl cell
is marked ⛔ and skipped as a terminal symbol. The deeper megatron columns
(post_training / inference) are human/worker conclusions, not script-driven
verifications, so they are never turned into cells.

App keys are the app name + packaged version, and are the key of APP_VERIFY /
MATRICES below: megatron_training0.17.1 / megatron_rl0.17.1 / vllm0.24.0 /
vllm0.32.0 / sglang0.5.18 — the same key configs.yaml deps_app and the status
matrices are keyed by.

Every pending (⬜) compiler column becomes a cell — FlagTree (F) and Triton
(T) are each collected when their symbol is ⬜, in F then T order. The driver
passes each cell's compiler to the verify script as ``--compiler
flagtree|triton`` (both verify scripts already take that flag), so each
installed compiler path is exercised explicitly rather than the runtime
default.

Terminal symbols (✅/❌/⛔/？) and "—" (compiler absent on the backend) are
skipped; only ⬜ columns become cells. A backend frozen in configs.yaml
(``enabled: false``) is skipped whole — its ⬜ cells stay in the matrix as the
record of where the line stopped, but nothing is built for them to verify.
See docs/verify-orchestrator.md.

Usage:
    python scripts/verify_collect_cells.py                       # all 4 apps
    python scripts/verify_collect_cells.py --app vllm0.24.0      # one app
    python scripts/verify_collect_cells.py --json                # one-line (matrix)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from backend_enabled import frozen_backends
from vllm_plugin import pin as vllm_plugin_pin
import runner_info

REPO_ROOT = Path(__file__).resolve().parent.parent

# app -> verify script + the scenario column that script verifies.
# verify_args carries the extra flags the script needs beyond the positional
# backend; the driver appends ``--compiler flagtree|triton`` per cell so each
# installed compiler path is exercised explicitly (F -> flagtree, T -> triton).
# derive_plugin additionally appends ``--plugin-fl-version <v>`` derived from the
# backend's published image_tag (see plugin_fl_version below).
APP_VERIFY = {
    "vllm0.24.0": {
        "script": "packaging/vllm/verify/verify-vllm-backend.sh",
        "scenario": "inference",
        "verify_args": "--vllm-version 0.24.0",
        # derive_plugin: the serve test (Step 6) needs vllm-plugin-fl — without
        # it `export VLLM_PLUGINS=fl` loads no platform plugin and vllm raises
        # "Failed to infer device type". The plugin wheel version is per-backend
        # and encoded in the status matrix image_tag suffix, so the driver
        # derives it (plugin_fl_version) instead of hardcoding.
        "derive_plugin": True,
    },
    "vllm0.32.0": {
        "script": "packaging/vllm/verify/verify-vllm-backend.sh",
        "scenario": "inference",
        "verify_args": "--vllm-version 0.32.0",
        # derive_plugin: the serve test (Step 6) needs vllm-plugin-fl — without
        # it `export VLLM_PLUGINS=fl` loads no platform plugin and vllm raises
        # "Failed to infer device type". The plugin wheel version is per-backend
        # and encoded in the status matrix image_tag suffix, so the driver
        # derives it (plugin_fl_version) instead of hardcoding.
        "derive_plugin": True,
    },
    "megatron_training0.17.1": {
        "script": "packaging/megatron/verify/verify-megatron-backend.sh",
        "scenario": "training",
        "verify_args": "--scenario training",
    },
    "megatron_rl0.17.1": {
        "script": "packaging/megatron/verify/verify-megatron-backend.sh",
        "scenario": "rl",
        "verify_args": "--scenario rl",
    },
}

MATRICES = {
    "vllm0.24.0": "packaging/vllm/status_matrix.vllm0.24.0.yaml",
    "vllm0.32.0": "packaging/vllm/status_matrix.vllm0.32.0.yaml",
    "megatron_training0.17.1": "packaging/megatron/status_matrix.megatron_training0.17.1.yaml",
    "megatron_rl0.17.1": "packaging/megatron/status_matrix.megatron_rl0.17.1.yaml",
}

PENDING = "⬜"

# matrix column (F/T) -> --compiler value the verify scripts accept.
COMPILER_FLAG = {"F": "flagtree", "T": "triton"}


def stack_configs() -> dict:
    return yaml.safe_load((REPO_ROOT / "configs.yaml").read_text()) or {}


def stack_version() -> str:
    return stack_configs()["version"]


def runtime_image(backend: str, version: str) -> str:
    return f"harbor.baai.ac.cn/flagos-runtime/flagos-runtime-{backend}:{version}"


def runson_for(backend: str) -> str:
    """JSON-encoded `runs-on` array for the backend (same mapping as
    generate_matrix.py: build-config.yml runners.overrides, else default)."""
    config = yaml.safe_load((REPO_ROOT / ".github" / "build-config.yml").read_text()) or {}
    runners = config.get("runners") or {}
    labels = runner_info.labels_for(runners, backend)
    if not labels:
        labels = runner_info.labels_for(runners, runner_info.DEFAULT_KEY) or ["ubuntu-latest"]
    return json.dumps(labels)


def _pending_compilers(syms: dict) -> list[str]:
    """Compiler columns still ⬜ for a backend, in F then T order. A column is
    collected only when its symbol is ⬜; "—" (compiler absent on the backend)
    and terminal symbols (✅/❌/⛔/？) are skipped. Both F and T are collected so
    the driver exercises each installed compiler path explicitly."""
    return [c for c in ("F", "T") if syms.get(c) == PENDING]


def plugin_fl_version(matrix: dict, backend: str) -> str | None:
    """Recover the vllm-plugin-fl wheel version to pin for a backend, from its
    published image_tag.

    The app-image tag is ``{stack_version}-{plugin_version}`` with ``+``→``_``
    (vllm-app-image.yml runs ``tr '+' '_'`` on the plugin version), so the
    plugin version is the tag's suffix with ``_``→``+``. The tag carries the
    public version only, so this backend's native label is restored from the
    backend key — installing the bare version would resolve to whichever native
    build is newest on that index, i.e. to another backend's ``.so``. The status
    matrix ``image_tag`` is the single source of truth for "this backend is
    published" (record_image.py --layer app writes it on push), and the full-install
    verify path must pin the same wheel the app image baked to reach an
    identical serve environment.

    Returns None when the backend has no ``image_tag`` (nothing published, so
    no plugin wheel exists to install) or the tag carries no plugin suffix —
    the driver then omits ``--plugin-fl-version`` and the cell fails at
    install/serve, which is the correct "not verifiable yet" signal for an
    unpublished backend.
    """
    tag = ((matrix.get("backends") or {}).get(backend) or {}).get("image_tag")
    if not tag or "-" not in tag:
        return None
    return vllm_plugin_pin(backend, tag.split("-", 1)[1].replace("_", "+"))


def collect(app: str, version: str, backends: set[str] | None) -> list[dict]:
    matrix = yaml.safe_load((REPO_ROOT / MATRICES[app]).read_text()) or {}
    meta = APP_VERIFY[app]
    scenario = meta["scenario"]
    verification = matrix.get("scenarios", {}).get(scenario, {}).get("verification", {})
    # A frozen backend (configs.yaml `enabled: false`) keeps its ⬜ cells — the
    # freeze drops it from the build matrices, and nothing is being built for it
    # to verify against. Collecting them would dispatch cells that can only fail
    # at `docker pull` of a runtime the freeze deliberately stopped rebuilding,
    # and each failure would read as owed work on a line that is closed by
    # design. Same resolver as the build side; see scripts/backend_enabled.py.
    frozen = set(frozen_backends(stack_configs()))
    cells = []
    for backend, syms in verification.items():
        if backends is not None and backend not in backends:
            continue
        if backend in frozen:
            continue
        for compiler in _pending_compilers(syms):
            verify_args = meta["verify_args"]
            if meta.get("derive_plugin"):
                plugin = plugin_fl_version(matrix, backend)
                if plugin is not None:
                    verify_args = f"{verify_args} --plugin-fl-version {plugin}"
            cells.append({
                "app": app,
                "backend": backend,
                "vendor": backend.split("-", 1)[0],
                "compiler": compiler,
                "compiler_path": COMPILER_FLAG[compiler],
                "scenario": scenario,
                "image": runtime_image(backend, version),
                "verify_script": meta["script"],
                "verify_args": verify_args,
                "runson": runson_for(backend),
            })
    return cells


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", action="append", choices=list(APP_VERIFY),
                        help="collect only this app (repeatable); default all")
    parser.add_argument("--backend", action="append", default=None,
                        help="collect only this backend (repeatable)")
    parser.add_argument("--json", action="store_true",
                        help="emit one-line JSON (GitHub matrix input); default is indented")
    args = parser.parse_args()

    apps = args.app if args.app else list(APP_VERIFY)
    backends = set(args.backend) if args.backend else None
    version = stack_version()
    frozen = set(frozen_backends(stack_configs()))
    if backends:
        # Naming a frozen backend would otherwise return an empty matrix, which
        # reads as "this app has no pending cells" rather than "this line is
        # closed" — the two want different responses.
        named = sorted(backends & frozen)
        if named:
            print(
                f"note: skipping frozen backends (enabled: false in configs.yaml): "
                f"{', '.join(named)}",
                file=sys.stderr,
            )
    cells = [cell for app in apps for cell in collect(app, version, backends)]

    out = {"include": cells}
    if args.json:
        print(json.dumps(out))
    else:
        print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
