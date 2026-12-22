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

"""Per-app config lookup shared by the app-image build and docs consumers.

configs.yaml `env.app` and `app_launch` are keyed by bare app name (`vllm`)
with an optional version-qualified overlay (`vllm0.32.0`) for an app version
whose plugin contract differs. One resolver keeps generate_matrix.py,
build_bundle.py, gen_data.py and gen_descriptions.py from disagreeing about
which entry an app key resolves to.
"""

from __future__ import annotations

import re


def bare_app(app_key: str) -> str:
    """Strip a trailing app version from a deps_app key (vllm0.32.0 -> vllm)."""
    return re.sub(r"\d[\d.]*$", "", app_key) or app_key


def app_env(env_app: dict | None, app_key: str) -> dict:
    """Per-app env vars for one deps_app key.

    A version-qualified entry overlays the bare app entry, so the bare entry
    keeps covering every other version of the same app.
    """
    table = env_app or {}
    merged = dict(table.get(bare_app(app_key)) or {})
    if app_key != bare_app(app_key):
        merged.update(table.get(app_key) or {})
    return merged


def launch_flags(spec: dict | None, app_key: str) -> str:
    """Extra `docker run` options recommended for one app on a backend.

    A version-qualified entry replaces the bare entry when present.
    """
    table = (spec or {}).get("app_launch") or {}
    value = table.get(app_key)
    if value is None:
        value = table.get(bare_app(app_key))
    return str(value or "").strip()
