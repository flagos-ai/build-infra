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

"""Resolve an RC build's pins per row from the candidate lane.

    python scripts/rc_pins.py amd-rocm7.2.4 "flagtree==0.7.0+amd3.6" 3.12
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

LANE_DISTS = ("flagtree", "flag_gems", "flagcx", "flaggems_vllm", "vllm_plugin_fl")

PURE_ONLY = frozenset({"flag_gems", "flaggems_vllm"})
MIXED = frozenset({"vllm_plugin_fl"})

# A build from a branch head, not a release: `<version>+g<sha>.d<date>`.
TEMP_RE = re.compile(r"\+g[0-9a-f]{7,40}\.d\d{8}")
# The `d<date>` part of a temp version — the day its branch head was built.
_TEMP_DATE_RE = re.compile(r"\.d(\d{8})")

AARCH64_VENDORS = frozenset({"ascend"})


def backend_arch(name: str) -> str:
    return "aarch64" if name.split("-", 1)[0] in AARCH64_VENDORS else "x86_64"


def _app_name(app_key: str) -> str:
    """vllm0.24.0 -> vllm."""
    return re.sub(r"\d[\d.]*$", "", app_key)


def _canonical(dist: str) -> str:
    return re.sub(r"[-_.]+", "-", dist).lower()


def _backend_token(label: str) -> str:
    """`tsingmicro3.7` -> `tsingmicro`."""
    return re.sub(r"\d[\d.]*$", "", label)


def _stem(dist: str) -> str:
    return re.sub(r"[-_.]+", "_", dist).lower()


def _version_of(requirement: str) -> str:
    """The version out of a `name==…` / `name===…` line, or ""."""
    return requirement.partition("==")[2].lstrip("=")


def wheel_tag(python: str, arch: str) -> str:
    tag = "cp" + python.replace(".", "")
    return f"{tag}-{tag}-linux_{arch}"


def _public(version: str) -> object:
    # Sort by the public part only; two rows differ only in the label.
    try:
        from packaging.version import Version
    except ImportError:  # pragma: no cover - a node without the CI pip install
        raise SystemExit(
            "rc_pins: ordering the lane's versions needs the 'packaging' "
            "module (python3 -m pip install packaging)."
        )

    return Version(version.split("+")[0])


def _order(version: str) -> tuple:
    """Sort key for lane versions: public part, then the temp build date.

    The label is not part of the order — two flavours of one version differ
    only in the local segment, and the caller has already selected one. A
    branch-head build (`+g<sha>.d<date>`) and a tag-form wheel of the same
    public version would otherwise tie, and `max` would pick whichever the
    index listed last rather than the newer build.
    """
    m = _TEMP_DATE_RE.search(version)
    return (_public(version), int(m.group(1)) if m else 0)


def _carries(version: str, label: str) -> bool:
    """Whether `version`'s local segment names the flavour `label`.

    Tag form: `+<label>` directly. Temp form (`+g<sha>.d<date>` already fills
    the local segment): the label follows a dot. Without the temp branch a
    lane whose only current wheel came from a branch head would read as "no
    wheel for this flavour" and a stale tag-built wheel would be pinned.
    """
    if "+" not in version:
        return False
    local = version.rpartition("+")[2]
    if local == label:
        return True
    return bool(TEMP_RE.search(version)) and local.endswith("." + label)


class Lane:
    """One run's view of the candidate lane, each index page read once."""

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
        if dist in PURE_ONLY:
            return ("py3-none-any",)
        if dist in MIXED:
            return ("py3-none-any", wheel_tag(python, arch))
        return (wheel_tag(python, arch),)

    def versions(self, dist: str, python: str, arch: str) -> list[str]:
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
        """The lane's newest `dist` for this row and label, or "".

        A label sits in the local segment: tag form `0.5.0rc1+py3`; a temp
        build puts its commit/date there instead, so the label follows a dot
        (`0.5.0rc1+ge95a7fc.d20261225.py3`). Between the two, the temp build's
        build date on the same public version decides, so the newest branch
        head wins over the tag-built wheel it supersedes.
        """
        out = []
        for v in self.versions(dist, python, arch):
            if label:
                if not _carries(v, label):
                    continue
            elif "+" in v:
                continue
            out.append(v)
        return max(out, key=_order) if out else ""

    def pin(self, requirement: str, python: str, arch: str, where: str = "") -> str:
        """Rewrite one exact requirement line to the lane's latest for the row."""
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
        return self.require(name, got, python, arch)

    def require(self, dist: str, version: str, python: str, arch: str) -> str:
        """The line that installs exactly `version`.

        `==` also matches every local label, so a bare one beside labelled
        flavours needs `===`.
        """
        if "+" in version:
            return f"{dist}=={version}"
        siblings = [
            v
            for v in self.versions(dist, python, arch)
            if "+" in v and v.partition("+")[0] == version
        ]
        return f"{dist}{'===' if siblings else '=='}{version}"

    def latest_rc_label(self, dist: str, label: str, python: str, arch: str) -> str:
        """FlagTree's version when the RC line relabelled this backend: one
        backend carries one FlagTree line, so a lone label is that line's own.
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
    """One row's RC pins, resolved together."""
    deps = [lane.pin(d, python, arch, where) for d in (backend_info.get("deps") or [])]
    flaggems_pin = (
        lane.pin(f"flag_gems=={flaggems}", python, arch, where) if flaggems else ""
    )
    flagtree = backend_info.get("flagtree") or ""
    if flagtree:
        flagtree = lane.pin(flagtree, python, arch, where)
    out = {
        "flagtree": flagtree,
        "flaggems": _version_of(flaggems_pin),
        "deps": deps,
    }
    if app_key:
        out["app_deps"] = [
            lane.pin(d, python, arch, where)
            for d in ((backend_info.get("deps_app") or {}).get(app_key) or [])
        ]
    if _app_name(app_key) == "vllm":
        # The plugin is not a configs.yaml pin; its label comes from the lane.
        # The lane's newest wheel for the label counts, branch-head build
        # included: the plugin line has no scheduled build, so a backend added
        # on its release branch (evas, 2026-12-24) exists only as a temp-form
        # wheel until a tag is cut, and refusing it would pin an older tag
        # wheel the backend cannot load.
        label = vllm_plugin.label(where, lane.repo)
        got = lane.latest("vllm_plugin_fl", label, python, arch)
        if not got:
            raise SystemExit(
                f"rc_pins: {where or 'row'} needs the plugin wheel "
                f"'vllm-plugin-fl+{label}', but {lane.base} carries no wheel "
                f"for it. Publish that flavor's RC wheel first — an RC image "
                f"must not fall back to the release pin, and a native row must "
                f"not take the pure-python wheel (the identity weak_ref_tensor "
                f"leaks VRAM, see packaging/vllm/plugin-build.yaml)."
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
