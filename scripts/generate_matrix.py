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

"""Generate a GitHub Actions build matrix for FlagOS images.

Reads configs.yaml and the runner mapping in .github/build-config.yml,
then emits a matrix of buildable backends.

Usage:
    python scripts/generate_matrix.py                             # base: all backends
    python scripts/generate_matrix.py nvidia-cuda13.3             # base: subset
    python scripts/generate_matrix.py --runtime                    # runtime: all
    python scripts/generate_matrix.py --runtime nvidia-cuda13.3    # runtime: subset
    python scripts/generate_matrix.py --app vllm0.24.0 nvidia-cuda13.3  # app: subset
    python scripts/generate_matrix.py --app megatron_rl0.17.1     # app: keyed backends

--runtime mode pre-computes all docker build args so self-hosted
runners don't need Python/pyyaml installed.  --app mode is the
same superset plus the per-backend app-layer env vars
(configs.yaml env.app.{app} — a versioned app key like vllm0.24.0 or
megatron_training0.17.1 resolves to the bare name vllm / megatron_training) serialized as
"KEY=value\n...".  Only backends whose deps_app carries the app
key are included (key presence = verified in the app's matrix).

A backend whose configs.yaml spec sets ``enabled: false`` is frozen: it is in
no matrix this script emits, on any mode, and a note naming it goes to stderr.
That is what makes the freeze effective — the workflows read their matrix from
here, so a frozen backend's images, its app images and everything built on top
of it stop rebuilding together. See scripts/backend_enabled.py.

``--rc`` builds the release cycle's candidate-lane matrix: every pin the lane
carries is resolved per row to that line's latest (scripts/rc_pins.py) and
written into the row, so the run log names the versions the image actually
holds. The lane itself is derived from configs.yaml ``version:``
(scripts/pypi_lane.py) — no caller passes it.
"""

# The annotations below use PEP 604 (`str | None`), a runtime error before 3.10,
# and the self-hosted runners build with whatever python3 they ship.
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_public import public_name
from backend_enabled import frozen_backends
from build_base import nexus_overrides, rewrite_host
from pypi_lane import lane_base, lane_repo
import rc_pins
import runner_info

# Vendors whose runtime images are built for aarch64 (docs/vendors/<vendor>.md
# records each one's CANN package tags). Everything else is x86_64.
AARCH64_VENDORS = frozenset({"ascend"})


def find_repo_root() -> Path:
    d = Path(__file__).resolve().parent.parent
    if (d / "base").is_dir():
        return d
    sys.exit("Error: cannot locate repository root (base/ not found)")


def load_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def buildable_backends(repo_root: Path, configs: dict):
    """Yield (name, has_base_file) for every configs.yaml backend.

    name is "{vendor}-{backend}", matching the base/ containerfile name.
    """
    for vendor, backends in configs.get("vendors", {}).items():
        for backend in backends:
            name = f"{vendor}-{backend}"
            yield name, (repo_root / "base" / name).is_file()


def runson_for(name: str, runners: dict) -> str:
    """Return the runner as a JSON-encoded array string."""
    labels = runner_info.labels_for(runners, name)
    if not labels:
        labels = runner_info.labels_for(runners, runner_info.DEFAULT_KEY) or ["ubuntu-latest"]
    return json.dumps(labels)


def deps_app_keys_for(configs: dict, name: str) -> dict:
    """Return the backend's deps_app dict (app key -> vendor packages)."""
    vendor, backend = name.split("-", 1)
    return (configs["vendors"][vendor][backend].get("deps_app") or {})


def _megatron_hosted_publishers(configs: dict, repo_root: Path) -> dict:
    """{(python, arch): backend} — the one backend that publishes to hosted.

    A megatron wheel is ABI-bound to a CPython minor version and a CPU arch,
    not to a vendor's torch, so one build serves every backend on that pair.
    The vendor indexes each get their own copy (app images and CI install from
    there), but flagos-pypi-hosted — the index the catalog and the site point
    users at — gets exactly one, or the copies would overwrite each other
    under the same filename.

    Declared in configs.yaml ``wheel_hosted_publishers:`` rather than derived:
    which pair a backend produces depends on the machine it runs on, which
    configs.yaml does not record, and picking "the first in the list" would
    make the published bytes depend on backend ordering.
    """
    return {
        (str(py), str(arch)): name
        for py, by_arch in (configs.get("wheel_hosted_publishers") or {}).items()
        for arch, name in (by_arch or {}).items()
    }


def _backend_arch(configs: dict, name: str) -> str:
    """The CPU arch a backend's runtime image is built for.

    configs.yaml carries no arch field, so the aarch64 vendors are named here
    and everything else is x86_64 — the default every build matrix has always
    assumed. docs/vendors/<vendor>.md is the fact page for each one.
    """
    vendor = name.split("-", 1)[0]
    return "aarch64" if vendor in AARCH64_VENDORS else "x86_64"


def _verify_hosted_publishers(configs: dict, publishers: dict) -> None:
    """Fail the matrix if wheel_hosted_publishers contradicts the backend.

    The (python, arch) key a publisher is declared under is what its build will
    actually produce, because the wheel is named from the runtime image it is
    built in. A declaration naming the wrong python or arch would attach the
    hosted flag to a backend that publishes a different wheel — silently, since
    a wrong-but-present entry still reads as "true" at upload time.
    """
    for (py, arch), name in publishers.items():
        try:
            vendor, backend = name.split("-", 1)
            info = configs["vendors"][vendor][backend]
        except (ValueError, KeyError):
            sys.exit(
                f"Error: wheel_hosted_publishers names '{name}' under "
                f"{py}/{arch}, but that is not a backend in configs.yaml"
            )
        actual_py = str(info.get("python", "3.12"))
        actual_arch = _backend_arch(configs, name)
        if (actual_py, actual_arch) != (py, arch):
            sys.exit(
                f"Error: wheel_hosted_publishers puts '{name}' under "
                f"{py}/{arch}, but it builds {actual_py}/{actual_arch}"
            )


def _registry(repo_root: Path) -> tuple[str, dict]:
    build_config = load_yaml(repo_root / ".github" / "build-config.yml")
    registry = build_config.get("registry") or {}
    return registry.get("host", ""), (registry.get("prefixes") or {})


def _base_matrix(configs: dict, runners: dict, repo_root: Path, selected: list[str]) -> dict:
    """Base-image matrix: {name, runson} plus the tag the push will carry.

    ``image_tag`` and ``version`` are what the changelog gate and the record
    step need — both address a push by its tag, so the workflow reads it from
    here rather than re-deriving it from configs.yaml a second time.
    """
    host, prefixes = _registry(repo_root)
    base_prefix = prefixes.get("base", "flagos-base")
    stack_version = configs.get("version", "latest")
    return {
        "include": [
            {
                "name": n,
                "runson": runson_for(n, runners),
                "version": stack_version,
                "image_tag": (
                    f"{host}/{base_prefix}/flagos-base-{n}:{stack_version}"
                    if host else f"flagos-base-{n}:{stack_version}"
                ),
            }
            for n in selected
        ]
    }


def _runtime_matrix(
    configs: dict,
    runners: dict,
    repo_root: Path,
    selected: list[str],
    app: str | None = None,
    tag_override: str = "",
    rc: bool = False,
) -> dict:
    """Extended matrix for runtime builds: includes all docker build args.

    All values come from configs.yaml + build-config.yml.  No git tag
    dependency — the version is read directly from configs.yaml ``version:``.

    ``tag_override`` names the runtime tag to build instead (an RC image, e.g.
    ``2.3.0rc1``). Only the runtime tag and the row's ``version`` move with it:
    there is no RC base image, so ``base_image`` keeps the release version, and
    the release tag itself is never written by an RC build.

    ``rc`` resolves every pin the candidate lane carries to that line's latest
    for the row, in place of the release pin (scripts/rc_pins.py). The lane is
    derived from the stack version, so it is never a parameter.

    When ``app`` is given, the matrix is the same superset plus the
    per-backend app env vars from configs.yaml env.app.{app}, serialized
    as "KEY=value\\n..." (same format as runtime_env) under ``app_env``,
    and the per-backend app deps from configs.yaml deps_app.{app}
    (space-separated) under ``app_deps``.  ``app`` is a deps_app key —
    every app key is the app name + its packaged version (vllm0.24.0 /
    sglang0.5.18 / megatron_training0.17.1) while env.app keys stay bare
    ('vllm' / 'sglang' / 'megatron_training'), so the env
    lookup strips a trailing version suffix.
    """
    host, prefixes = _registry(repo_root)
    base_prefix = prefixes.get("base", "flagos-base")
    runtime_prefix = prefixes.get("runtime", "flagos-runtime")

    stack_version = configs.get("version", "latest")
    mirror = configs.get("mirror", "https://mirrors.aliyun.com/pypi/simple")
    flaggems_ver = configs.get("flaggems", "")
    hosted_publishers = _megatron_hosted_publishers(configs, repo_root)
    _verify_hosted_publishers(configs, hosted_publishers)
    lane = lane_repo(stack_version) if rc else ""

    include = []
    for name in selected:
        vendor, backend = name.split("-", 1)
        backend_info = configs["vendors"][vendor][backend]

        # Image refs — version from configs.yaml, or the RC tag when one is
        # named. The base image is never overridden: an RC image is a build of
        # the runtime layer, so it sits on the release base.
        base_img = (
            f"{host}/{base_prefix}/flagos-base-{name}:{stack_version}"
            if host else f"flagos-base-{name}:{stack_version}"
        )
        runtime_tag = (
            f"{host}/{runtime_prefix}/flagos-runtime-{name}:{tag_override or stack_version}"
            if host else f"flagos-runtime-{name}:{tag_override or stack_version}"
        )

        # Per-backend build args. The vendor index and the daily index live on
        # the Nexus a row's nodes reach (build-config.yml nexus_overrides);
        # every other row uses the public host.
        name = f"{vendor}-{backend}"
        flagos_pypi = rewrite_host(
            configs.get("pypi_base", "").format(vendor=vendor),
            name,
            repo_root,
        )
        daily_pypi = rewrite_host(configs.get("pypi_daily", ""), name, repo_root)
        deps = " ".join(backend_info.get("deps", []))
        cpp_backend = str(backend_info.get("cmake_backend", "")).lower()
        cpp_extra = f"cpp-{cpp_backend}" if cpp_backend else ""

        # vllm-plugin-FL wheel flavor: the pure-python `build` fan-out leaves
        # VLLM_VENDOR unset (this key stays "" for the workflow env). The
        # native vllm_fl._C build no longer runs through this matrix — it is a
        # per-backend job in vllm-plugin-wheel.yml, gated on
        # packaging/vllm/plugin-build.yaml, which apt-installs the nvidia CUDA
        # toolchain only where needed (hygon/metax need none: csrc declares
        # LANGUAGES CXX and the op is host-side). The matrix key is kept for
        # compatibility so every downstream reader of the field is unchanged.
        vllm_vendor = ""

        # Per-backend runtime env vars — serialized as "KEY=value\nKEY2=value2"
        runtime_env = (backend_info.get("env") or {}).get("runtime", {})
        runtime_env_lines = "\n".join(
            f"{k}={v}" for k, v in (runtime_env or {}).items()
        )

        # Per-backend app env vars for one app — same serialization as runtime_env
        app_env_lines = ""
        # Per-backend app deps for one app — vendor-conditional packages only
        # (configs.yaml deps_app.{app}). Space-separated, same format as deps.
        app_deps = ""
        if app is not None:
            # env.app keys stay bare app names ('vllm' / 'sglang' /
            # 'megatron_training') while the --app key is the app name +
            # packaged version ('vllm0.24.0' / 'megatron_training0.17.1') —
            # resolve to the bare name by stripping the trailing version.
            env_key = re.sub(r"\d[\d.]*$", "", app) or app
            app_env = ((backend_info.get("env") or {}).get("app") or {}).get(env_key, {})
            app_env_lines = "\n".join(
                f"{k}={v}" for k, v in (app_env or {}).items()
            )
            app_deps = " ".join(
                (backend_info.get("deps_app") or {}).get(app, [])
            )

        # The candidate lane's pins for this row, resolved once and written
        # into the row. The release pins stay as they are: the lane's versions
        # are not derivable from them (a line crosses minors), and a build that
        # silently kept a release pin while the tag says RC is the failure the
        # resolution exists to prevent. An unresolvable row stops the matrix
        # rather than producing an image nobody can account for.
        plugin_fl_version = ""
        if lane:
            pins = rc_pins.resolve_row(
                # The matrix job runs on a hosted runner, which reaches only
                # the public Nexus: the inner name belongs to the row's nodes
                # and is applied where the build runs (build_runtime.py).
                rc_pins.Lane(
                    lane_base(lane, vendor, name, repo_root, rewrite=False), lane
                ),
                backend_info,
                backend_info.get("python", "3.12"),
                _backend_arch(configs, name),
                flaggems=flaggems_ver,
                app_key=app or "",
                where=name,
            )
            flaggems_ver_row = pins["flaggems"]
            flagtree_pkg = pins["flagtree"]
            deps = " ".join(pins["deps"])
            if app is not None:
                app_deps = " ".join(pins["app_deps"])
                plugin_fl_version = pins.get("plugin_fl_version", "")
        else:
            flaggems_ver_row = flaggems_ver
            flagtree_pkg = backend_info.get("flagtree", "")

        # The app layer installs flagcx as its own pinned step, so it needs the
        # version outside the deps string — taken from the deps pin itself (the
        # same wheel the runtime carries) rather than passed by hand.
        flagcx_version = (
            next(
                (
                    d.partition("==")[2]
                    for d in deps.split()
                    if d.partition("==")[0] == "flagcx"
                ),
                "",
            )
            if app is not None
            else ""
        )

        entry = {
            "name": name,
            # App-layer public name of this backend — the segment the app image
            # tag (and its changelog filename) is built with, for the vendors
            # whose app layer is published vendor-neutral (configs.yaml
            # app_public). Equal to `name` for every other vendor. `name` stays
            # the real backend key: it drives the runtime image, the runner
            # label, the status-matrix key and the Containerfile.
            "app_name": public_name(configs, vendor, backend),
            "version": tag_override or stack_version,
            "runson": runson_for(name, runners),
            "image_tag": runtime_tag,
            "flaggems_version": flaggems_ver_row,
            "base_image": base_img,
            "python_version": backend_info.get("python", "3.12"),
            "flagos_pypi": flagos_pypi,
            "daily_pypi": daily_pypi,
            "extra_pypi": mirror,
            "deps": deps,
            "cpp_extra": cpp_extra,
            "flagtree_pkg": flagtree_pkg,
            "flagtree_daily_pkg": backend_info.get("flagtree_daily", ""),
            "triton_pkg": backend_info.get("triton", ""),
            "triton_extra_pkgs": " ".join(
                backend_info.get("triton_post_install", [])
            ) if isinstance(backend_info.get("triton_post_install"), list) else "",
            "runtime_env": runtime_env_lines,
            "vllm_vendor": vllm_vendor,
            # "true" on the one backend that represents this wheel's
            # (python, arch) pair; "" everywhere else. megatron-wheel.yml pushes
            # to flagos-pypi-hosted only where this is set — see
            # _megatron_hosted_publishers.
            "hosted_publisher": "true" if hosted_publishers.get(
                (backend_info.get("python", "3.12"), _backend_arch(configs, name))
            ) == name else "",
        }
        # App build matrix = runtime fields + app env + app deps; --runtime
        # keeps no app_env/app_deps keys so runtime-image.yml output is unchanged.
        if app is not None:
            entry["app_env"] = app_env_lines
            entry["app_deps"] = app_deps
            # The app layer's two extra wheel pins (see flagcx_version above;
            # the plugin version has no release-line source at all, so an
            # ordinary build leaves it empty).
            entry["flagcx_version"] = flagcx_version
            entry["plugin_fl_version"] = plugin_fl_version
        include.append(entry)

    return {"include": include}


def main():
    parser = argparse.ArgumentParser(
        description="Generate GitHub Actions build matrix for FlagOS images",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--runtime", action="store_true",
        help="Generate runtime build matrix (includes docker build args)",
    )
    parser.add_argument(
        "--app", metavar="APP",
        help="Generate app build matrix for the named app key "
             "(vllm0.24.0 / sglang0.5.18 / megatron_training0.17.1 / "
             "megatron_rl0.17.1): runtime matrix fields + per-backend "
             "env.app.{APP} as app_env",
    )
    parser.add_argument(
        "backends", nargs="*",
        help="Optional subset of backend names",
    )
    parser.add_argument(
        "--tag",
        default="",
        help="Runtime/app: build this image tag instead of configs.yaml "
             "version: (an RC image, e.g. 2.3.0rc1). Only the runtime tag and "
             "the row's version move; the base image and the release tag do not.",
    )
    parser.add_argument(
        "--rc",
        action="store_true",
        help="Runtime/app: resolve the pins the release cycle's candidate lane "
             "carries to that line's latest, per row (scripts/rc_pins.py). The "
             "lane is derived from configs.yaml version:; it is never passed.",
    )
    args = parser.parse_args()

    repo_root = find_repo_root()
    configs = load_yaml(repo_root / "configs.yaml")

    config_path = repo_root / ".github" / "build-config.yml"
    build_config = load_yaml(config_path) if config_path.exists() else {}
    runners = build_config.get("runners") or {}

    all_backends = list(buildable_backends(repo_root, configs))
    frozen = set(frozen_backends(configs))
    buildable = {
        name for name, has_file in all_backends if has_file and name not in frozen
    }
    skipped = [name for name, has_file in all_backends if not has_file]

    if skipped:
        print(
            f"note: skipping backends with no base/ file: {', '.join(sorted(skipped))}",
            file=sys.stderr,
        )
    if frozen:
        print(
            f"note: skipping frozen backends (enabled: false in configs.yaml): "
            f"{', '.join(sorted(frozen))}",
            file=sys.stderr,
        )

    if args.backends:
        unknown = [n for n in args.backends if n not in buildable]
        for n in unknown:
            why = "is frozen (enabled: false in configs.yaml)" if n in frozen else \
                "is not a buildable base backend"
            print(f"warning: '{n}' {why}, ignoring", file=sys.stderr)
        selected = [n for n in args.backends if n in buildable]
    else:
        selected = [name for name, has_file in all_backends if name in buildable]

    if args.app:
        # App builds are gated by deps_app key presence (key presence = the
        # app was verified on that backend, so it builds/publishes; the value
        # may be [] — verified with no vendor-conditional package — hence
        # membership, not truthiness).
        app_key = args.app
        selected = [
            n for n in selected
            if app_key in deps_app_keys_for(configs, n)
        ]
        if not selected:
            print(f"warning: no backend in deps_app carries app key '{app_key}', "
                  f"matrix is empty", file=sys.stderr)
        matrix = _runtime_matrix(
            configs, runners, repo_root, selected, app=app_key,
            tag_override=args.tag, rc=args.rc,
        )
    elif args.runtime:
        matrix = _runtime_matrix(
            configs, runners, repo_root, selected, tag_override=args.tag, rc=args.rc
        )
    else:
        if args.tag:
            parser.error("--tag is a runtime/app tag; the base layer has none")
        if args.rc:
            parser.error("--rc is a runtime/app flag; the base layer has no lane")
        matrix = _base_matrix(configs, runners, repo_root, selected)

    print(json.dumps(matrix))


if __name__ == "__main__":
    main()
