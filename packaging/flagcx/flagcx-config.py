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

"""Join backends.yaml with `generate_matrix.py --runtime`.

  --merge <matrix.json>   joined CI matrix (one entry per enabled backend)
  --check                 drift + consistency gate; non-zero exit on failure
  --build-inputs <key>    KEY=value lines the build script sources
  --render-control <out>  render debian/control from control.in (values from DEB_*)
  --list                  one line per backend, ready or probe-pending
  --check-version-label <key>
                          print the published local version label

--channel {deb,wheel,builder} (default deb) picks the product: which rows are
enabled and which fields the joined entry carries. The joining and the drift
alarm are the same in all three.

Runs on the CI runner's own python3 (floor: 3.7 — the ascend runners have no
newer system python). No walrus, no `str.removeprefix`, PEP 585 annotations
only via `from __future__ import annotations`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REGISTRY = HERE / "backends.yaml"
MATRIX_SCRIPT = REPO / "scripts" / "generate_matrix.py"
BUILD_CONFIG = REPO / ".github" / "build-config.yml"

# The one resolver for configs.yaml `enabled: false`; scripts/ is not a package.
sys.path.insert(0, str(REPO / "scripts"))
from backend_enabled import frozen_backends  # noqa: E402
import run_flags as run_flags_mod  # noqa: E402

# Registry lists -> joined-entry strings (a build arg can only be a string).
LIST_FIELDS = ("apt", "vendor_libs", "vendor_lib_dirs", "assert")
REQUIRED_ENABLED = ("vendor", "make_flag", "arch", "glibc_floor", "deb")
# No glibc_floor/deb: a wheel claims neither a floor nor a control stanza.
REQUIRED_WHEEL_ENABLED = ("vendor", "make_flag", "arch")
# Toolchain-only image; `assert` is checked separately for every enabled row.
REQUIRED_BUILDER_ENABLED = ("vendor", "arch")
# _build_config.py rejects `flagos` for the du/metax adaptors.
VALID_WHEEL_TORCH_BACKENDS = ("vendor",)
VALID_ARCH = ("amd64", "arm64")
# Debian's package-name grammar (no uppercase, no underscore).
DEB_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]*$")

# Fields `--build-inputs` emits; names are prefixed per channel to avoid
# colliding with what the base image already exports.
BUILD_INPUT_FIELDS = (
    "name", "version", "base_image", "arch", "glibc_floor", "vendor", "codename",
    "make_flag", "make_env", "apt", "vendor_libs", "vendor_lib_dirs", "assert",
    "build_infra_version", "deb_package", "deb_provides", "deb_conflicts",
    "deb_replaces", "deb_conflicts_dev", "deb_replaces_dev",
)

# Wheel channel: `builder_image` replaces the matrix's `image_tag`; no control stanza.
WHEEL_BUILD_INPUT_FIELDS = (
    "name", "version", "builder_image", "arch", "python_version",
    "wheel_version_suffix", "wheel_local_version", "wheel_python_tag",
    "wheel_torch_backend", "wheel_adaptor", "wheel_make_env", "wheel_cuda_path",
    "wheel_assert",
    "bitcode_arch", "bitcode_adaptor_flag",
)

# The builder channel's own set. It builds an image rather than an artifact, and
# that image is self-contained on ubuntu:22.04 — it installs its own interpreter
# and torch, so it no longer reads the row's runtime image at all. `arch`,
# `vendor` and `version` are carried for the image tag and the labels; `make_env`
# and the bitcode pair are not inputs to the image at all — they are what the
# verification rebuilds the device bitcode with, which is the row's acceptance
# test. The wheel_* identity fields are absent because nothing here is published
# to an index.
BUILDER_BUILD_INPUT_FIELDS = (
    "name", "version", "builder_image", "builder_containerfile", "arch", "vendor",
    "builder_apt", "builder_extra_apt", "assert", "make_env",
    "builder_torch", "builder_torch_mlu", "builder_torch_mlu_ops",
    "builder_torch_musa", "builder_torch_gcu", "builder_torch_npu",
    "builder_cannshmem",
    "builder_torch_ptpu", "builder_torch_txda", "builder_txops",
    "builder_sdk_version", "builder_aten_version", "builder_eccl_version",
    "builder_neuware_version", "builder_pkg_versions", "builder_file_store",
    "builder_ops_product",
    "builder_toolkit_product", "triton_pkg",
    "builder_numpy", "builder_pandas", "builder_runtime_prereqs",
    "builder_python_version", "builder_flagos_pypi", "builder_extra_pypi",
    "builder_nccl_dev_deb", "builder_nccl_lib_deb",
    "builder_nccl_repo",
    "bitcode_arch", "bitcode_adaptor_flag",
)

# control.in placeholder -> the DEB_* variable that fills it verbatim.
CONTROL_VALUES = {
    "BACKEND": "DEB_NAME",
    "VENDOR": "DEB_VENDOR",
    "ARCH": "DEB_ARCH",
    "GLIBC_FLOOR": "DEB_GLIBC_FLOOR",
    "VENDOR_LIBS": "DEB_VENDOR_LIBS",
    "BUILD_IMAGE": "DEB_BASE_IMAGE",
    "BUILD_INFRA_VERSION": "DEB_BUILD_INFRA_VERSION",
}
# Optional relationship fields; an absent one drops its whole line (a blank
# line inside a stanza would end it).
CONTROL_LINES = {
    "PROVIDES": ("Provides", "deb_provides"),
    "CONFLICTS": ("Conflicts", "deb_conflicts"),
    "REPLACES": ("Replaces", "deb_replaces"),
    "CONFLICTS_DEV": ("Conflicts", "deb_conflicts_dev"),
    "REPLACES_DEV": ("Replaces", "deb_replaces_dev"),
}
# dpkg-buildpackage rejects an empty one of these.
CONTROL_REQUIRED = (
    "BACKEND", "VENDOR", "ARCH", "GLIBC_FLOOR", "VENDOR_LIBS",
    "BUILD_IMAGE", "BUILD_INFRA_VERSION",
)
PLACEHOLDER_RE = re.compile(r"@([A-Z0-9_]+)@")

# Ubuntu release -> glibc floor it implies (cross-checked against backends.yaml).
GLIBC_BY_UBUNTU = {"22.04": "2.35", "24.04": "2.39"}
UBUNTU_RE = re.compile(r"ubuntu[-:]?(\d{2}\.\d{2})", re.I)

# Ubuntu release -> apt suite (lowercase: apt treats it as a literal path).
CODENAME_BY_UBUNTU = {"22.04": "jammy", "24.04": "noble"}


def load_registry() -> dict:
    with REGISTRY.open() as fh:
        return yaml.safe_load(fh)


def load_matrix(path: Path | None) -> list[dict]:
    if path is None:
        proc = subprocess.run(
            [sys.executable, str(MATRIX_SCRIPT), "--runtime"],
            cwd=REPO, capture_output=True, text=True,
        )
        if proc.returncode != 0:
            sys.exit(f"generate_matrix.py --runtime failed:\n{proc.stderr}")
        # Surface stderr notes (--check must not call these drift).
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        doc = json.loads(proc.stdout)
    else:
        with path.open() as fh:
            doc = json.load(fh)
    return doc["include"]


def base_image_ubuntu(key: str) -> str | None:
    """Ubuntu release base/<key> is built on, or None if ambiguous.

    Only FROM lines count: comments name other releases on purpose.
    """
    containerfile = REPO / "base" / key
    if not containerfile.is_file():
        return None
    releases = {
        release
        for line in containerfile.read_text().splitlines()
        if line.upper().startswith("FROM")
        for release in UBUNTU_RE.findall(line)
    }
    if len(releases) != 1:
        return None
    return releases.pop()


def base_image_glibc(key: str) -> str | None:
    release = base_image_ubuntu(key)
    return GLIBC_BY_UBUNTU.get(release) if release else None


def base_image_codename(key: str) -> str | None:
    release = base_image_ubuntu(key)
    return CODENAME_BY_UBUNTU.get(release) if release else None


def deb_name(key: str) -> str:
    return f"libflagcx-{key}"


def load_build_config() -> dict:
    if not BUILD_CONFIG.is_file():
        return {}
    with BUILD_CONFIG.open() as fh:
        return yaml.safe_load(fh) or {}


def registry_prefix(name: str) -> str | None:
    """One of build-config.yml's image prefixes, or None."""
    prefixes = (load_build_config().get("registry") or {}).get("prefixes") or {}
    return prefixes.get(name) or None


def run_flags(key: str) -> str:
    """Device flags from build-config.yml, keyed on the build-infra vendor.

    Vendor names differ from FlagCX adaptors (iluvatar_corex, musa, tsm).
    """
    vendor = key.split("-", 1)[0]
    flags = " ".join(run_flags_mod.docker_flags(
        vendor, load_build_config().get("run") or {}, require_entry=True))
    # Some vendor toolkits already carry it, and naming it twice makes docker
    # abort with "network host is specified multiple times".
    if " --network " not in f" {flags} ":
        flags = f"{flags} --network host".strip()
    return flags


def builder_image(key: str, image_tag: str, version: str) -> str:
    """Builder image ref for this row, or "" if it cannot be named.

    Host comes from the row's own image_tag, so a registry move needs no edit.
    """
    host = image_tag.split("/", 1)[0] if "/" in image_tag else ""
    prefix = registry_prefix("builder")
    if not host or not prefix:
        return ""
    return f"{host}/{prefix}/flagcx-builder-{key}:{version}"


def load_configs() -> dict:
    """configs.yaml, read only for `runtime_prereqs` (not in matrix rows).
    """
    with (REPO / "configs.yaml").open() as fh:
        return yaml.safe_load(fh) or {}


def _deps_pin(deps: str, name: str) -> str:
    """The `<name>==<version>` pin out of a space-separated `deps` list, or "".

    Uses `startswith(name + "==")` because torchaudio/torchvision also start with "torch".
    """
    for token in (deps or "").split():
        if token.startswith(name + "=="):
            return token
    return ""


def torch_pin(deps: str) -> str:
    return _deps_pin(deps, "torch")


def numpy_pin(deps: str) -> str:
    return _deps_pin(deps, "numpy")


def sdk_apt_and_nccl(apt: list[str]) -> tuple[list[str], tuple[str, str]]:
    """Split apt list into (SDK packages, the two NCCL .deb names)."""
    sdk = [p for p in apt if not p.startswith("libnccl")]
    dev_pin = next((p for p in apt if p.startswith("libnccl-dev=")), "")
    if not dev_pin:
        return sdk, ("", "")
    version = dev_pin.split("=", 1)[1]
    return sdk, (f"libnccl-dev_{version}_amd64.deb", f"libnccl2_{version}_amd64.deb")


def version_label(key: str) -> str:
    """The local version label from the backend key (after the first "-")."""
    return key.split("-", 1)[1] if "-" in key else key


def label_problem(key: str) -> str | None:
    """Why a backend's local label cannot be published, or None if it can.

    Parses through `packaging` (not a hand-written grammar) because normalisation is its rule.
    """
    published = wheel_label(key)
    try:
        label_round_trip(published)
    except ImportError:
        # Only the wheel channel has a set-matrix step that installs `packaging`;
        # the deb channel has never needed it and does not get it here.
        return "python3-packaging is not installed, so the label cannot be checked"
    except ValueError as exc:
        return f"label {published!r} is not a legal version local part: {exc}"
    return None


def label_round_trip(label: str) -> str:
    """The label as PEP 440 reads it back (`dtk26.04` -> `dtk26.4`)."""
    from packaging.version import Version

    return str(Version("0+" + label))[2:]


# PEP 440 strips the leading zero of `dtk26.04` (-> `dtk26.4`); spelled out
# per row because no general rule covers future suffixes.
DTK_PUBLISHED_LABELS = {
    "hygon-dtk26.04": "dtk2604",
    "hygon-dtk26.10": "dtk2610",
}


def wheel_label(key: str) -> str:
    """The label as actually published: the matrix suffix, normalised by PEP 440.

    Falls back to the raw suffix when `packaging` is missing.
    """
    if key in DTK_PUBLISHED_LABELS:
        return DTK_PUBLISHED_LABELS[key]
    label = version_label(key)
    try:
        return label_round_trip(label)
    except (ImportError, ValueError):
        return label


def legacy_name(vendor: str) -> str:
    """Pre-rename package name: adaptor family name sanitized for Debian grammar.

    `vendor` keeps its underscore (iluvatar_corex) for the makefiles; only the
    package name gets sanitized.
    """
    return "libflagcx-" + vendor.replace("_", "-")


def relationship_fields(key: str, spec: dict, registry: dict) -> dict[str, str]:
    """Control relationship fields derived for one backend.

    Shared by --merge and --check so the gate validates the exact strings the build emits.
    """
    # Not every variant of a vendor is the vendor's package. Only the one marked
    # default_for_vendor answers to the unqualified name, and only it may absorb
    # the legacy package of that name — which is why Provides and Replaces are
    # gated on the same flag.
    legacy = legacy_name(spec["vendor"])
    if (spec.get("deb") or {}).get("default_for_vendor"):
        provides = legacy
        replaces = f"{legacy} (<< ${{binary:Version}})"
        replaces_dev = f"{legacy}-dev (<< ${{binary:Version}})"
    else:
        provides = replaces = replaces_dev = ""
    # Every enabled backend of an architecture installs the same soname and the
    # same headers, so dpkg has to be told they cannot coexist rather than left
    # to fail on "trying to overwrite" at install time.
    siblings = [
        other
        for other, other_spec in registry.items()
        if other != key
        and (other_spec.get("deb") or {}).get("enabled")
        and other_spec["arch"] == spec["arch"]
    ]
    return {
        "deb_provides": provides,
        "deb_replaces": replaces,
        "deb_replaces_dev": replaces_dev,
        "deb_conflicts": ", ".join(deb_name(other) for other in siblings),
        "deb_conflicts_dev": ", ".join(
            f"{deb_name(other)}-dev" for other in siblings
        ),
    }


def build_input_var(field: str, channel: str = "deb") -> str:
    """Registry field name -> the variable `--build-inputs` emits.

    Channel name is the prefix (`deb_package` -> DEB_PACKAGE). A field already
    carrying it is absorbed rather than doubled. Not `removeprefix`: python 3.7 floor.
    """
    # Not `field.removeprefix(...)`: the runners' python3 is the floor this
    # script has to meet (see the module docstring), and that method is 3.9.
    own = channel + "_"
    stem = field[len(own):] if field.startswith(own) else field
    return channel.upper() + "_" + stem.upper()


def merge(registry: dict, matrix: list[dict], channel: str = "deb") -> list[dict]:
    deb = channel == "deb"
    wheel = channel == "wheel"
    builder = channel == "builder"
    joined = []
    # Iterate the matrix, not the registry: an enabled backend absent from it has no base image.
    for row in matrix:
        key = row["name"]
        spec = registry.get(key)
        if not spec or not (spec.get(channel) or {}).get("enabled"):
            continue
        entry = dict(row)
        for field in LIST_FIELDS:
            entry[field] = " ".join(spec.get(field) or [])
        entry["make_env"] = " ".join(
            f"{k}={v}" for k, v in sorted((spec.get("make_env") or {}).items())
        )
        # Adaptor flag; not required of a builder row (nothing reads it there).
        entry["make_flag"] = spec.get("make_flag", "")
        entry["vendor"] = spec["vendor"]
        entry["arch"] = spec["arch"]
        entry["glibc_floor"] = str(spec.get("glibc_floor", ""))
        # Base image's release, for the verify job's floor assertion.
        entry["ubuntu"] = base_image_ubuntu(key) or ""
        # The suite the repository for that release is read back under.
        entry["codename"] = base_image_codename(key) or ""
        # Stack release version, read off the matrix so backends.yaml cannot go stale.
        entry["build_infra_version"] = entry.get("version", "")
        if wheel:
            # Both are the published spelling (see wheel_label), not the matrix suffix.
            label = wheel_label(key)
            entry["wheel_version_suffix"] = label
            entry["wheel_local_version"] = label
            entry["wheel_python_tag"] = "cp3" + entry["python_version"].split(".", 1)[1]
            entry["wheel_torch_backend"] = (spec.get("wheel") or {}).get(
                "torch_backend", "vendor"
            )
            # Adaptor family, not index vendor — _build_config.py keys off this.
            entry["wheel_adaptor"] = spec["vendor"]
            # Whole block, not merged per key: DEVICE_HOME and CCL_HOME name one layout.
            entry["wheel_make_env"] = " ".join(
                f"{k}={v}"
                for k, v in sorted(
                    ((spec.get("wheel") or {}).get("make_env")
                     or spec.get("make_env") or {}).items()
                )
            )
            # Surfaced as CUDA_PATH (what the build reads); per-row overrides exist.
            entry["wheel_cuda_path"] = (
                (spec.get("wheel") or {}).get("cuda_path")
                or ((spec.get("wheel") or {}).get("make_env") or {}).get("DEVICE_HOME")
                or (spec.get("make_env") or {}).get("DEVICE_HOME", "")
            )
            entry["wheel_assert"] = " ".join(spec.get("assert") or [])
            # The row's device bitcode, empty on the rows that carry none —
            # the same pair the builder channel states, read here to compile it.
            entry["bitcode_arch"] = spec.get("bitcode_arch", "")
            entry["bitcode_adaptor_flag"] = spec.get("bitcode_adaptor_flag", "")
            # Compile and verify both run in the builder (or the runtime image
            # if no builder); image_tag is replaced to avoid ambiguity.
            row_tag = entry.pop("image_tag", "")
            entry["builder_image"] = (
                builder_image(key, row_tag, entry["version"])
                if (spec.get("builder") or {}).get("enabled")
                else row_tag
            )
        elif deb:
            entry["deb_package"] = deb_name(key)
            entry.update(relationship_fields(key, spec, registry))
        else:
            # Build-time-only packages, kept apart from the SDK's `apt` list.
            entry["builder_extra_apt"] = " ".join(
                (spec.get("builder") or {}).get("extra_apt") or []
            )
            # Metax/enflame: SDK tarball version differs from the key; stated, not derived.
            entry["builder_sdk_version"] = (spec.get("builder") or {}).get(
                "sdk_version"
            ) or ""
            # topsaten version is independent of the SDK version; enflame rows state it.
            entry["builder_aten_version"] = (spec.get("builder") or {}).get(
                "aten_version"
            ) or ""
            # ECCL on its own cadence; mismatched pair dlopens-fails, not build-fails.
            entry["builder_eccl_version"] = (spec.get("builder") or {}).get(
                "eccl_version"
            ) or ""
            # Cambricon: per-SDK-line package set and filestore root.
            entry["builder_neuware_version"] = (spec.get("builder") or {}).get(
                "neuware_version"
            ) or ""
            entry["builder_pkg_versions"] = (spec.get("builder") or {}).get(
                "pkg_versions"
            ) or ""
            entry["builder_file_store"] = (spec.get("builder") or {}).get(
                "file_store"
            ) or ""
            # Ascend ops package is chip-specific (910b vs A3); stated, not derived.
            entry["builder_ops_product"] = (spec.get("builder") or {}).get(
                "ops_product"
            ) or ""
            # CANN renamed the toolkit bundle across 9.x; per-row token.
            entry["builder_toolkit_product"] = (spec.get("builder") or {}).get(
                "toolkit_product"
            ) or ""
            # Device bitcode pair: not an image dependency; stated for verify/build.
            entry["bitcode_arch"] = spec.get("bitcode_arch", "")
            entry["bitcode_adaptor_flag"] = spec.get("bitcode_adaptor_flag", "")
            entry["builder_image"] = builder_image(
                key, entry["image_tag"], entry["version"]
            )
            # Which recipe file serves which row; stated, not derived from key.
            entry["builder_containerfile"] = (
                (spec.get("builder") or {}).get("containerfile") or ""
            )
            # Self-contained builder installs its own interpreter and torch.
            configs = load_configs()
            entry["builder_runtime_prereqs"] = " ".join(
                configs.get("runtime_prereqs") or []
            )
            entry["builder_torch"] = torch_pin(entry["deps"])
            # Vendor-torch bridge pins; the import proves the SDK floor.
            entry["builder_torch_mlu"] = _deps_pin(entry["deps"], "torch-mlu")
            entry["builder_torch_mlu_ops"] = _deps_pin(
                entry["deps"], "torch-mlu-ops"
            )
            # torch_musa: underscore in deps, normalised dash in metadata.
            entry["builder_torch_musa"] = _deps_pin(entry["deps"], "torch_musa")
            entry["builder_torch_gcu"] = _deps_pin(entry["deps"], "torch-gcu")
            # torch_npu dlopens CANN libs; the SDK-floor proof `import torch` is not.
            entry["builder_torch_npu"] = _deps_pin(entry["deps"], "torch-npu")
            entry["builder_cannshmem"] = _deps_pin(entry["deps"], "cann-shmem")
            # torch-ptpu probes the device in its constructor; the builder's
            # probe dlopens SDK sonames instead (no device in a build RUN).
            entry["builder_torch_ptpu"] = _deps_pin(entry["deps"], "torch-ptpu")
            # torch_txda also probes the device; builder probes txops instead.
            entry["builder_torch_txda"] = _deps_pin(entry["deps"], "torch_txda")
            entry["builder_txops"] = _deps_pin(entry["deps"], "txops")
            entry["builder_numpy"] = numpy_pin(entry["deps"])
            # torch_mlu imports pandas at autoload; the builder installs it.
            entry["builder_pandas"] = _deps_pin(entry["deps"], "pandas")
            entry["builder_python_version"] = entry["python_version"]
            # Re-exported under the builder prefix from the matrix row.
            entry["builder_flagos_pypi"] = entry.get("flagos_pypi", "")
            entry["builder_extra_pypi"] = entry.get("extra_pypi", "")
            # NCCL .debs extracted (not apt) because the 22.04 image cannot satisfy the 2404 pin.
            sdk, nccl_debs = sdk_apt_and_nccl(spec.get("apt") or [])
            entry["builder_apt"] = " ".join(sdk)
            entry["builder_nccl_dev_deb"], entry["builder_nccl_lib_deb"] = nccl_debs
            # Header-only pin: drop the lib half to avoid two libnccl.so.2 copies.
            if "libnccl2=" not in " ".join(spec.get("apt") or []):
                entry["builder_nccl_lib_deb"] = ""
            # 2404 NCCL links GLIBC_2.38 (this 22.04 image cannot); rows may override.
            entry["builder_nccl_repo"] = (
                spec.get("builder", {}).get("nccl_repo")
                or "https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64"
            )
        joined.append(entry)
    return joined


def check(registry: dict, matrix: list[dict], channel: str = "deb") -> list[str]:
    deb = channel == "deb"
    wheel = channel == "wheel"
    builder = channel == "builder"
    required = {
        "deb": REQUIRED_ENABLED,
        "wheel": REQUIRED_WHEEL_ENABLED,
        "builder": REQUIRED_BUILDER_ENABLED,
    }[channel]
    problems: list[str] = []
    matrix_keys = {entry["name"] for entry in matrix}
    # Frozen backends are absent from the matrix on purpose, not drift.
    frozen = set(frozen_backends(load_configs()))

    for key in sorted(set(registry) - matrix_keys - frozen):
        if (registry[key].get(channel) or {}).get("enabled"):
            problems.append(
                f"{key}: enabled in backends.yaml but not in the runtime matrix "
                f"— no base image to build in"
            )

    # An unfilled placeholder lands in debian/control verbatim; catch it here.
    for placeholder in sorted(
        template_placeholders() - set(CONTROL_VALUES) - set(CONTROL_LINES)
    ):
        problems.append(
            f"control.in has @{placeholder}@ but no value is defined for it"
        )

    defaults: dict[str, list[str]] = {}
    flags: dict[str, dict[str, str]] = {}
    for key, spec in registry.items():
        chan = spec.get(channel) or {}
        enabled = bool(chan.get("enabled"))
        where = f"{key}: "

        missing = [f for f in required if f not in spec]
        if missing:
            problems.append(where + f"missing field(s) {', '.join(missing)}")
            continue
        if wheel:
            # pip has no Provides:; the field belongs to the deb block only.
            if "default_for_vendor" in chan:
                problems.append(
                    where + "wheel.default_for_vendor has no meaning (pip has "
                    "no Provides:) — it belongs to the deb block"
                )
        elif deb:
            if not isinstance(chan.get("default_for_vendor"), bool):
                problems.append(where + "deb.default_for_vendor must be a boolean")
        elif "default_for_vendor" in chan:
            # A published image answers to no apt name; belongs to deb only.
            problems.append(
                where + "builder.default_for_vendor has no meaning (an image is "
                "not installed by name) — it belongs to the deb block"
            )
        if spec["arch"] not in VALID_ARCH:
            problems.append(where + f"arch {spec['arch']!r} not in {VALID_ARCH}")

        # Only cross-check against a base that names a release; non-ubuntu bases
        # keep the human-verified value.
        implied = base_image_glibc(key) if "glibc_floor" in spec else None
        if implied is not None and str(spec["glibc_floor"]) != implied:
            problems.append(
                where + f"glibc_floor {spec['glibc_floor']} disagrees with the "
                f"base image's Ubuntu release (implies {implied})"
            )

        if not enabled:
            continue
        if not spec.get("assert"):
            problems.append(
                where + "assert is empty — the build would fail silently "
                "rather than at the assert gate"
            )
        # One of (bitcode pair, vendor recipe) must hold: the verification is the row's proof.
        if builder:
            has_bitcode = bool(spec.get("bitcode_arch") and spec.get("bitcode_adaptor_flag"))
            has_vendor_recipe = bool((spec.get("builder") or {}).get("containerfile"))
            if not (has_bitcode or has_vendor_recipe):
                problems.append(
                    where + "no bitcode_arch/bitcode_adaptor_flag and no "
                    "builder.containerfile — nothing states whether this row is "
                    "verified by its device bitcode or by the torch/SDK import"
                )
        # One without the other compiles .bc at the Makefile's default;
        # iluvatar is the exception (its Makefile states its own flag).
        if (
            wheel
            and bool(spec.get("bitcode_arch")) != bool(spec.get("bitcode_adaptor_flag"))
            and spec["vendor"] != "iluvatar_corex"
        ):
            problems.append(
                where + "bitcode_arch and bitcode_adaptor_flag are stated one "
                "without the other"
            )
        # Bitcode rows need a builder: their runtime image has no clang.
        if wheel and spec.get("bitcode_arch") and not (
            (spec.get("builder") or {}).get("enabled")
        ):
            problems.append(
                where + "states bitcode_arch but publishes no builder image — "
                "the wheel build would run in the runtime image, which carries "
                "no clang"
            )
        # Only the deb channel derives package relationships, so only it has
        # anything to collect below.
        if not deb:
            continue
        if chan.get("default_for_vendor"):
            defaults.setdefault(spec["vendor"], []).append(key)
        flags.setdefault(spec["vendor"], {})[key] = spec["make_flag"]

    # Derived fields: validate against Debian's package-name grammar.
    if deb:
        for entry in merge(registry, matrix, channel):
            key = entry["name"]
            for field in ("deb_package", "deb_provides", "deb_replaces",
                          "deb_replaces_dev", "deb_conflicts", "deb_conflicts_dev"):
                for clause in (entry.get(field) or "").split(","):
                    # One relationship, not three tokens.
                    name = clause.split("(")[0].strip()
                    if name and not DEB_NAME_RE.match(name):
                        problems.append(
                            f"{key}: {field} carries {name!r}, which is not a legal "
                            f"Debian package name"
                        )

    if wheel:
        # One identity per row; pip's `==` ignores the local part.
        identities: dict[tuple[str, str, str], list[str]] = {}
        for entry in merge(registry, matrix, channel):
            key = entry["name"]
            problem = label_problem(key)
            if problem:
                problems.append(f"{key}: {problem}")
            identities.setdefault(
                (
                    entry["wheel_local_version"],
                    entry["wheel_python_tag"],
                    entry["wheel_torch_backend"],
                ),
                [],
            ).append(entry["name"])
        for identity, keys in sorted(identities.items()):
            if len(keys) > 1:
                problems.append(
                    f"wheel {identity[0]} ({identity[1]}, {identity[2]}): "
                    f"{len(keys)} backends share it ({', '.join(keys)}) — "
                    f"one pin, two artifacts"
                )

    if builder:
        # Derived ref: a row missing either source pushes to the wrong name.
        for entry in merge(registry, matrix, channel):
            if not entry.get("builder_image"):
                problems.append(
                    f"{entry['name']}: the builder image has no ref — the matrix "
                    f"entry carries no registry host in image_tag, or "
                    f"build-config.yml states no registry.prefixes.builder"
                )

    if wheel:
        # Both build and verify run in this image.
        for entry in merge(registry, matrix, channel):
            if not entry.get("builder_image"):
                problems.append(
                    f"{entry['name']}: no `builder_image` — the matrix entry "
                    f"carries no registry host to derive one from"
                )

    for vendor, keys in sorted(defaults.items()):
        if len(keys) > 1:
            problems.append(
                f"vendor {vendor}: {len(keys)} variants claim "
                f"default_for_vendor ({', '.join(keys)}) — Provides: "
                f"libflagcx-{vendor} would have two providers"
            )
    # Only the deb channel has Provides:.
    if deb:
        enabled_vendors = {
            spec["vendor"]
            for spec in registry.values()
            if (spec.get("deb") or {}).get("enabled")
        }
        for vendor in sorted(enabled_vendors - set(defaults)):
            print(
                f"note: vendor {vendor} has no default_for_vendor variant, so no "
                f"package Provides: libflagcx-{vendor}",
                file=sys.stderr,
            )
    for vendor, per_key in sorted(flags.items()):
        if len(set(per_key.values())) > 1:
            problems.append(
                f"vendor {vendor}: make_flag differs across its backends "
                f"({per_key}) — one adaptor, one flag"
            )
    return problems


def template_placeholders() -> set[str]:
    return set(PLACEHOLDER_RE.findall((HERE / "debian" / "control.in").read_text()))


def render_control(out: Path) -> int:
    """Fill debian/control from control.in, values taken from the environment.

    Reads the environment (not recomputed) so what the container builds is
    exactly what `--build-inputs` printed — no second code path.
    """
    template = (HERE / "debian" / "control.in").read_text()
    problems: list[str] = []

    def value_for(key: str) -> str:
        if key in CONTROL_LINES:
            field, source = CONTROL_LINES[key]
            raw = os.environ.get(build_input_var(source), "").strip()
            return f"{field}: {' '.join(raw.split())}" if raw else ""
        if key not in CONTROL_VALUES:
            problems.append(
                f"control.in has @{key}@ but no value is defined for it"
            )
            return ""
        raw = os.environ.get(CONTROL_VALUES[key], "").strip()
        if not raw:
            if key in CONTROL_REQUIRED:
                problems.append(
                    f"@{key}@ is empty — {CONTROL_VALUES[key]} is unset or blank"
                )
            return ""
        return raw

    rendered: list[str] = []
    for line in template.splitlines():
        stripped = line.strip()
        # Optional field alone on its line; absent, the line goes.
        if stripped and PLACEHOLDER_RE.fullmatch(stripped):
            filled = value_for(stripped[1:-1])
            if filled:
                rendered.append(filled)
            continue
        rendered.append(PLACEHOLDER_RE.sub(lambda m: value_for(m.group(1)), line))

    text = "\n".join(rendered) + "\n"
    left = sorted(set(PLACEHOLDER_RE.findall(text)))
    if left:
        problems.append("unsubstituted placeholder(s): " + ", ".join(left))

    for problem in dict.fromkeys(problems):
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    out.write_text(text)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--merge", metavar="MATRIX_JSON", type=Path)
    g.add_argument("--check", action="store_true")
    g.add_argument("--build-inputs", metavar="KEY")
    g.add_argument("--check-version-label", metavar="KEY")
    g.add_argument("--run-flags", metavar="KEY")
    g.add_argument("--render-control", metavar="OUT", type=Path)
    g.add_argument("--list", action="store_true")
    ap.add_argument(
        "--channel",
        choices=("deb", "wheel", "builder"),
        default="deb",
        help="which product to describe; the row set and the derived fields "
             "differ, the join and the drift alarm do not (default: deb)",
    )
    args = ap.parse_args()

    if args.run_flags:
        print(run_flags(args.run_flags))
        return 0

    registry = load_registry()

    if args.render_control:
        return render_control(args.render_control)

    if args.list:
        for key, spec in registry.items():
            chan = spec.get(args.channel) or {}
            state = "ready" if chan.get("enabled") else "probe"
            default = " (default)" if chan.get("default_for_vendor") else ""
            print(f"{state:5}  {key}{default}")
        return 0

    if args.check:
        problems = check(registry, load_matrix(None), args.channel)
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        if problems:
            return 1
        enabled = sum(
            1
            for s in registry.values()
            if (s.get(args.channel) or {}).get("enabled")
        )
        pending = len(registry) - enabled
        if args.channel == "deb":

            print(f"ok: {enabled} enabled, {pending} probe-pending")
        else:
            print(f"ok: {enabled} {args.channel}-enabled, {pending} off this channel")
        return 0

    if args.check_version_label:
        key = args.check_version_label
        if key not in registry:
            print(f"error: {key}: not in backends.yaml", file=sys.stderr)
            return 2
        problem = label_problem(key)
        if problem:
            print(f"error: {key}: {problem}", file=sys.stderr)
            return 1
        suffix = version_label(key)
        published = wheel_label(key)

        if published != suffix:
            cause = (
                "the published label is spelled out on purpose "
                "(see DTK_PUBLISHED_LABELS)"
                if key in DTK_PUBLISHED_LABELS
                else "PEP 440 normalises the local part"
            )
            print(
                f"note: {key}: suffix {suffix} is published as {published} — "
                f"{cause}, so pins must say {published}"
            )
        print(f"ok: {key}: label {published}")
        return 0

    if args.build_inputs:
        entries = {
            e["name"]: e
            for e in merge(registry, load_matrix(None), args.channel)
        }
        if args.build_inputs not in entries:
            sys.exit(
                f"{args.build_inputs}: not an enabled backend "
                f"(see --list)"
            )
        entry = entries[args.build_inputs]
        fields = {
            "deb": BUILD_INPUT_FIELDS,
            "wheel": WHEEL_BUILD_INPUT_FIELDS,
            "builder": BUILDER_BUILD_INPUT_FIELDS,
        }[args.channel]

        for name in fields:
            print(
                f"{build_input_var(name, args.channel)}={shlex.quote(str(entry.get(name, '')))}"
            )
        return 0

    print(
        json.dumps(
            {
                "include": merge(
                    registry, load_matrix(args.merge), args.channel
                )
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
