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

"""
Repack a Python wheel by removing unwanted Requires-Dist entries from its
METADATA, recording every change in a .deps-manifest.yaml for traceability.

Usage:
    python repack.py /path/to/vllm-0.25.1-xxx.whl
    python repack.py --extra-index https://... vllm.whl

By default the script also recursively audits every retained dependency:
any dep whose own METADATA declares torch / triton / nvidia is repacked
as well (stripping those declarations) so that pip won't pull a
conflicting version over the vendor-provided one.  All output lands in
output/ — a single directory ready for upload to a vendor PyPI.

Pass --no-recurse to skip this and only repack the top-level wheel.

Design:
    - The top-level strip rules come from config.yaml (torch_chain,
      cuda_only, orphaned); a name not declared by this wheel cannot fire.
    - Indirect deps that declare torch/triton are discovered automatically
      by pip-resolving the repacked wheel's retained deps, downloading each,
      and inspecting its METADATA.  No manual "also_repack" list.
    - The wheel is stamped `+flagos` and every repacked dep is pinned to
      `==<version>+flagos` in the top-level Requires-Dist, so the set stays
      together on the vendor index that carries those local versions.
    - The default download index is https://mirrors.aliyun.com/pypi/simple/
"""

import argparse
import base64
import csv
import hashlib
import io
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import urllib.error
import urllib.parse
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import sys_tags
from packaging.utils import InvalidWheelFilename, parse_wheel_filename
from packaging.version import InvalidVersion, Version

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = SCRIPT_DIR / "config.yaml"
CACHE_DIR = SCRIPT_DIR / "cache"
OUTPUT_DIR = SCRIPT_DIR / "output"
VERSION_SUFFIX = ""


# ── helpers ────────────────────────────────────────────────────────────


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def ensure_dirs():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ── METADATA parsing ────────────────────────────────────────────────────


_REQUIRES_DIST_RE = re.compile(r"^Requires-Dist:\s*(.+)$", re.IGNORECASE)
_NAME_RE = re.compile(r"^([A-Za-z0-9_.-]+)")


def parse_requires_dist(metadata_text: str) -> list[dict]:
    """Return list of {raw, name, extra} for each Requires-Dist line."""
    results = []
    for line in metadata_text.splitlines():
        m = _REQUIRES_DIST_RE.match(line)
        if not m:
            continue
        raw = m.group(1).strip()
        name_match = _NAME_RE.match(raw)
        name = name_match.group(1) if name_match else raw
        # Detect extras marker e.g. humming-kernels[cu13]==0.1.10
        extra = None
        em = re.match(r"^[^[]+\[([^\]]+)\]", raw)
        if em:
            extra = em.group(1)
        results.append({"raw": raw, "name": name, "extra": extra})
    return results


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _strip_requires_dist_lines(metadata_text: str, names_to_remove: set[str]) -> str:
    """Remove lines whose package name (case-insensitive, normalised) is in the set."""
    keep: list[str] = []
    for line in metadata_text.splitlines():
        m = _REQUIRES_DIST_RE.match(line)
        if m:
            name = _NAME_RE.match(m.group(1).strip())
            if name and _normalize(name.group(1)) in names_to_remove:
                continue
        keep.append(line)
    return "\n".join(keep) + "\n"


_METADATA_VERSION_RE = re.compile(r"^Metadata-Version:\s*.+$", re.MULTILINE | re.IGNORECASE)
_LICENSE_EXPRESSION_RE = re.compile(r"^License-Expression:\s*.+$", re.MULTILINE | re.IGNORECASE)
_LICENSE_FILE_RE = re.compile(r"^License-File:\s*.+\n?", re.MULTILINE | re.IGNORECASE)
_DYNAMIC_RE = re.compile(r"^Dynamic:\s*.+\n?", re.MULTILINE | re.IGNORECASE)
_VERSION_LOCAL_RE = re.compile(r"^Version:\s*(.+?)\+.+$", re.MULTILINE | re.IGNORECASE)
_REQUIRES_PYTHON_RE = re.compile(r"^Requires-Python:\s*.+$\n?", re.MULTILINE | re.IGNORECASE)
_WHEEL_TAG_RE = re.compile(r"^Tag:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
_ROOT_IS_PURELIB_RE = re.compile(r"^Root-Is-Purelib:\s*.+$", re.MULTILINE | re.IGNORECASE)

# A wheel is pure when nothing in it is bound to one interpreter or one
# platform: no compiled extension, no .data/ tree (installed per-platform).
# The tag cannot be trusted to say this — see _honest_wheel_tag.
_NATIVE_SUFFIXES = (".so", ".pyd", ".dylib", ".dll")
PURE_TAG = "py3-none-any"


def _downgrade_metadata_version(text: str) -> str:
    """Rewrite Metadata-Version 2.4 → 2.2, converting 2.4-only fields.

    Core Metadata 2.4 (PEP 639) introduced License-Expression and License-File,
    and bumped the Dynamic list. Nexus rejects 2.4 wheels, so we downgrade to
    2.2 by rewriting the version line and converting license fields.
    """
    # Check if already 2.2 or earlier
    m = re.search(r"^Metadata-Version:\s*([\d.]+)", text, re.MULTILINE | re.IGNORECASE)
    if not m:
        return text
    ver = m.group(1)
    if float(ver) < 2.3:
        return text  # already 2.2 or older — nothing to do

    # Extract License-Expression value (we'll convert it to License:)
    license_text = None
    mle = re.search(r"^License-Expression:\s*(.+)$", text, re.MULTILINE | re.IGNORECASE)
    if mle:
        license_text = mle.group(1).strip()

    # 1. Rewrite Metadata-Version
    text = _METADATA_VERSION_RE.sub("Metadata-Version: 2.2", text)

    # 2. Replace License-Expression with License (2.2 format)
    if license_text:
        text = _LICENSE_EXPRESSION_RE.sub(f"License: {license_text}", text)

    # 3. Remove License-File (not supported in 2.2)
    text = _LICENSE_FILE_RE.sub("", text)

    # 4. Remove Dynamic fields (2.2 Dynamic list is incomplete for 2.4-made wheels)
    text = _DYNAMIC_RE.sub("", text)

    # 5. Collapse multiple blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text


def _drop_requires_python(text: str) -> str:
    """Remove the Requires-Python line.

    The declared floor is upstream's packaging/QA pin, not a runtime
    dependency — 0.32.0's >=3.11 only reflects five names moving from
    typing_extensions to typing. pip enforces the line at install, so leaving
    it in refuses interpreters the wheel does run on; the real floor is what
    the on-node verification says.
    """
    return _REQUIRES_PYTHON_RE.sub("", text)


def _strip_local_version(text: str) -> str:
    """Strip local version suffix (+xxx) from the Version: line in METADATA.

    e.g. 'Version: 0.20.2+empty' → 'Version: 0.20.2'
    """
    return _VERSION_LOCAL_RE.sub(r"Version: \1", text)


def _add_version_suffix(text: str, suffix: str) -> str:
    """Add local version suffix (+suffix) to the Version: line in METADATA.

    e.g. 'Version: 0.20.2' -> 'Version: 0.20.2+flagos'
    """
    # Match the Version line and extract just the version number
    match = re.search(r'^Version:\s*([^\s+]+)', text, re.MULTILINE | re.IGNORECASE)
    if match:
        version = match.group(1).strip()
        # Remove any existing suffix first
        version = re.sub(r'\+.*$', '', version)
        new_version = f"{version}+{suffix}"
        # Replace the entire Version line
        text = re.sub(r'^(Version:\s*)[^\s+]+', rf'\g<1>{new_version}', text,
                      flags=re.MULTILINE | re.IGNORECASE, count=1)
    return text


def _read_wheel_file(whl_path: Path, dist_info_dir: str) -> str:
    """Read the WHEEL file from a wheel's .dist-info directory."""
    with zipfile.ZipFile(whl_path) as z:
        return z.read(f"{dist_info_dir}/WHEEL").decode("utf-8")


def _get_wheel_tag(wheel_text: str) -> str:
    """Extract the Tag value from a WHEEL file."""
    m = _WHEEL_TAG_RE.search(wheel_text)
    return m.group(1).strip() if m else PURE_TAG


def _rewrite_wheel_tag(wheel_text: str, new_tag: str) -> str:
    """Replace the Tag line in a WHEEL file."""
    return _WHEEL_TAG_RE.sub(f"Tag: {new_tag}", wheel_text)


def _honest_wheel_tag(whl_path: Path, wheel_text: str,
                      python_tag: str | None = None) -> tuple[str, str]:
    """Return (wheel_text, tag) with the tag this wheel's contents justify.

    setuptools-rust stamps the *build* interpreter's tag as soon as a Rust
    extension is declared, compiled or not: vllm's empty build comes out with
    no `.so`, no `.data/`, and `Tag: cp312-cp312-linux_x86_64`. That tag
    refuses interpreters the wheel's own Requires-Python admits. So the tag is
    read off the members, never inherited.

    python_tag: a pure wheel normally folds to `py3-none-any`, which installs
    on every interpreter. When the build consumed a source patch that makes
    the tree interpreter-specific (the py3.10 typing backport), pass the
    building interpreter's tag — the wheel then folds to `cp310-none-any` and
    a py3.12 backend cannot resolve it. `none` stays: there is no compiled
    extension, so claiming an ABI (`cp310-cp310-any`) would be false.
    """
    with zipfile.ZipFile(whl_path) as z:
        names = z.namelist()
    if any(n.endswith(_NATIVE_SUFFIXES) for n in names) or any(".data/" in n for n in names):
        return wheel_text, _get_wheel_tag(wheel_text)
    pure = PURE_TAG if python_tag is None else f"{python_tag}-none-any"
    if _get_wheel_tag(wheel_text) == pure:
        return wheel_text, pure
    print(f"    fold tag to {pure}: no compiled member and no .data/ in the wheel")
    folded = _rewrite_wheel_tag(wheel_text, pure)
    folded = _ROOT_IS_PURELIB_RE.sub("Root-Is-Purelib: true", folded)
    return folded, pure


def _parse_requires_dist_body(body: str) -> tuple[str, str, str] | None:
    """Parse a Requires-Dist body (without the 'Requires-Dist:' prefix) into
    (name, extras, marker).

    - name: bare package name (may contain `-` or `_`).
    - extras: extras string with brackets, e.g. '[cu13]', or '' if none.
    - marker: environment marker string including the leading ';', or '' if none.
    """
    if ";" in body:
        spec, marker = body.split(";", 1)
        marker = "; " + marker.lstrip()
    else:
        spec, marker = body, ""
    m = re.match(r"^([A-Za-z0-9_.-]+)(\[[^\]]+\])?", spec)
    if not m:
        return None
    return (m.group(1), m.group(2) or "", marker)


def _pin_requires_dist_line(line: str, dep_name: str, pinned_version: str) -> str | None:
    """Rewrite one Requires-Dist line to pin dep_name==<pinned_version>.

    Preserves extras and environment markers. Range specifiers (<,>,>=,<=)
    and exact pins (==X) are both collapsed into a single exact pin so pip
    cannot resolve a higher un-repacked version from a secondary index.
    Returns None if the line doesn't refer to dep_name.
    """
    if not line.startswith("Requires-Dist:"):
        return None
    body = line[len("Requires-Dist:"):].strip()
    parsed = _parse_requires_dist_body(body)
    if parsed is None:
        return None
    name, extras, marker = parsed
    if _normalize(name) != _normalize(dep_name):
        return None
    # Ensure exactly one +flagos suffix on the pinned version
    base = re.sub(r"\+.*$", "", pinned_version)
    return f"Requires-Dist: {name}{extras}=={base}+flagos{marker}"


def _pin_requires_dist(meta_text: str, dep_name: str, pinned_version: str) -> tuple[str, int]:
    """Pin every Requires-Dist line matching dep_name. Returns (new_text, count)."""
    out: list[str] = []
    count = 0
    for line in meta_text.splitlines():
        new_line = _pin_requires_dist_line(line, dep_name, pinned_version)
        if new_line is not None:
            out.append(new_line)
            count += 1
        else:
            out.append(line)
    result = "\n".join(out)
    if meta_text.endswith("\n"):
        result += "\n"
    return result, count


def _cap_requires_dist_line(line: str, caps: dict[str, str]) -> str | None:
    """Append an upper bound to one Requires-Dist line naming a capped package.

    Matches both plain and extra-gated (`; extra == …`) lines: a bare
    `Requires-Dist: scipy` resolves on every install, while an extra-gated one
    only when that extra is requested, and both need the bound. A line that
    already carries an upper bound (or an exact pin) is left alone so the cap
    stays idempotent and never contradicts a pin.
    """
    if not line.startswith("Requires-Dist:"):
        return None
    body = line[len("Requires-Dist:"):].strip()
    parsed = _parse_requires_dist_body(body)
    if parsed is None:
        return None
    name, extras, marker = parsed
    cap = caps.get(_normalize(name))
    if not cap:
        return None
    existing = body.split(";", 1)[0].strip()[len(name) + len(extras):].strip()
    try:
        current = SpecifierSet(existing)
        if any(s.operator in ("<", "<=", "==", "===") for s in current):
            return None
    except InvalidSpecifier:
        return None
    merged = SpecifierSet(f"{existing},{cap}" if existing else cap)
    return f"Requires-Dist: {name}{extras}{merged}{marker}"


def _cap_requires_dist(meta_text: str, caps: dict[str, str]) -> tuple[str, list[str]]:
    """Apply `cap_from_top_level` to every Requires-Dist naming a capped package.

    Returns (new_text, capped_lines). Must run after the version pins: an
    exact pin already settles the version, and a cap appended to a pinned
    line would be a second, contradicting bound (the cap helper skips those).
    """
    if not caps:
        return meta_text, []
    out: list[str] = []
    capped: list[str] = []
    for line in meta_text.splitlines():
        new_line = _cap_requires_dist_line(line, caps)
        if new_line is not None:
            capped.append(new_line[len("Requires-Dist:"):].strip())
            out.append(new_line)
        else:
            out.append(line)
    result = "\n".join(out)
    if meta_text.endswith("\n"):
        result += "\n"
    return result, capped


# ── classification ─────────────────────────────────────────────────────


def classify(rd: dict, config: dict):
    """Return one of: 'torch_chain', 'cuda_only', 'orphaned', 'keep'."""
    nn = _normalize(rd["name"])
    for item in config.get("remove_torch_chain", []):
        if _normalize(item) == nn:
            return "torch_chain"
    for item in config.get("remove_cuda_only", []):
        if _normalize(item) == nn:
            return "cuda_only"
    for item in config.get("remove_orphaned", []):
        if _normalize(item) == nn:
            return "orphaned"
    return "keep"


# ── wheel I/O ──────────────────────────────────────────────────────────


def read_wheel_metadata(whl_path: Path) -> tuple[str, str]:
    """Return (metadata_text, dist_info_dir_name)."""
    with zipfile.ZipFile(whl_path) as z:
        for name in z.namelist():
            if name.endswith(".dist-info/METADATA"):
                return z.read(name).decode("utf-8"), name.split("/")[0]
    raise ValueError(f"No .dist-info/METADATA found in {whl_path}")


def _record_digest(data: bytes) -> str:
    """RECORD's hash column: sha256, urlsafe base64, padding stripped."""
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _rewrite_record(record_text: str, members: set[str], renames: dict[str, str],
                    new_contents: dict[str, tuple[str, int]]) -> str:
    """Rewrite RECORD rows so the manifest describes the wheel being written.

    rename for the relocated .dist-info, rehash for the content this repack
    rewrote, drop for a row with no member behind it (an inconsistent input
    must not be re-inherited). pip recomputes RECORD on install, so this only
    matters to an unpacker or an integrity scan.

    Parsed as CSV, not split on commas: member paths may contain commas.
    """
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for row in csv.reader(io.StringIO(record_text)):
        if not row:
            continue
        path = renames.get(row[0], row[0])
        if path not in members:
            print(f"    drop stale RECORD row: {row[0]}")
            continue
        if path in new_contents:
            digest, size = new_contents[path]
            writer.writerow([path, digest, size])
        elif path.endswith("/RECORD"):
            # PEP 427: the RECORD row for itself carries neither hash nor size.
            writer.writerow([path, "", ""])
        else:
            writer.writerow([path] + list(row[1:]))
    return out.getvalue()


def _verify_wheel_integrity(whl_path: Path):
    """Fail if the written wheel disagrees with its own RECORD.

    Read back from the finished file, never from what the writer intended:
    the point is to catch a repack that rewrote members without carrying the
    manifest along.
    """
    with zipfile.ZipFile(whl_path) as z:
        names = {i.filename for i in z.infolist()}
        record = next((n for n in names if n.endswith(".dist-info/RECORD")), None)
        if record is None:
            raise RuntimeError(f"{whl_path.name}: no .dist-info/RECORD to check")
        problems = []
        for row in csv.reader(io.StringIO(z.read(record).decode("utf-8"))):
            if not row:
                continue
            path, digest = row[0], (row[1] if len(row) > 1 else "")
            if path == record:
                continue
            if path not in names:
                problems.append(f"listed but not in the archive: {path}")
                continue
            if not digest.startswith("sha256="):
                continue
            data = z.read(path)
            if digest != _record_digest(data) or (len(row) > 2 and row[2] != str(len(data))):
                problems.append(f"hash/size mismatch: {path}")
        if problems:
            raise RuntimeError(
                f"{whl_path.name}: RECORD does not describe the archive "
                f"({len(problems)} row(s)):\n  " + "\n  ".join(problems[:10])
            )


def rewrite_wheel(src: Path, dst: Path, metadata_text: str, dist_info_dir: str,
                  old_dist_info_dir=None, wheel_text=None):
    """Copy src → dst, replacing METADATA content. Handles src == dst safely.

    When old_dist_info_dir differs from dist_info_dir (e.g. stripping the +empty
    local version suffix from the directory name), files are transparently
    relocated.  When wheel_text is provided, the WHEEL file is also replaced.
    """
    if old_dist_info_dir is None:
        old_dist_info_dir = dist_info_dir
    if src.resolve() == dst.resolve():
        fd, tmpname = tempfile.mkstemp(dir=dst.parent, suffix=".tmp")
        os.close(fd)
        tmp = Path(tmpname)
        _rewrite_wheel_impl(src, tmp, metadata_text, dist_info_dir,
                           old_dist_info_dir, wheel_text)
        tmp.replace(dst)
    else:
        _rewrite_wheel_impl(src, dst, metadata_text, dist_info_dir,
                           old_dist_info_dir, wheel_text)
    _verify_wheel_integrity(dst)


def _rewrite_wheel_impl(src: Path, dst: Path, metadata_text: str,
                         dist_info_dir: str, old_dist_info_dir: str,
                         wheel_text=None):
    rename_dir = old_dist_info_dir != dist_info_dir

    # The bytes this repack writes, so RECORD can describe the resulting
    # archive rather than the one that went in.
    new_contents: dict[str, tuple[str, int]] = {}
    meta_bytes = metadata_text.encode("utf-8")
    new_contents[f"{dist_info_dir}/METADATA"] = (_record_digest(meta_bytes), len(meta_bytes))
    wheel_bytes = wheel_text.encode("utf-8") if wheel_text is not None else None
    if wheel_bytes is not None:
        new_contents[f"{dist_info_dir}/WHEEL"] = (_record_digest(wheel_bytes), len(wheel_bytes))

    with zipfile.ZipFile(src) as zin:
        renames: dict[str, str] = {}
        if rename_dir:
            for name in zin.namelist():
                if name.startswith(f"{old_dist_info_dir}/"):
                    renames[name] = f"{dist_info_dir}/{name[len(old_dist_info_dir) + 1:]}"
        # The archive being written: a RECORD row with no member behind it is
        # dropped rather than re-inherited.
        members = {renames.get(n, n) for n in zin.namelist()}

        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                old_path = item.filename
                if old_path in renames:
                    # ZipInfo() starts blank; carry the source entry's own
                    # attributes or the relocation silently changes how the
                    # member is stored.
                    moved = zipfile.ZipInfo(renames[old_path], item.date_time)
                    moved.compress_type = item.compress_type
                    moved.external_attr = item.external_attr
                    moved.create_system = item.create_system
                    item = moved
                if old_path == f"{old_dist_info_dir}/METADATA":
                    zout.writestr(item, meta_bytes)
                elif wheel_bytes is not None and old_path == f"{old_dist_info_dir}/WHEEL":
                    zout.writestr(item, wheel_bytes)
                elif old_path == f"{old_dist_info_dir}/RECORD":
                    zout.writestr(item, _rewrite_record(
                        zin.read(old_path).decode("utf-8"), members, renames,
                        new_contents))
                else:
                    zout.writestr(item, zin.read(old_path))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def wheel_name_to_filename(name: str, version: str, tag: str = "py3-none-any") -> str:
    """Convert package name + version to a wheel filename.
    When repacking an empty-build wheel, pass the platform tag to avoid
    pip preferring the upstream wheel over the repacked one."""
    safe_name = re.sub(r"[-_.]+", "_", name)
    return f"{safe_name}-{version}-{tag}.whl"


# ── dependency download helpers ─────────────────────────────────────────



def _is_valid_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return len(z.namelist()) > 0 and z.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


# Cache of the interpreter's own tags so compatibility is computed once per
# run, not once per candidate wheel.
_SYS_TAGS = frozenset(sys_tags())


def _resolve_pip_version(name: str, version_spec: str, extra_indexes: list[str]) -> str | None:
    """Resolve a version specifier to an exact version by fetching the
    index's PEP 503 simple page and picking the highest compatible wheel
    file.  This replaces the JSON API (Aliyun's mirror 404s it) and per-version
    `pip index versions` (a subprocess per dep, minutes each), so it is both
    correct and fast.
    """
    indexes = ([ei.rstrip("/") + "/" for ei in extra_indexes]
               + ["https://mirrors.aliyun.com/pypi/simple/"])

    try:
        spec_set = SpecifierSet(version_spec) if version_spec else None
    except InvalidSpecifier:
        spec_set = None

    pypi_name = _normalize(name)
    for base_url in indexes:
        candidates: list[Version] = []
        try:
            url = f"{base_url}{pypi_name}/"
            req = urllib.request.Request(url, headers={"Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                html = resp.read().decode("utf-8", "replace")
        except Exception:
            continue

        # PEP 503 pages list files as `<a href="...#sha256=...">file.whl</a>`,
        # possibly with attributes (data-requires-python) between href and `>`.
        for href, fn in re.findall(r'href="([^"]+)"[^>]*>([^<]+)</a>', html):
            norm = fn.replace(".tar.gz", ".whl")
            try:
                _, ver, _, tags = parse_wheel_filename(norm)
            except (InvalidWheelFilename, InvalidVersion):
                continue
            # Match pip's default: never select a prerelease/dev release
            # unless the spec explicitly asks for one.
            if ver.is_prerelease or ver.is_devrelease:
                continue
            if spec_set is not None and ver not in spec_set:
                continue
            if not (tags & _SYS_TAGS):
                continue
            candidates.append(ver)

        if candidates:
            return str(max(candidates))

    return None


def _download_dep_wheel(name: str, version: str, extra_indexes: list[str]) -> Path:
    """Download a dependency wheel at exact version.  Returns wheel path.

    Fetches the PEP 503 simple page and picks the wheel file matching the
    requested version and a compatible tag, then downloads it directly.
    (The JSON API 404s on Aliyun's mirror, and a `pip download` subprocess
    per dep is slow.)
    """
    indexes = ([ei.rstrip("/") + "/" for ei in extra_indexes]
               + ["https://mirrors.aliyun.com/pypi/simple/"])

    pypi_name = _normalize(name)
    want = Version(version)

    for base_url in indexes:
        try:
            url = f"{base_url}{pypi_name}/"
            req = urllib.request.Request(url, headers={"Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                html = resp.read().decode("utf-8", "replace")
        except Exception:
            continue

        # Pick the wheel for the exact version whose tag the interpreter can
        # use.  Fall back to any wheel for that version if tags don't match
        # (e.g. py3-none-any handled elsewhere); we only repack audit-worthy
        # deps, so a pure-python wheel is the common case.
        fallback = None
        for href, fn in re.findall(r'href="([^"]+)"[^>]*>([^<]+)</a>', html):
            norm = fn.replace(".tar.gz", ".whl")
            try:
                _, ver, _, tags = parse_wheel_filename(norm)
            except (InvalidWheelFilename, InvalidVersion):
                continue
            if ver != want:
                continue
            if ver.is_prerelease or ver.is_devrelease:
                continue
            if fallback is None:
                fallback = (href, fn)
            if tags & _SYS_TAGS:
                dst = CACHE_DIR / fn
                if dst.exists() and dst.stat().st_size > 1024 and _is_valid_zip(dst):
                    return dst
                print(f"    downloading {fn} ...")
                # href is relative to the package page (`url`), not `base_url`.
                _download_url(urllib.parse.urljoin(url, href), dst)
                return dst

        if fallback is not None:
            href, fn = fallback
            dst = CACHE_DIR / fn
            if dst.exists() and dst.stat().st_size > 1024 and _is_valid_zip(dst):
                return dst
            print(f"    downloading {fn} ...")
            _download_url(urllib.parse.urljoin(url, href), dst)
            return dst

    raise RuntimeError(f"Could not download {name}=={version}")


def _download_url(url: str, dst: Path):
    """Download a URL to a local path, with validation."""
    import urllib.request as _ur
    try:
        # Strip any `#sha256=...` fragment: urllib includes it in the request
        # path (PEP 503 fragments are client-side only), which 404s on mirrors.
        with _ur.urlopen(url.split("#", 1)[0], timeout=120) as resp:
            with open(dst, "wb") as f:
                shutil.copyfileobj(resp, f)
    except Exception as e:
        if dst.exists():
            dst.unlink()
        raise
    if not _is_valid_zip(dst):
        dst.unlink()
        raise RuntimeError(f"Downloaded file is not a valid zip: {dst.name}")


# ── indirect dep resolution & repacking ────────────────────────────────


def _effective_pins(pkg_version: str | None) -> dict[str, str]:
    """Effective indirect pins for one vllm base version.

    Merges the global `pin_indirect` with any `pin_indirect_per_version`
    override keyed by the vllm base version (local suffix stripped).  A
    version-specific conflict fix (0.24.0 → xgrammar 0.2.3) must not freeze
    a stale floor into newer vllm releases (0.28.0/0.32.0 → 0.2.8).
    """
    config = load_config()
    pins = dict(config.get("pin_indirect") or {})
    if pkg_version:
        base = re.sub(r"\+.*$", "", pkg_version)
        overrides = (config.get("pin_indirect_per_version") or {}).get(base) or {}
        pins.update(overrides)
    return pins


def resolve_dep_versions(meta_text: str, extra_indexes: list[str],
                         pins: dict[str, str] | None = None) -> dict[str, str]:
    """Resolve every non-extra Requires-Dist to an exact version.

    Resolves per package via the index's PEP 503 simple page (a fast HTTP
    fetch each).  This replaces the old single `pip install --dry-run
    --report` pass, which for newer vllm dependency sets either hit pip's
    1800s resolution timeout or died with ResolutionImpossible before falling
    back here anyway — so the bulk pass was pure overhead.

    Returns {name: version} for each retained dep.  Deps that are already
    stripped (torch_chain, cuda_only, orphaned) are excluded.
    """
    config = load_config()
    all_rd = parse_requires_dist(meta_text)
    exclude = set()
    for cat in ("remove_torch_chain", "remove_cuda_only", "remove_orphaned"):
        for item in config.get(cat, []):
            exclude.add(_normalize(item))
    # The global strip set (torch/triton family, stripped from every audited
    # dep) must not be resolved/audited as retained sub-deps either — that
    # would download them (e.g. a 300MB triton wheel) right before they get
    # stripped.  per-package `strip_extra_from_indirect` stays out: it is
    # scoped to one dep (opencv → numpy), not a global "never retain".
    for item in config.get("strip_from_indirect", []):
        exclude.add(_normalize(item))

    resolved: dict[str, str] = {}
    for rd in all_rd:
        nn = _normalize(rd["name"])
        if nn in exclude:
            continue
        # A dep requested with its own extra (humming-kernels[cu13]) is still
        # installed, and its base Requires-Dist can declare torch/triton — audit
        # it by base name. Only skip deps gated behind THIS wheel's extras
        # (; extra == …), which pip installs only when that extra is asked for.
        if "; extra" in rd["raw"]:
            continue

        # spec without environment markers: "name>=1.0" → version spec ">=1.0"
        pkg_spec = rd["raw"].split(";", 1)[0].strip()
        pkg_spec = re.sub(r"\[.*\]", "", pkg_spec)
        m = _NAME_RE.match(pkg_spec)
        if not m:
            continue
        v = _resolve_pip_version(rd["name"], pkg_spec[m.end():].strip() or "",
                                 extra_indexes)
        if v:
            resolved[rd["name"]] = v
        else:
            print(f"  WARNING: could not resolve {rd['name']} ({pkg_spec})")

    # Apply per-package version pins (config `pin_indirect`, possibly
    # overridden per vllm base version by `pin_indirect_per_version`).  Only
    # touches deps that survived resolution — a stripped package is never
    # re-introduced.
    if pins is None:
        pins = _effective_pins(None)
    for pin_name, pin_version in pins.items():
        pin_key = _normalize(pin_name)
        if pin_key in resolved:
            if resolved[pin_key] != pin_version:
                print(f"  pin {pin_name}: pip resolved {resolved[pin_key]} → forcing {pin_version}")
            resolved[pin_key] = pin_version
        else:
            print(f"  WARNING: pin {pin_name} not in resolved deps (stripped/excluded?) — ignored")

    return resolved


def _strip_set_for(name: str, config: dict) -> set[str]:
    """Names to strip from a dep's Requires-Dist.

    Union of the global `strip_from_indirect` (torch/triton family, applied
    to every audited dep) and any per-package `strip_extra_from_indirect`
    entry keyed by this dep's normalized name (e.g. numpy for
    opencv-python-headless).  This lets a strip be scoped to one package
    without applying it to every dep that happens to declare the same name.
    """
    strip_set = {_normalize(x) for x in config.get("strip_from_indirect", [])}
    extra_map = config.get("strip_extra_from_indirect", {}) or {}
    for key, names in extra_map.items():
        if _normalize(key) == _normalize(name):
            strip_set |= {_normalize(x) for x in (names or [])}
    return strip_set


def audit_dep_meta(name: str, version: str, extra_indexes: list[str]) -> dict | None:
    """Download a dep wheel and inspect its METADATA for torch/triton.

    Returns dict with keys: name, version, requires_dist, has_suspect_deps,
    suspect_deps — or None if download/read fails.
    """
    config = load_config()
    strip_set = _strip_set_for(name, config)

    try:
        whl_path = _download_dep_wheel(name, version, extra_indexes)
    except Exception:
        print(f"    !! cannot download {name}=={version}")
        return None

    meta_text, _ = read_wheel_metadata(whl_path)
    all_rd = parse_requires_dist(meta_text)

    suspects = []
    for rd in all_rd:
        nn = _normalize(rd["name"])
        if "; extra" in rd["raw"]:
            continue
        if nn in strip_set:
            suspects.append(rd["raw"])

    return {
        "name": name,
        "version": version,
        "requires_dist": [rd["raw"] for rd in all_rd],
        "has_suspect_deps": len(suspects) > 0,
        "suspect_deps": suspects,
    }


def repack_dep(name: str, version: str, extra_indexes: list[str],
               visited: set[str] | None = None,
               pins: dict[str, str] | None = None) -> tuple[Path, Path, list[tuple[str, str]]] | None:
    """Download and repack an indirect dep, stripping its torch/triton deps.

    Returns (output_wheel, manifest_path, sub_deps) or None if nothing to strip.
    sub_deps is list of (name, version) for all repacked sub-dependencies.
    """
    if visited is None:
        visited = set()

    config = load_config()
    if pins is None:
        pins = _effective_pins(None)
    strip_set = _strip_set_for(name, config)

    print(f"  repack: {name}=={version}")

    try:
        whl_path = _download_dep_wheel(name, version, extra_indexes)
    except Exception:
        print(f"    !! cannot download {name}=={version}")
        return None

    meta_text, dist_info_dir = read_wheel_metadata(whl_path)
    all_rd = parse_requires_dist(meta_text)

    # Same rule as the top-level wheel: a dep that carries a compiled member
    # keeps the platform tag its build earned (opencv-python-headless ships
    # cp37-abi3-manylinux_2_28_x86_64), one that carries none is the same file
    # on every interpreter and is tagged so.
    src_wheel_text, src_wheel_tag = _honest_wheel_tag(
        whl_path, _read_wheel_file(whl_path, dist_info_dir))

    removed = []
    for rd in all_rd:
        nn = _normalize(rd["name"])
        if "; extra" in rd["raw"]:
            continue
        if nn in strip_set:
            removed.append(rd)
            print(f"    strip {rd['raw']}")

    # Recurse into this dep's own dependencies first
    # Even if this dep has nothing to strip, its sub-deps might
    key = f"{_normalize(name)}-{version}"
    visited.add(key)
    sub_repacked_deps: list[tuple[str, str]] = []

    # Resolve and repack sub-dependencies
    dep_versions = resolve_dep_versions(meta_text, extra_indexes, pins=pins)
    for dep_name, dep_version in sorted(dep_versions.items()):
        sub_key = f"{_normalize(dep_name)}-{dep_version}"
        if sub_key in visited:
            continue

        info = audit_dep_meta(dep_name, dep_version, extra_indexes)
        if info is None or not info["has_suspect_deps"]:
            continue

        print(f"\n    --- sub-dep: {dep_name}=={dep_version} ---")
        result = repack_dep(dep_name, dep_version, extra_indexes, visited, pins=pins)
        if result:
            _, _, sub_sub_deps = result
            sub_repacked_deps.append((dep_name, dep_version))
            sub_repacked_deps.extend(sub_sub_deps)

    # If nothing to strip and no sub-deps repacked, skip this package
    if not removed and not sub_repacked_deps:
        return None

    # Now update this dep's METADATA with +flagos versions of sub-deps
    new_meta = _strip_requires_dist_lines(meta_text, strip_set)
    new_meta = _downgrade_metadata_version(new_meta)
    new_meta = _drop_requires_python(new_meta)

    # Pin sub-dependency versions to their exact +flagos version.
    if sub_repacked_deps:
        print(f"    pinning sub-dep versions:")
        for dep_name, dep_version in sub_repacked_deps:
            new_meta, count = _pin_requires_dist(new_meta, dep_name, dep_version)
            if count > 0:
                print(f"      {dep_name} -> =={dep_version}+flagos")
            else:
                print(f"      WARNING: could not pin {dep_name}")

    # Add +flagos suffix for this package
    new_meta = _add_version_suffix(new_meta, "flagos")
    print(f"    add version suffix: +flagos")

    # Update dist_info_dir to include +flagos suffix
    old_dist_info_dir = dist_info_dir
    if dist_info_dir.endswith(".dist-info"):
        base = dist_info_dir[:-len(".dist-info")]
        dist_info_dir = f"{base}+flagos.dist-info"

    # Write manifest
    safe_name = _normalize(name)
    manifest_path = OUTPUT_DIR / f"{safe_name}-{version}+flagos.deps-manifest.yaml"
    manifest_data = {
        "source_wheel": whl_path.name,
        "source_sha256": sha256_file(whl_path),
        "package": name,
        "version": f"{version}+flagos",
        "modified_at": datetime.now(timezone.utc).isoformat(),
        "all_requires_dist": [rd["raw"] for rd in all_rd],
        "removed": [rd["raw"] for rd in removed],
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.dump(manifest_data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

    # Rewrite wheel with updated metadata, carrying the honest tag into both
    # the WHEEL file and the filename so the two cannot disagree.
    output_name = wheel_name_to_filename(name, f"{version}+flagos", src_wheel_tag)
    output_path = OUTPUT_DIR / output_name
    rewrite_wheel(whl_path, output_path, new_meta, dist_info_dir,
                  old_dist_info_dir if old_dist_info_dir != dist_info_dir else None,
                  src_wheel_text)

    whl_path.unlink()  # cleanup original

    return output_path, manifest_path, sub_repacked_deps


# ── recursive repack ───────────────────────────────────────────────────


def repack_recursive(repacked_meta_text: str, extra_indexes: list[str],
                     visited: set[str] | None = None,
                     pins: dict[str, str] | None = None):
    """Resolve retained deps, audit each, repack those with torch/triton, recurse.

    visited tracks packages already handled to avoid infinite recursion.
    Returns list of (name, version, output_wheel, manifest_path) for each
    repacked dep.
    """
    if visited is None:
        visited = set()

    config = load_config()
    if pins is None:
        mvv = re.search(r"^Version:\s*(.+)$", repacked_meta_text,
                        re.MULTILINE | re.IGNORECASE)
        pins = _effective_pins(mvv.group(1).strip() if mvv else None)
    results: list[tuple] = []

    # Resolve all retained deps to exact versions
    dep_versions = resolve_dep_versions(repacked_meta_text, extra_indexes, pins=pins)
    print(f"\nResolved {len(dep_versions)} retained deps\n")

    # Audit each dep
    for dep_name, dep_version in sorted(dep_versions.items()):
        key = f"{_normalize(dep_name)}-{dep_version}"
        if key in visited:
            continue
        visited.add(key)

        info = audit_dep_meta(dep_name, dep_version, extra_indexes)
        if info is None:
            continue

        if not info["has_suspect_deps"]:
            continue

        print(f"\n--- {dep_name}=={dep_version} ---")
        for s in info["suspect_deps"]:
            print(f"  suspect: {s}")

        result = repack_dep(dep_name, dep_version, extra_indexes, visited, pins=pins)
        if result is None:
            continue

        output_wheel, manifest, sub_deps = result
        results.append((dep_name, dep_version, output_wheel, manifest))

        # Add sub-dependencies to results for tracking
        for sub_name, sub_version in sub_deps:
            results.append((sub_name, sub_version, None, None))

    return results


# ── main repack ────────────────────────────────────────────────────────


def repack_top_level(whl_path: Path, extra_indexes: list[str], recurse: bool = True,
                     python_tag: str | None = None):
    config = load_config()
    ensure_dirs()

    print(f"Repacking: {whl_path.name}")

    # 1. Read METADATA
    meta_text, dist_info_dir = read_wheel_metadata(whl_path)
    old_dist_info_dir = dist_info_dir

    # Handle empty / locally-built wheels: strip local version suffix
    # from both the .dist-info directory name and the METADATA text.
    # Then add +flagos suffix.
    stripped = re.sub(r"\+[^.]*", "", dist_info_dir)
    has_local = stripped != dist_info_dir
    if has_local:
        dist_info_dir = stripped
        meta_text = _strip_local_version(meta_text)
        print(f"  strip local version: {old_dist_info_dir} → {dist_info_dir}")

    # Add +flagos suffix to version
    meta_text = _add_version_suffix(meta_text, "flagos")
    print("  add version suffix: +flagos")

    # Also update dist_info_dir to include +flagos suffix
    if dist_info_dir.endswith(".dist-info"):
        base = dist_info_dir[:-len(".dist-info")]
        dist_info_dir = f"{base}+flagos.dist-info"
        print(f"  update dist-info dir: {old_dist_info_dir} -> {dist_info_dir}")

    # Read the WHEEL file, then settle on the tag the members justify: the
    # empty build's tag names the interpreter that ran the build, not one the
    # wheel is bound to.
    wheel_text, wheel_tag = _honest_wheel_tag(
        whl_path, _read_wheel_file(whl_path, old_dist_info_dir), python_tag)

    all_rd = parse_requires_dist(meta_text)

    # 2. Classify every Requires-Dist
    removed: dict[str, list[str]] = {"torch_chain": [], "cuda_only": [], "orphaned": []}
    retained: list[str] = []

    for rd in all_rd:
        cat = classify(rd, config)
        if cat in ("torch_chain", "cuda_only", "orphaned"):
            removed[cat].append(rd["raw"])
        else:
            retained.append(rd["raw"])

    print(f"  keep:     {len(retained)}")
    for cat in ("torch_chain", "cuda_only", "orphaned"):
        if removed[cat]:
            print(f"  {cat}: {len(removed[cat])}")

    # 3. Build top-level manifest
    pkg_name = None
    pkg_version = None
    mvn = re.search(r"^Name:\s*(.+)$", meta_text, re.MULTILINE | re.IGNORECASE)
    mvv = re.search(r"^Version:\s*(.+)$", meta_text, re.MULTILINE | re.IGNORECASE)
    if mvn:
        pkg_name = mvn.group(1).strip()
    if mvv:
        pkg_version = mvv.group(1).strip()
        # Keep the +flagos suffix for output filename

    # 4. Strip & rewrite top-level wheel
    names_to_remove: set[str] = set()
    for cat in ("torch_chain", "cuda_only", "orphaned"):
        for rd_raw in removed.get(cat, []):
            nm = _NAME_RE.match(rd_raw)
            if nm:
                names_to_remove.add(_normalize(nm.group(1)))

    new_meta = _strip_requires_dist_lines(meta_text, names_to_remove)
    new_meta = _downgrade_metadata_version(new_meta)
    new_meta = _drop_requires_python(new_meta)
    # Note: +flagos suffix already added to meta_text above, no need to add again

    # 5. Recursive indirect dep audit + repack
    pins = _effective_pins(pkg_version)
    repacked_deps: list[dict] = []
    all_repacked_packages: list[tuple[str, str]] = []  # All packages with their original versions
    if recurse:
        print(f"\n=== Recursive dependency audit ===")
        results = repack_recursive(new_meta, extra_indexes, pins=pins)
        for dep_name, dep_version, dep_whl, dep_manifest in results:
            if dep_whl and dep_manifest:  # Only direct repacks have wheel/manifest
                repacked_deps.append({
                    "package": dep_name,
                    "version": dep_version,
                    "wheel": dep_whl.name,
                    "manifest": dep_manifest.name,
                })
            all_repacked_packages.append((dep_name, dep_version))

    # 6. Pin Requires-Dist for all repacked deps to their exact +flagos version.
    # This collapses range specifiers (e.g. `xgrammar<1.0.0,>=0.1.32`) into an
    # exact pin so pip cannot resolve a higher, un-repacked version from Aliyun
    # that would drag torch/triton back in.
    if all_repacked_packages:
        print(f"\n=== Pinning dependency versions ===")
        for dep_name, dep_version in all_repacked_packages:
            new_meta, count = _pin_requires_dist(new_meta, dep_name, dep_version)
            if count > 0:
                print(f"  pinned: {dep_name} -> =={dep_version}+flagos ({count} line(s))")
            else:
                print(f"  WARNING: could not pin {dep_name} (not found in METADATA)")

    # 7. Cap declared deps (config `cap_from_top_level`). Runs after the pins
    # so a pinned line keeps its exact version.
    new_meta, capped_deps = _cap_requires_dist(
        new_meta, config.get("cap_from_top_level") or {})
    for capped in capped_deps:
        print(f"  capped: {capped}")

    # 8. Rewrite top-level wheel with updated metadata. The WHEEL file is
    # passed even when the tag did not move, so RECORD can describe it.
    output_name = wheel_name_to_filename(pkg_name or "package", pkg_version or "0.0.0", wheel_tag)
    output_path = OUTPUT_DIR / output_name
    rewrite_wheel(whl_path, output_path, new_meta, dist_info_dir,
                  old_dist_info_dir, wheel_text)

    # 8. Write top-level manifest (now includes recursive results)
    # Use version with +flagos for manifest filename
    manifest_path = OUTPUT_DIR / f"{_normalize(pkg_name or 'unknown')}-{pkg_version or 'unknown'}.deps-manifest.yaml"
    manifest_data = {
        "source_wheel": whl_path.name,
        "source_sha256": sha256_file(whl_path),
        "package": pkg_name,
        "version": pkg_version,
        "modified_at": datetime.now(timezone.utc).isoformat(),
        "removed": {k: v for k, v in removed.items() if v},
        "capped_deps": capped_deps,
        "repacked_deps": repacked_deps,
        "retained": retained,
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.dump(manifest_data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

    print(f"\nDone:")
    print(f"  wheel:    {output_path}")
    print(f"  manifest: {manifest_path}")
    if repacked_deps:
        print(f"  indirect: {len(repacked_deps)} repacked → output/")

    return output_path, manifest_path


# ── CLI ────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Repack a Python wheel, stripping unwanted Requires-Dist entries."
    )
    parser.add_argument(
        "wheel",
        help="Path to .whl file to repack.",
    )
    parser.add_argument(
        "--extra-index",
        action="append",
        default=[],
        dest="extra_indexes",
        help="Additional PyPI index for resolving indirect dependencies.",
    )
    parser.add_argument(
        "--no-recurse",
        action="store_false",
        dest="recurse",
        help="Skip recursive dependency audit. Only repack the top-level wheel.",
    )
    parser.add_argument(
        "--python-tag",
        default=None,
        help="Fold a pure top-level wheel to <tag>-none-any instead of "
             "py3-none-any (e.g. cp310 when the build consumed an "
             "interpreter-specific source patch). The top-level wheel only: "
             "the repacked deps keep their own member-derived tag.",
    )
    args = parser.parse_args()

    whl_path = Path(args.wheel).resolve()
    if not whl_path.exists():
        print(f"Error: {whl_path} does not exist", file=sys.stderr)
        sys.exit(1)

    repack_top_level(whl_path, args.extra_indexes, recurse=args.recurse,
                     python_tag=args.python_tag)


if __name__ == "__main__":
    main()
