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

"""The one reader of `.github/build-config.yml runners`.

`runners.default` and each `runners.overrides` entry carry two fields:

    labels  the `runs-on` array CI queues on
    alias   the ssh alias the same machine answers to

Only `labels` reaches CI. `alias` is for the verify tooling, which must not read
~/.ssh/config to learn it.

Every consumer reads through here: `overrides` used to be a bare label list, and
a reader still doing `runners["overrides"][key]` would hand GitHub a dict, which
runs-on silently never matches.
"""

from __future__ import annotations

DEFAULT_KEY = "default"


def _entry(runners: dict, key: str) -> dict | list | None:
    if key == DEFAULT_KEY:
        return runners.get(DEFAULT_KEY)
    return (runners.get("overrides") or {}).get(key)


def labels_for(runners: dict, key: str) -> list[str] | None:
    """The `runs-on` array for a backend key, or None if the key is unknown."""
    entry = _entry(runners, key)
    if isinstance(entry, dict):
        entry = entry.get("labels")
    if isinstance(entry, str):
        return [entry]
    if isinstance(entry, list) and entry:
        return entry
    return None


def alias_for(runners: dict, key: str) -> str | None:
    """The ssh alias of the machine carrying the key's labels, or None.

    None means no alias is declared for the row; it is not inherited from a
    neighbouring row.
    """
    entry = _entry(runners, key)
    if not isinstance(entry, dict):
        return None
    alias = entry.get("alias")
    return alias if isinstance(alias, str) and alias else None
