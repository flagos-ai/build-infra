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

"""Resolve an RC build's pins from the release cycle's candidate lane.

An ordinary build installs the release pins in configs.yaml. An RC build
installs the same packages off the candidate lane, at whatever that line has
today: `flagtree==0.8.0rc1.post20261215+amd3.6` where the config says
`flagtree==0.7.0+amd3.6`. That version is not derivable — the line moves daily
and its public version crosses minors (`0.7.0` -> `0.8.0rc1`) — so it is a
lookup, and this is where the lookup lives.

**Per row.** The lane's labels are per backend (`amd3.6`, `cann9.0.0`,
`mthreads3.6`) and its lines do not advance together, so one version cannot
serve a 26-row matrix: a single hand-passed pin resolves for one row and fails
for the other 25. Each row is resolved on its own, which is also what makes the
run log show what the image actually contains.

The label comes from the release pin itself — `flagtree==0.7.0+amd3.6` says
this backend's FlagTree is the `amd3.6` flavor, so its RC pin is whichever
`+amd3.6` wheel the lane carries. flag_gems and flaggems_vllm are unlabelled.
The vllm plugin is the exception: it has no release-line pin in configs.yaml, so
its label is derived from the lane (scripts/vllm_plugin.py) and its wheel must
be the released one, not a branch-head build under the same public version.

FlagTree's label is `<backend><triton line>`, and the RC line may have moved to
a newer triton than the release line pins (tsingmicro: `+tsingmicro3.6` at
release, `release/v0.8.0-triton3.7` on the RC line). When the exact label is
absent and the lane carries exactly one label for that backend, that one *is*
the RC line's label. A flagcx label names a backend's ABI (`rocm7.2.4`), where a
near-miss is a different build rather than the same line, so this fallback is
FlagTree's alone.

A package whose wheel for this row is not on the lane is an error, never a
silent fallback to the release pin: an image tagged as an RC that holds release
wheels is the one outcome this module exists to prevent.

    python scripts/rc_pins.py amd-rocm7.2.4 "flagtree==0.7.0+amd3.6" 3.12
    -> flagtree==0.8.0rc1.post20261215+amd3.6
"""

from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pypi_lane import lane_base, lane_repo  # noqa: E402
import vllm_plugin  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

# The lane carries one line of these; a lookup for anything else would only
# ever 404, so every other pin keeps its release version.
LANE_DISTS = ("flagtree", "flag_gems", "flagcx", "flaggems_vllm", "vllm_plugin_fl")

# How a distribution's wheels are tagged. `PURE_ONLY` ships py3-none-any
# wheels only; `MIXED` ships both — the plugin publishes the pure-python wheel
# on shared lanes and a per-backend native one (`vllm_fl._C`) wherever the
# backend builds it, and the local label, not the tag, tells the flavors apart.
PURE_ONLY = frozenset({"flag_gems", "flaggems_vllm"})
MIXED = frozenset({"vllm_plugin_fl"})

# A build from a branch head, not a release: `<version>+g<sha>.d<date>`.
TEMP_RE = re.compile(r"\+g[0-9a-f]{7,40}\.d\d{8}")

# Vendors whose runtime images are built for aarch64 (docs/vendors/<vendor>.md
# records each one's CANN package tags). Everything else is x86_64.
AARCH64_VENDORS = frozenset({"ascend"})


def backend_arch(name: str) -> str:
    """The CPU arch a backend's runtime image is built for.

    Same rule as generate_matrix.py's: configs.yaml carries no arch field, so
    the aarch64 vendors are named here and everything else is x86_64.
    """
    return "aarch64" if name.split("-", 1)[0] in AARCH64_VENDORS else "x86_64"


def _app_name(app_key: str) -> str:
    """vllm0.24.0 -> vllm; an app key carries its version in the key."""
    return re.sub(r"\d[\d.]*$", "", app_key)


def _canonical(dist: str) -> str:
    return re.sub(r"[-_.]+", "-", dist).lower()


def _backend_token(label: str) -> str:
    """The label's backend token: `tsingmicro3.7` -> `tsingmicro`."""
    return re.sub(r"\d[\d.]*$", "", label)


def _stem(dist: str) -> str:
    return re.sub(r"[-_.]+", "_", dist).lower()


def wheel_tag(python: str, arch: str) -> str:
    """The tag a wheel built for this row's interpreter and arch carries."""
    tag = "cp" + python.replace(".", "")
    return f"{tag}-{tag}-linux_{arch}"


def _public(version: str) -> object:
    # Once a label is fixed the lane's versions differ only in their public
    # part, and the label lives in the local segment — comparing whole versions
    # would order two rows' builds by their backend names.
    try:
        from packaging.version import Version
    except ImportError:  # pragma: no cover - a node without the CI pip install
        raise SystemExit(
            "rc_pins: ordering the lane's versions needs the 'packaging' "
            "module (python3 -m pip install packaging) — the CI matrix job "
            "installs it before resolving."
        )

    return Version(version.split("+")[0])


class Lane:
    """One run's view of the candidate lane, each index page read once.

    ``base`` is the lane's ``.../repository/<repo>`` on the Nexus the reader
    reaches. It is not always the row's own: the matrix is resolved on a hosted
    runner, which reads the public Nexus, while a row whose nodes carry a
    different one (build-config.yml ``nexus_overrides``) builds against that
    name. Both are the same service, so the versions they list are the same.

    ``repo`` is the lane's repository name. It is read where a label depends on
    the lane rather than on the release pin: on a shared lane every plugin
    flavor is labelled (scripts/vllm_plugin.py).
    """

    def __init__(self, base: str, repo: str = ""):
        self.base = base.rstrip("/")
        self.repo = repo
        self._files: dict[str, list[str]] = {}

    def filenames(self, dist: str) -> list[str]:
        if dist not in self._files:
            url = f"{self.base}/simple/{_canonical(dist)}/"
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    html = r.read().decode()
            except Exception as e:
                raise SystemExit(
                    f"rc_pins: cannot read {url} ({e}) — is the candidate lane "
                    f"reachable from this row's nodes?"
                )
            self._files[dist] = [
                h.rsplit("/", 1)[-1] for h in re.findall(r'href="([^"#]+\.whl)', html)
            ]
        return self._files[dist]

    def tags(self, dist: str, python: str, arch: str) -> tuple[str, ...]:
        """The wheel tags this row could install `dist` under."""
        if dist in PURE_ONLY:
            return ("py3-none-any",)
        if dist in MIXED:
            return ("py3-none-any", wheel_tag(python, arch))
        return (wheel_tag(python, arch),)

    def versions(self, dist: str, python: str, arch: str) -> list[str]:
        """Every version of `dist` on the lane that this row could install."""
        prefix = _stem(dist) + "-"
        tags = tuple(f"-{t}.whl" for t in self.tags(dist, python, arch))
        return [
            f[len(prefix):-len(tag)]
            for f in self.filenames(dist)
            if f.startswith(prefix)
            for tag in tags
            if f.endswith(tag)
        ]

    def latest(self, dist: str, label: str, python: str, arch: str) -> str:
        """The lane's newest `dist` for this row and label, or "" if none."""
        out = []
        for v in self.versions(dist, python, arch):
            if label:
                if "+" not in v or v.rpartition("+")[2] != label:
                    continue
            elif "+" in v:
                continue
            out.append(v)
        return max(out, key=_public) if out else ""

    def released(self, dist: str, label: str, python: str, arch: str) -> str:
        """The newest released (non-temp) `dist` carrying `label`.

        The label, not the wheel tag, selects the flavor: a native plugin row
        publishes a cp-tagged wheel under its own label, and a pure-python one
        publishes the py3 wheel under `py3` — the same distribution either way.
        """
        out = [
            v
            for v in self.versions(dist, python, arch)
            if not TEMP_RE.search(v) and v.rpartition("+")[2] == label
        ]
        return max(out, key=_public) if out else ""

    def pin(self, requirement: str, python: str, arch: str, where: str = "") -> str:
        """Rewrite one exact requirement line to the lane's latest for the row.

        A requirement that is not an exact pin comes back unchanged: there is
        no version in it to resolve, and inventing one would be a pin nobody
        wrote.
        """
        name, sep, version = requirement.partition("==")
        name = name.strip()
        if not sep or name not in LANE_DISTS:
            return requirement
        label = version.rpartition("+")[2] if "+" in version else ""
        got = self.latest(name, label, python, arch)
        if not got and name == "flagtree":
            got = self.latest_rc_label(name, label, python, arch)
        if not got:
            tags = " / ".join(self.tags(name, python, arch))
            raise SystemExit(
                f"rc_pins: {where or 'row'} needs {name}{'+' + label if label else ''} "
                f"from {self.base}, but the lane carries no {tags} wheel for it. "
                f"Build and publish that line's RC wheel first — an RC image must "
                f"not fall back to the release pin."
            )
        return f"{name}=={got}"

    def latest_rc_label(self, dist: str, label: str, python: str, arch: str) -> str:
        """FlagTree's version when the RC line relabelled this backend.

        The label is `<backend><triton line>`, and the RC line may have moved to
        a newer triton than the release pin names (`tsingmicro3.6` ->
        `release/v0.8.0-triton3.7` publishes `tsingmicro3.7`). One backend
        carries one FlagTree line, so when the exact label is absent and the lane
        holds exactly one label for that backend, that label is the line's own.
        """
        backend = _backend_token(label)
        if not backend:
            return ""
        found = {
            v.rpartition("+")[2]
            for v in self.versions(dist, python, arch)
            if "+" in v and _backend_token(v.rpartition("+")[2]) == backend
        }
        if len(found) != 1:
            return ""
        relabelled = found.pop()
        print(
            f"rc_pins: no '{label}' on the lane; this backend's line is "
            f"'{relabelled}'",
            file=sys.stderr,
        )
        return self.latest(dist, relabelled, python, arch)


def resolve_row(
    lane: Lane,
    backend_info: dict,
    python: str,
    arch: str,
    flaggems: str = "",
    app_key: str = "",
    where: str = "",
) -> dict:
    """One row's RC pins, resolved together.

    Returns ``flagtree`` (the requirement line), ``flaggems`` (the version
    alone — the Containerfile spells the name), ``deps`` and — when ``app_key``
    is given — ``app_deps``, each rewritten to the lane's latest for this row.
    A vllm app also gets ``plugin_fl_version``: the plugin is not a configs.yaml
    pin, so the lane is the only place it can come from.
    """
    deps = [lane.pin(d, python, arch, where) for d in (backend_info.get("deps") or [])]
    flaggems_pin = (
        lane.pin(f"flag_gems=={flaggems}", python, arch, where) if flaggems else ""
    )
    # The release pin names the label the release line publishes under; a
    # backend whose RC line moved to another triton carries another one, which
    # Lane.pin resolves (see latest_rc_label).
    flagtree = backend_info.get("flagtree") or ""
    if flagtree:
        flagtree = lane.pin(flagtree, python, arch, where)
    out = {
        "flagtree": flagtree,
        "flaggems": flaggems_pin.partition("==")[2],
        "deps": deps,
    }
    if app_key:
        out["app_deps"] = [
            lane.pin(d, python, arch, where)
            for d in ((backend_info.get("deps_app") or {}).get(app_key) or [])
        ]
    if _app_name(app_key) == "vllm":
        # Not a configs.yaml pin: the plugin version is a dispatch input on the
        # release line. On the lane every flavor is labelled — `+py3` for the
        # pure-python wheel, the backend's own for a native one — and the app
        # workflow's pin() leaves an already-labelled version alone, so the
        # label is resolved here, where a missing one is still an error.
        label = vllm_plugin.label(where, lane.repo)
        got = lane.released("vllm_plugin_fl", label, python, arch)
        if not got:
            raise SystemExit(
                f"rc_pins: {where or 'row'} needs the plugin wheel "
                f"'vllm-plugin-fl+{label}', but {lane.base} carries no released "
                f"wheel for it. Publish that flavor's RC wheel first — an RC "
                f"image must not fall back to the release pin, and a native row "
                f"must not take the pure-python wheel (the identity "
                f"weak_ref_tensor leaks VRAM, see packaging/vllm/plugin-build.yaml)."
            )
        out["plugin_fl_version"] = got
    return out


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    backend, requirement = sys.argv[1:3]
    python = sys.argv[3] if len(sys.argv) > 3 else "3.12"
    arch = sys.argv[4] if len(sys.argv) > 4 else "x86_64"
    repo = lane_repo(_stack_version())
    base = lane_base(repo, backend.split("-", 1)[0], backend)
    print(Lane(base, repo).pin(requirement, python, arch, backend))


def _stack_version() -> str:
    import yaml

    with open(REPO_ROOT / "configs.yaml") as f:
        return (yaml.safe_load(f) or {})["version"]


if __name__ == "__main__":
    main()
