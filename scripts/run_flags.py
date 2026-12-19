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

"""The one reader of `.github/build-config.yml run`.

`run.vendors.<vendor>` may carry up to three keys:

    toolkit      flags spliced into `docker run` (vendor container toolkit
                 installed on the host)
    raw          flags spliced into `docker run` (plain docker/podman + host
                 driver, no toolkit); empty string = generic `docker run`
    toolkit_cmd  a full wrapper command with an `{image}` placeholder that
                 REPLACES `docker run` (e.g. metax-docker). NOT flags — it must
                 never be spliced into a `docker run` command line.

Every consumer that builds a `docker run` command reads through `docker_flags()`,
which prefers `toolkit`, falls back to `raw`, then `run.default` (""). A vendor
that declares only `toolkit_cmd` (no `toolkit` / `raw` / `run.default`) cannot
be expressed as docker flags and is an error rather than an empty flag list —
an empty list would silently launch the container without its accelerator.

The docs pipeline needs the launch tiers themselves (including the wrapper
command and the toolkit-only case), so `launch_tiers()` owns the presence rules
for that too. `scripts/docs/gen_data.py` calls it rather than re-deriving them.

    python scripts/run_flags.py hygon
    -> -e DCU_VISIBLE_DEVICES=all (the flags `docker run` should receive)
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_CONFIG = REPO_ROOT / ".github" / "build-config.yml"


class RunFlagsError(SystemExit):
    """A `run` entry that cannot be used as `docker run` flags."""


def load_run_config(path: Path = BUILD_CONFIG) -> dict:
    """The `run` block of build-config.yml, or {} when absent."""
    with open(path) as fh:
        return (yaml.safe_load(fh) or {}).get("run") or {}


def _entry(run_cfg: dict, vendor: str):
    return (run_cfg.get("vendors") or {}).get(vendor)


def docker_flags(
    vendor: str,
    run_cfg: dict | None = None,
    *,
    require_entry: bool = False,
) -> list[str]:
    """Flags to splice into `docker run` for `vendor`.

    Preference: `toolkit`, then `raw`, then `run.default`. A vendor present
    only as `toolkit_cmd` raises: that entry is a launcher replacing
    `docker run`, so handing an empty list to a `docker run` call would omit
    the device silently. `require_entry` also raises for a vendor absent from
    `run.vendors` (callers that refuse to guess from `run.default`).
    """
    if run_cfg is None:
        run_cfg = load_run_config()
    entry = _entry(run_cfg, vendor)
    if entry is None:
        if require_entry:
            raise RunFlagsError(
                f"run.vendors in build-config.yml has no entry for {vendor!r} — "
                f"refusing to launch a container without the device flags its "
                f"backend needs"
            )
        entry = {}
    if isinstance(entry, str):
        raw = entry
        return shlex.split(raw) if raw else []
    if not isinstance(entry, dict):
        raise RunFlagsError(
            f"run.vendors.{vendor} in build-config.yml is not a mapping"
        )
    toolkit = entry.get("toolkit", "") or ""
    if toolkit:
        return shlex.split(str(toolkit))
    if "raw" in entry:
        raw = entry.get("raw") or ""
        return shlex.split(str(raw)) if raw else []
    if entry.get("toolkit_cmd"):
        raise RunFlagsError(
            f"run.vendors.{vendor} declares only toolkit_cmd (a wrapper command "
            f"that replaces `docker run`), not docker run flags — add a raw "
            f"tier for scripts that call docker directly, or launch through "
            f"the wrapper"
        )
    default = run_cfg.get("default", "") or ""
    return shlex.split(str(default)) if default else []


def launch_tiers(vendor: str, run_cfg: dict | None = None) -> list[dict]:
    """Ordered launch tiers for a vendor: a list of {kind, template}.

    `kind` is 'toolkit' (recommended, needs the container toolkit), 'raw'
    (device passthrough, docker/podman), or 'generic' (plain run, no device
    flags). `template` carries an `{image}` placeholder so each renderer can
    drop in the base or runtime image. Renderers map `kind` to a label, so the
    list is language-neutral.

    Presence rules on the vendor's run entry (a map): a `toolkit`/`toolkit_cmd`
    key -> toolkit tier; a `raw` key -> raw tier (empty string -> generic);
    no `raw` key -> no raw tier (toolkit-only). A legacy bare string is raw
    flags; an unlisted vendor gets a generic tier from the default.
    """
    if run_cfg is None:
        run_cfg = load_run_config()
    rv = _entry(run_cfg, vendor)
    d = rv if isinstance(rv, dict) else {}
    tiers = []
    if d.get("toolkit_cmd"):
        tiers.append({"kind": "toolkit", "template": d["toolkit_cmd"]})
    elif d.get("toolkit"):
        tiers.append({
            "kind": "toolkit",
            "template": f"docker run --rm -it {d['toolkit']} {{image}} bash",
        })
    if isinstance(rv, dict) and "raw" in d:
        raw = d["raw"]
    elif isinstance(rv, str):
        raw = rv
    elif rv is None:
        raw = run_cfg.get("default", "")
    else:
        raw = None         # dict without a raw key -> toolkit-only
    if raw is not None:
        flags = f"{raw} " if raw else ""
        tiers.append({
            "kind": "raw" if raw else "generic",
            "template": f"docker run --rm -it {flags}{{image}} bash",
        })
    return tiers


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    vendor = sys.argv[1]
    print(" ".join(docker_flags(vendor)))


if __name__ == "__main__":
    main()
