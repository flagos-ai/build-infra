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

from __future__ import annotations

"""Build FlagGems runtime container images.

Reads configs.yaml (the single source of truth for vendor/backend
dependencies) to resolve build arguments, then invokes `docker build`
with the appropriate --build-arg values.

Usage:
    python scripts/build_runtime.py <backend-key> [options]

Examples:
    python scripts/build_runtime.py nvidia-cuda13.3 --dry-run
    python scripts/build_runtime.py ascend-cann9.0.0 --tag latest
    python scripts/build_runtime.py metax --push
    python scripts/build_runtime.py nvidia-cuda13.3 --flaggems 5.4.0.dev601+g03122362d
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from version import image_version

# The runtime build needs the same --add-host lookup as build_base.py: a backend
# whose Nexus name lives only in its nodes' /etc/hosts is invisible inside a
# build container, which inherits the daemon's resolv.conf but not its hosts.
from build_base import internal_hosts, rewrite_host
from pypi_lane import lane_base, lane_repo, lane_url
import rc_pins

import yaml


def load_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def resolve_backend(backend_arg: str, configs: dict):
    """Resolve user input to (backend_info, vendor, backend).

    configs.yaml maps vendor → {backend: {spec}}.

    Accepts:
      - "nvidia-cuda13.3" (vendor-backend)
      - "metax" (vendor shorthand, if single backend)

    Returns (backend_info, vendor, backend) where:
      - backend_info is the backend spec dict from configs.yaml
      - vendor is the vendor name
      - backend is the configs.yaml backend name (for base/runtime image names)
    """
    vendors = configs.get("vendors", {})

    for vendor, backends in vendors.items():
        for backend, backend_info in backends.items():
            if backend_arg == f"{vendor}-{backend}":
                return backend_info, vendor, backend
            if backend_arg == vendor and len(backends) == 1:
                return backend_info, vendor, backend

    # Vendor name with multiple backends
    if backend_arg in vendors:
        backends = vendors[backend_arg]
        if len(backends) > 1:
            names = [f"{backend_arg}-{b}" for b in backends]
            sys.exit(
                f"Error: '{backend_arg}' has multiple backends: "
                f"{', '.join(names)}"
            )

    sys.exit(f"Error: '{backend_arg}' not found in configs.yaml vendors")


def git(repo_root: Path, *args: str) -> str | None:
    """Run a git command in repo_root; return stripped stdout or None."""
    try:
        r = subprocess.run(
            ["git", *args], cwd=repo_root, capture_output=True, text=True
        )
    except FileNotFoundError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def git_describe(repo_root: Path) -> str | None:
    """build-infra release version via `git describe --tags` ("v" stripped).

    Same scheme build_base.py stamps onto the base image tag.
    """
    try:
        r = subprocess.run(
            ["git", "describe", "--tags", "--always"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None
    if r.returncode != 0:
        return None
    desc = r.stdout.strip()
    if desc[:1] == "v" and desc[1:2].isdigit():
        desc = desc[1:]
    return desc or None


def base_registry(repo_root: Path) -> str | None:
    """Base-image registry prefix ({host}/{prefixes.base}) from build-config.yml."""
    cfg_path = repo_root / ".github" / "build-config.yml"
    if not cfg_path.exists():
        return None
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f) or {}
    reg = cfg.get("registry") or {}
    host = reg.get("host")
    prefix = (reg.get("prefixes") or {}).get("base")
    return f"{host}/{prefix}" if host and prefix else None


def runtime_registry(repo_root: Path) -> str | None:
    """Runtime-image registry prefix ({host}/{prefixes.runtime}) from build-config.yml."""
    cfg_path = repo_root / ".github" / "build-config.yml"
    if not cfg_path.exists():
        return None
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f) or {}
    reg = cfg.get("registry") or {}
    host = reg.get("host")
    prefix = (reg.get("prefixes") or {}).get("runtime")
    return f"{host}/{prefix}" if host and prefix else None


def resolve_base_image(
    vendor: str, backend: str, configs: dict, repo_root: Path
) -> str:
    """Full base image ref for the runtime FROM.

    {registry}/{prefix}-{vendor}-{backend}:{version}

    The version comes from configs.yaml ``version:`` (see version.image_version).
    Falls back to git describe when configs.yaml has no version.
    Falls back to :latest when no git tag is reachable (shallow checkout).
    """
    prefix = configs.get("base_image_prefix", "flagos-base")
    name = f"{vendor}-{backend}"
    version = image_version(repo_root)
    if version is None:
        version = git_describe(repo_root)
    if not version:
        print(
            "warning: no git tag reachable — base image tag defaults to :latest",
            file=sys.stderr,
        )
        version = "latest"
    img = f"{prefix}-{name}:{version}"
    registry = base_registry(repo_root)
    return f"{registry}/{img}" if registry else img


def resolve_build_args(
    backend_info: dict,
    vendor: str,
    backend: str,
    configs: dict,
    repo_root: Path,
    *,
    base_image_override: str | None = None,
    extra_pypi_override: str | None = None,
    include_tests_override: str | None = None,
    rc: bool = False,
) -> dict[str, str]:
    """Resolve all docker build-arg values for a given backend."""

    # The vendor index and the daily index live on the Nexus a row's nodes
    # reach (build-config.yml nexus_overrides); every other row uses the public
    # host. The runtime Containerfile derives its filestore from FLAGOS_PYPI, so
    # all three move together.
    row = f"{vendor}-{backend}"
    pypi_base = rewrite_host(
        configs.get("pypi_base", "").format(vendor=vendor), row, repo_root
    )
    pypi_daily = rewrite_host(configs.get("pypi_daily", ""), row, repo_root)
    mirror = configs.get("mirror", "https://mirrors.aliyun.com/pypi/simple")

    # Dependencies: explicit vendor packages from configs.yaml deps: (torch,
    # torchvision, etc.). Passed directly — no extras, no resolver ambiguity.
    # Extras are unreliable across vendor indexes because uv resolves by package
    # name and can't distinguish torch==2.8.0+metax from torch==2.9.0+musa.
    deps = " ".join(backend_info.get("deps", []))

    # C++ extension extra — a single named wheel (flag-gems-cpp-cuda) with no
    # multi-index resolution ambiguity. Empty when the backend has no C++ support.
    cpp_backend = str(backend_info.get("cmake_backend", "")).lower()
    cpp_extra = f"cpp-{cpp_backend}" if cpp_backend else ""

    # Both compilers are installed (when configured), each into its own side
    # dir: FlagTree → /opt/flagtree (default), Triton → /opt/triton. Neither
    # lives in site-packages, so their dist-infos (entry points) are only
    # visible when that compiler is active on PYTHONPATH — compiler() toggles
    # between them. When only one compiler is configured, it goes to its side
    # dir as the sole compiler and is baked as the default PYTHONPATH.
    flagtree = backend_info.get("flagtree", "")
    # This backend's daily-line distribution name, for `FLAGTREE_VERSION=latest`
    # (see configs.yaml). Empty for the backends with no daily row.
    flagtree_daily = backend_info.get("flagtree_daily", "")
    triton = backend_info.get("triton", "")
    triton_post = backend_info.get("triton_post_install", [])
    triton_extra = " ".join(triton_post) if isinstance(triton_post, list) else ""
    runtime_env = (backend_info.get("env") or {}).get("runtime", {})
    runtime_env_lines = "\n".join(
        f"{k}={v}" for k, v in (runtime_env or {}).items()
    )

    # An RC build's pins come from the matrix row, which resolved them once
    # (scripts/rc_pins.py) so the run log, the changelog and the image agree.
    # This build resolves them again with the same resolver — the matrix row
    # carries no build arg, only the values its log prints.
    flaggems = configs.get("flaggems", "")
    rc_pypi = ""
    if rc:
        repo = lane_repo(configs.get("version", ""))
        rc_pypi = lane_url(repo, vendor, row, repo_root)
        pins = rc_pins.resolve_row(
            rc_pins.Lane(lane_base(repo, vendor, row, repo_root), repo),
            backend_info,
            str(backend_info.get("python", "3.12")),
            rc_pins.backend_arch(row),
            flaggems=flaggems,
            where=row,
        )
        deps = " ".join(pins["deps"])
        flagtree = pins["flagtree"]
        flaggems = pins["flaggems"]

    args = {
        "BASE_IMAGE": base_image_override
        or resolve_base_image(vendor, backend, configs, repo_root),
        "PYTHON_VERSION": backend_info.get("python", "3.12"),
        "FLAGOS_PYPI": pypi_base.format(vendor=vendor) if pypi_base else "",
        "DAILY_PYPI": pypi_daily,
        "EXTRA_PYPI": extra_pypi_override or mirror,
        "DEPS": deps,
        "RUNTIME_PREREQS": " ".join(configs.get("runtime_prereqs", [])),
        "CPP_EXTRA": cpp_extra,
        "FLAGTREE_PKG": flagtree,
        "FLAGTREE_DAILY_PKG": flagtree_daily,
        "TRITON_PKG": triton,
        "TRITON_EXTRA_PKGS": triton_extra,
        "INCLUDE_TESTS": include_tests_override or "false",
        "RUNTIME_ENV": runtime_env_lines,
        "FLAGGEMS_VERSION": flaggems,
        # The release cycle's candidate lane, empty on every ordinary build.
        # An RC image installs its pinned compilers and FlagGems from it, which
        # is why the tag it carries is an RC tag and not the release one.
        "RC_PYPI": rc_pypi,
    }

    return args


def main():
    parser = argparse.ArgumentParser(
        description="Build FlagGems runtime container images",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "backend",
        help="Backend key (e.g. nvidia-cuda13.3, ascend-cann9.0.0, metax)",
    )
    parser.add_argument(
        "--flaggems",
        default="",
        help="FlagGems wheel version override (default: from configs.yaml)",
    )
    parser.add_argument(
        "--flagtree",
        default="",
        help="FlagTree wheel pin override, the whole requirement line "
             "(default: from configs.yaml). An RC line's wheels carry a dated "
             "version the config does not know.",
    )
    parser.add_argument("--base-image", help="Override base image")
    parser.add_argument("--extra-pypi", help="Override extra PyPI mirror URL")
    parser.add_argument(
        "--include-tests",
        choices=["true", "false"],
        help="Override whether to include tests",
    )
    parser.add_argument(
        "--registry",
        help="Container registry prefix (e.g. harbor.baai.ac.cn/flagos21)",
    )
    parser.add_argument("--tag", "-t", help="Override image tag")
    parser.add_argument("--push", action="store_true", help="Push after building")
    parser.add_argument("--no-cache", action="store_true", help="Build without layer cache")
    parser.add_argument(
        "--skip-cpp", action="store_true", help="Leave out the C++ extension wheel"
    )
    parser.add_argument(
        "--rc",
        action="store_true",
        help="Build an RC image: install the release cycle's candidate-lane "
             "wheels (the lane is derived from configs.yaml version:), the "
             "matrix having resolved this row's pins. An ordinary build never "
             "searches the lane.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print command without executing"
    )

    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    repo_root = script_dir.parent
    runtime_dir = repo_root / "runtime"

    configs_path = repo_root / "configs.yaml"
    containerfile = runtime_dir / "Containerfile"

    if not configs_path.exists():
        sys.exit(f"Error: {configs_path} not found")
    if not containerfile.exists():
        sys.exit(f"Error: {containerfile} not found")

    configs = load_yaml(configs_path)

    backend_info, vendor, backend = resolve_backend(args.backend, configs)

    build_args = resolve_build_args(
        backend_info,
        vendor,
        backend,
        configs,
        repo_root,
        base_image_override=args.base_image,
        extra_pypi_override=args.extra_pypi,
        include_tests_override=args.include_tests,
        rc=args.rc,
    )
    if args.flaggems:
        build_args["FLAGGEMS_VERSION"] = args.flaggems
    if args.flagtree:
        build_args["FLAGTREE_PKG"] = args.flagtree
    if args.skip_cpp:
        build_args["CPP_EXTRA"] = ""

    image_name = f"flagos-runtime-{vendor}-{backend}"
    version = configs["version"]

    if args.tag:
        tag = args.tag
    else:
        if args.registry:
            tag = f"{args.registry}/{image_name}:{version}"
        else:
            registry = runtime_registry(repo_root)
            tag = f"{registry}/{image_name}:{version}" if registry else f"{image_name}:{version}"

    # The version label follows the tag actually built, not configs.yaml: an RC
    # build tags the image `:2.3.0rc1` while the stack version stays `2.3.0`,
    # and runtime_image_status.py compares this label against the tag.
    label_version = tag.rpartition(":")[2] or version

    # OCI provenance stamped onto the built image (git is the source of truth),
    # mirroring scripts/build_base.py. `flagos.flaggems` records the wheel
    # version that was actually installed.
    commit = git(repo_root, "rev-parse", "HEAD") or ""
    created = git(repo_root, "show", "-s", "--format=%cI", "HEAD") or ""
    labels = {
        "org.opencontainers.image.version": label_version,
        "org.opencontainers.image.revision": commit,
        "org.opencontainers.image.created": created,
        "last-updated": created,
        "org.opencontainers.image.source": "https://github.com/flagos-ai/build-infra",
        "flagos.base": build_args["BASE_IMAGE"],
        "flagos.flaggems": build_args["FLAGGEMS_VERSION"],
    }

    cmd = ["docker", "build"]
    cmd += internal_hosts(repo_root, f"{vendor}-{backend}")
    if args.no_cache:
        cmd.append("--no-cache")
    for key, value in build_args.items():
        cmd.extend(["--build-arg", f"{key}={value}"])
    for key, value in labels.items():
        if value:
            cmd += ["--label", f"{key}={value}"]
    # Classic builder does not forward the runner proxy into builds — relay it
    # as --build-arg (ARG-only: never reaches image config). no_proxy goes
    # verbatim: only the runner knows which endpoints are internal, and a value
    # invented here overrides that. Sending loopback instead put FILE_STORE
    # (flagos.net) inside the tunnel, where the proxy answered CONNECT 500.
    proxy_env = {
        scheme: os.environ.get(f"{scheme}_proxy") or os.environ.get(f"{scheme}_proxy".upper())
        for scheme in ("http", "https")
    }
    proxy_env = {s: v for s, v in proxy_env.items() if v}
    for scheme, value in proxy_env.items():
        cmd += ["--build-arg", f"{scheme}_proxy={value}"]
    if proxy_env:
        no_proxy = os.environ.get("no_proxy") or os.environ.get("NO_PROXY")
        if no_proxy:
            cmd += ["--build-arg", f"no_proxy={no_proxy}"]
    # Wheel-based install: the image installs FlagGems from PyPI, so the build
    # context no longer needs the FlagGems source tree (no COPY). Use runtime/
    # as a trivial context. --flaggems-dir is kept only to derive the version.
    cmd.extend(["-f", str(containerfile), "-t", tag, str(runtime_dir)])

    if args.dry_run:
        print("Would run:")
        print("  " + " \\\n    ".join(cmd))
        print()
        print("Build args:")
        for k, v in build_args.items():
            print(f"  {k}={v}")
        return

    print(f"Building {tag}...")
    result = subprocess.run(cmd)
    if result.returncode != 0:
        sys.exit(f"docker build failed with exit code {result.returncode}")

    if args.push:
        print(f"Pushing {tag}...")
        result = subprocess.run(["docker", "push", tag])
        if result.returncode != 0:
            sys.exit(f"docker push failed with exit code {result.returncode}")

    print(f"Done: {tag}")


if __name__ == "__main__":
    main()
