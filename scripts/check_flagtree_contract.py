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

"""Detect drift between FlagTree's build-time cache and what our builders stage.

Every backend's prebuilt inputs (LLVM trees, plugins, vendor runtime blobs) are
declared upstream in `python/setup_tools/utils/<backend>.py` as `cache.store()`
calls, and we stage a copy of each into the backend's builder image so the wheel
build never has to reach the network. That staging list is transcribed by hand,
one tarball name per `ARG ..._TARBALL`, and nothing compared it against upstream
until this script.

The reason it has to be a check rather than a habit: FlagTree resolves a cache
entry by NAME, and `setup_helper.check_file()` reports a hit on any existing path
without comparing a version. So an upstream bump that keeps the key stable is
adopted silently -- the wheel keeps building, stays green, and ships the older
LLVM. A bump that moves the key is the opposite: our staged copy is not found,
FlagTree falls through to its own download, and on a runner whose proxy cannot
reach ks3/bcebos the build dies with `The download failed, probably due to
network problems!` -- a network error whose cause is a version skew. Two daily
rows (kunlunxin, sunrise) failed exactly that way for days before this existed.

So each upstream store is classified against what the Containerfile stages:

  OK        a staged tarball is that store -- the same name, or the same
            package carrying the revision upstream pins
  STALE     the package is staged at a different revision -- fatal, and the
            silent case when the cache key stayed put
  MISSING   upstream declares it and we stage nothing resembling it -- fatal
  UNKNOWN   upstream pins a `version=` marker with no counterpart staged at
            all; informational, so the gap is visible rather than assumed clean
  LLVM-HASH the hash a `LLVM_SYSPATH` row stages is not the one its ref names
  HOOK      `register_cache()`'s signature moved, which is the change class no
            tarball name would ever show
  PYTHON    the interpreter the Containerfile installs is outside the
            `python_requires` the ref's setup.py declares -- fatal
  RUNNERS   the row's `runners_from` key does not resolve in
            `.github/build-config.yml runners` -- fatal

The `RUNNERS` case is not upstream drift but the same failure class: a reference
that stops resolving is noticed at plan time only when a dispatch runs, and a
label no runner carries queues the job forever rather than failing it. Both
flagtree lines resolve the labels from build-config.yml by key, so a key that
does not exist there must be caught before a dispatch.

The `PYTHON` case covers the drift a tarball name cannot: the interpreter is a
hand-written `python3.X` in the Containerfile (or, for the rows that inherit it
from a base image, the `cpXY` in `daily.wheel_tag`), and nothing compared it
against FlagTree's own floor. An upstream `MIN_PYTHON` bump past a row's
interpreter is adopted silently -- the wheel builds, stays green, and then pip
refuses it on the runtime with "not a supported wheel". apt toolchain packages
are deliberately NOT checked: FlagTree declares no contract for them (its CI
base is not a public promise), and its python deps are installed from the ref's
own `python/requirements.txt` at build time, so they cannot drift from it.

The `LLVM-HASH` case is the `nvidia` / `amd` / `ppu` shape: they hand FlagTree a
path instead of a cache entry, so a stale builder image would keep serving the
previous tree with no name to compare at all.

The ref compared against is the one the row will actually build: its `daily.ref`
when it has an enabled daily row, otherwise the Containerfile's own
`FLAGTREE_VERSION` / `FLAGTREE_REF` default (a release tag). A row with an
enabled `rc` row is checked against that line's ref too: the same builder stage
has to satisfy both, and a cache key the release branch names while main does not
is a download the runner's proxy cannot make. Rows with no enabled daily and no
enabled rc row are skipped unless named.

Usage:
  python3 scripts/check_flagtree_contract.py
  python3 scripts/check_flagtree_contract.py --rows iluvatar kunlunxin
  python3 scripts/check_flagtree_contract.py --upstream-dir /path/to/flagtree

Exit status 1 when any row is STALE, MISSING, LLVM-HASH, HOOK, PYTHON or RUNNERS.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner_info

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "https://raw.githubusercontent.com/flagos-ai/flagtree"
CACHE = Path(os.environ.get("FLAGTREE_CONTRACT_CACHE", "~/.cache/flagtree-contract")).expanduser()

# A store() whose `condition` names a backend we do not build (spacemit, thrive,
# rpu, tileir, cambricon) is not drift, so the table is driven by our rows.
STORE = "store"
SKIP_KWARGS = {"condition", "pre_hook", "post_hook"}
# A single token that is only a revision: a date (`20260403`), a dotted release
# (`0.7.1`), either with a `v`, or an all-hex build fingerprint (`f6ded0be`,
# `188a510`, `b0ca808`). Everything else in a tarball name is package identity.
_REVISION = re.compile(r"v?(?:[0-9a-f]+|\d+(?:\.\d+)+)(?:\.[a-z0-9]+)*")


# --------------------------------------------------------------------------
# upstream side
# --------------------------------------------------------------------------

def _http_get(url: str) -> str | None:
    """The URL's body, None on 404.

    curl, with the retries a flaky international link needs: the read has been
    seen to stall part-way through a 50 KB file and then succeed on a second
    attempt. Not `--fail`: the status is read from `--write-out` instead, so a
    404 stays distinguishable from a transport error -- a backend with no module
    of its own is normal, and that is the one status this check acts on.
    """
    out = subprocess.run(
        ["curl", "--silent", "--show-error", "--location",
         "--retry", "5", "--retry-delay", "3", "--retry-connrefused",
         "--connect-timeout", "20", "--max-time", "120",
         "--write-out", "\n%{http_code}", url],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise SystemExit(f"fetching {url}: {out.stderr.strip()}")
    body, _, code = out.stdout.rpartition("\n")
    if code == "404":
        return None
    if code != "200":
        raise SystemExit(f"fetching {url}: HTTP {code}")
    return body


def fetch(ref: str, path: str, upstream_dir: Path | None, offline: bool) -> str | None:
    """The file's text at `ref`, or None when it does not exist there."""
    if upstream_dir is not None:
        p = upstream_dir / path
        return p.read_text(encoding="utf-8") if p.is_file() else None

    cached = CACHE / ref / path
    if cached.is_file():
        return cached.read_text(encoding="utf-8")
    if offline:
        raise SystemExit(f"offline and {ref}/{path} is not in {CACHE}")

    text = _http_get(f"{UPSTREAM}/{ref}/{path}")
    if text is None:
        return None
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(text, encoding="utf-8")
    return text


def _consts(tree: ast.Module) -> dict[str, str]:
    """Module-level `NAME = "literal"` strings, which the f-string URLs use."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if isinstance(node.value.value, str):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        out[t.id] = node.value.value
    return out


def _resolve(node: ast.AST, consts: dict[str, str]) -> str | None:
    """A URL/file kwarg as text: a literal, or an f-string over module constants."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
            elif isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name):
                if v.value.id not in consts:
                    return None
                parts.append(consts[v.value.id])
            else:
                return None
        return "".join(parts)
    return None


def stores(text: str) -> list[dict]:
    """Every cache.store() call in a backend module, with its kwargs resolved."""
    tree = ast.parse(text)
    consts = _consts(tree)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if not (isinstance(fn, ast.Attribute) and fn.attr == STORE):
            continue
        call = {}
        for kw in node.keywords:
            if kw.arg in SKIP_KWARGS:
                continue
            if kw.arg in ("file", "url", "version", "md5_digest", "copy_dst_path"):
                value = _resolve(kw.value, consts)
                # `files=(...)` and computed paths are copies out of an already
                # staged tree, not a download of their own.
                call[kw.arg] = value
        if call.get("url"):
            out.append(call)
    return out


def python_bounds(text: str) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """(min, max) inclusive CPython minors FlagTree's setup.py supports.

    The floor is not a literal: setup.py computes `python_requires` from
    `MIN_PYTHON = (3, 10)` / `MAX_PYTHON = (3, 14)` tuples, so the tuples are
    what is read -- a `python_requires=">=..."` string would not exist to grep.
    MAX_PYTHON is the last supported minor (the `<` ceiling is one above it).
    """
    def tup(name: str) -> tuple[int, int] | None:
        m = re.search(rf"^{name}\s*=\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", text, re.M)
        return (int(m.group(1)), int(m.group(2))) if m else None

    lo, hi = tup("MIN_PYTHON"), tup("MAX_PYTHON")
    return (lo, hi) if lo and hi else None


# --------------------------------------------------------------------------
# our side
# --------------------------------------------------------------------------

def _staged_names(containerfile: Path) -> set[str]:
    """Tarball names this Containerfile downloads (ARG defaults + literals).

    Comments are dropped first: several of these files name a tarball in prose
    (the mthreads one lists both revisions it serves), and counting those would
    let a stale pin pass as staged.
    """
    text = containerfile.read_text(encoding="utf-8")
    code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())

    args: dict[str, str] = {}
    for m in re.finditer(r"^ARG\s+([A-Z0-9_]+)=(.*)$", code, re.M):
        args[m.group(1)] = m.group(2).strip()

    def expand(value: str, seen=()) -> str:
        def sub(m: re.Match) -> str:
            name = m.group(1) or m.group(2)
            if name in seen or name not in args:
                return m.group(0)
            return expand(args[name], seen + (name,))
        return re.sub(r"\$\{([A-Z0-9_]+)\}|\$([A-Z0-9_]+)", sub, value)

    names = set()
    for m in re.finditer(r"[A-Za-z0-9_.+-]+\.tar\.(?:gz|xz|bz2)", code):
        names.add(m.group(0))
    for value in args.values():
        expanded = expand(value)
        if re.search(r"\.tar\.(?:gz|xz|bz2)$", expanded):
            names.add(expanded)
    return names


def _interpreter(containerfile: Path, wheel_tag: str | None) -> tuple[tuple[int, int] | None, str]:
    """((major, minor), source) of the interpreter this row's wheel is built for.

    The Containerfile's own `python3.X` is preferred -- it is the interpreter
    that actually runs `pip wheel`, so it is what the wheel wears. A row that
    installs none inherits it from its base image (the ascend pair, iluvatar);
    there the only explicit declaration is the `cpXY` in `daily.wheel_tag`.
    Comments are stripped first so a version named in prose does not count.
    """
    code = "\n".join(
        line.split("#", 1)[0] for line in containerfile.read_text(encoding="utf-8").splitlines()
    )
    minors = sorted({int(m) for m in re.findall(r"python3\.(\d+)", code)})
    if len(minors) == 1:
        return (3, minors[0]), "Containerfile"
    if len(minors) > 1:
        # Two interpreters in one file is not something to guess the wheel's from.
        return None, f"Containerfile (ambiguous: 3.{', 3.'.join(map(str, minors))})"
    if wheel_tag:
        m = re.search(r"cp3(\d+)", wheel_tag)
        if m:
            return (3, int(m.group(1))), "wheel_tag"
    return None, "none declared"


def _declared_hash(containerfile: Path) -> str | None:
    """`ARG LLVM_HASH=` for the LLVM_SYSPATH rows, expanded."""
    text = containerfile.read_text(encoding="utf-8")
    m = re.search(r"^ARG\s+LLVM_HASH=([0-9a-f]+)", text, re.M)
    return m.group(1) if m else None


def _backend_of(containerfile: Path) -> tuple[str | None, str | None]:
    """(FLAGTREE_BACKEND, its FLAGTREE_VERSION/REF default) as literals."""
    text = containerfile.read_text(encoding="utf-8")
    backend = None
    m = re.search(r"FLAGTREE_BACKEND=([A-Za-z0-9_]+)", text)
    if m:
        backend = m.group(1)
    ref = None
    m = re.search(r"^ARG\s+FLAGTREE_(?:VERSION|REF)=(\S+)", text, re.M)
    if m:
        ref = m.group(1)
    return backend, ref


# --------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------

def _family(name: str) -> str:
    """The package a tarball name belongs to, with its revision erased.

    Upstream moves a package by editing a version token in the name
    (`_v0.6.1` -> `_v0.7.0`), by swapping an LLVM commit (`llvm-71bd243f-` ->
    `llvm-ff67ef55-`), or by both. Tokens are compared, not the string: a token
    that is nothing but a revision fingerprint -- an all-hex run (a commit, a
    vendor build id) or a `v`-prefixed or dotted number (a release) -- is
    dropped, and the rest of the name is what identifies the package.

    What survives is exactly what makes two trees *different* packages rather
    than two versions of one: `llvm19` against `llvm22`, `llvm-pub22`, `printf`,
    `ubuntu2004`, `x86`. Dropping those would report a stale pin for a tree that
    is simply another tree.
    """
    s = re.sub(r"\.tar\.(?:gz|xz|bz2)$", "", name.lower())
    tokens = re.split(r"[^a-z0-9]+", s)
    keep = []
    for t in tokens:
        if not t:
            continue
        if _REVISION.fullmatch(t):
            continue
        keep.append(t)
    return "".join(keep)


def classify(declared: dict, staged: set[str]) -> tuple[str, str]:
    """(verdict, detail) for one upstream store against the staged name set.

    Upstream pins a revision two ways, and both have to count as a match:

    * in the name -- `iluvatar-llvm22-x86_64_v0.7.0.tar.gz`;
    * in a `version=` marker, with a stable name -- xpu's two LLVM 19 packages
      are *both* `xtdk-llvm19-ubuntu2004_x86_64.tar.gz` and are told apart only
      by their dated URL paths and markers. Our mirror renames those to carry
      the date (`_v20260916`), which is what makes them addressable at all, so
      comparing basenames alone would call both stale whatever we staged.

    A pinned version that appears in exactly one staged name is therefore a
    match, and one that appears in none is the stale case worth failing on.
    """
    name = declared["url"].rsplit("/", 1)[-1]
    if name in staged:
        return "OK", name

    version = (declared.get("version") or "").lstrip("v")
    if version:
        carrying = sorted(n for n in staged if version in n)
        if len(carrying) == 1:
            return "OK", f"{name} (staged {carrying[0]}, version={declared['version']})"
        if carrying:
            return "STALE", f"{name} version={declared['version']} matches {len(carrying)} staged tarballs"

    same = sorted(n for n in staged if _family(n) == _family(name))
    if same:
        pinned = f" version={declared['version']}" if version else ""
        return "STALE", f"{name}{pinned} (staged {', '.join(same)})"
    if version:
        return "UNKNOWN", f"{name} (upstream pins version={declared['version']}; no counterpart staged)"
    return "MISSING", name


def check_row(row: str, cfg: dict, upstream_dir: Path | None, offline: bool,
              ref: str | None = None) -> list[tuple]:
    """Every finding for one backends.yaml row, against `ref` or the row's own."""
    containerfile = ROOT / "packaging" / "flagtree" / cfg["containerfile"]
    daily = cfg.get("daily") or {}
    backend, literal_ref = _backend_of(containerfile)
    if ref is None:
        ref = daily.get("ref") if daily.get("enabled") else literal_ref
        ref = ref or daily.get("ref") or "main"

    findings = []

    # The interpreter this row's wheel is built for, against FlagTree's own
    # python_requires floor: a hand-written pin no staged tarball name reflects.
    interp, source = _interpreter(containerfile, (daily.get("wheel_tag")))
    if interp is not None:
        setup = fetch(ref, "setup.py", upstream_dir, offline)
        bounds = python_bounds(setup) if setup is not None else None
        if bounds is not None:
            lo, hi = bounds
            ours = f"3.{interp[1]} ({source})"
            want = f"{ref} supports >=3.{lo[1]},<=3.{hi[1]}"
            verdict = "OK" if lo <= interp <= hi else "PYTHON"
            findings.append((row, verdict, ref, f"interpreter {ours}, {want}"))

    # The LLVM_SYSPATH shape: the hash we stage has to be the one this ref names.
    declared_hash = _declared_hash(containerfile)
    if declared_hash:
        text = fetch(ref, "cmake/llvm-hash.txt", upstream_dir, offline)
        if text is not None:
            want = text.strip()[: len(declared_hash)]
            verdict = "OK" if want == declared_hash else "LLVM-HASH"
            findings.append((row, verdict, ref, f"staged {declared_hash}, {ref} names {want}"))

    if not backend:
        return findings

    text = fetch(ref, f"python/setup_tools/utils/{backend}.py", upstream_dir, offline)
    staged = _staged_names(containerfile)
    if text is None:
        # No module means no cache stores of its own (amd, nvidia, ppu run on
        # LLVM_SYSPATH or the default backend's helper).
        return findings

    # The hook signature our Containerfiles' staged layout is built around: a
    # refactor of it is the change class no tarball name would ever show.
    m = re.search(r"def register_cache\(([^)]*)\)", text)
    if m:
        params = [p.split("=")[0].strip() for p in m.group(1).split(",") if p.strip()]
        if params != ["cache", "flagtree_backend", "check_env", "set_llvm_env"]:
            findings.append((row, "HOOK", ref, f"register_cache({', '.join(params)})"))

    for declared in stores(text):
        verdict, detail = classify(declared, staged)
        findings.append((row, verdict, ref, detail))
    return findings


# --------------------------------------------------------------------------
# published builder image side
# --------------------------------------------------------------------------

_DOCKER_MANIFEST = "application/vnd.docker.distribution.manifest.v2+json"
_OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
_MANIFEST_LIST = ("application/vnd.oci.image.index.v1+json,"
                  "application/vnd.docker.distribution.manifest.list.v2+json")


def _expand(values: dict[str, str]) -> dict[str, str]:
    """Substitute ${VAR} from the same mapping, as the Containerfile's shell would."""
    out = dict(values)
    for _ in range(5):
        changed = False
        for key, value in list(out.items()):
            new = re.sub(r"\$\{([A-Z0-9_]+)\}",
                         lambda m: out.get(m.group(1), m.group(0)), value)
            if new != value:
                out[key], changed = new, True
        if not changed:
            break
    return out


def _file_args(containerfile: Path) -> dict[str, str]:
    """The Containerfile's ARG defaults, ${VAR} expanded."""
    args: dict[str, str] = {}
    for m in re.finditer(r"^ARG\s+([A-Z0-9_]+)=(.*)$",
                         containerfile.read_text(encoding="utf-8"), re.M):
        args.setdefault(m.group(1), m.group(2).strip())
    return _expand(args)


def _stamp_names(containerfile: Path) -> list[str]:
    """The inputs the builder stage's readiness marker records.

    The marker is content-addressed: it holds these values, and the stage
    re-runs when any of them moves. Reading the list here keeps one definition
    of "what the image must have staged" instead of a second one in this file.
    """
    m = re.search(r'stamp="([^"]+)"', containerfile.read_text(encoding="utf-8"))
    return re.findall(r"\$\{([A-Z0-9_]+)\}", m.group(1)) if m else []


def _registry() -> tuple[str, str, str]:
    """(host, repository prefix, image tag) the builder images are published under."""
    build_config = yaml.safe_load(
        (ROOT / ".github" / "build-config.yml").read_text(encoding="utf-8"))
    stack = yaml.safe_load((ROOT / "configs.yaml").read_text(encoding="utf-8"))["version"]
    registry = build_config["registry"]
    return registry["host"], registry["prefixes"]["builder"], stack


def _registry_get(host: str, path: str, token: str, accept: str | None = None) -> bytes:
    headers = {"Authorization": f"Bearer {token}"}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(f"https://{host}{path}", headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _image_args(host: str, repo: str, tag: str) -> tuple[dict[str, str], str]:
    """The ARGs an image was built with, read off its config history.

    That is the only record of what the builder stage staged: the image config
    itself carries ENV, not ARG. Multi-arch repositories resolve through their
    index first.
    """
    token_url = (f"https://{host}/service/token?service=harbor-registry"
                 f"&scope=repository:{repo}:pull")
    with urllib.request.urlopen(token_url, timeout=30) as response:
        token = json.load(response)["token"]

    manifest = json.loads(_registry_get(host, f"/v2/{repo}/manifests/{tag}",
                                        token, _MANIFEST_LIST))
    if "manifests" in manifest:
        digest = manifest["manifests"][0]["digest"]
        manifest = json.loads(_registry_get(host, f"/v2/{repo}/manifests/{digest}",
                                            token, _OCI_MANIFEST))
    config = json.loads(_registry_get(host, f"/v2/{repo}/blobs/{manifest['config']['digest']}",
                                      token))

    args: dict[str, str] = {}
    for history in config.get("history", []):
        for m in re.finditer(r"ARG\s+([A-Z0-9_]+)=(\S+)", history.get("created_by") or ""):
            args.setdefault(m.group(1), m.group(2))
    return _expand(args), config.get("created", "")


def check_runners_ref(row: str, cfg: dict, runners: dict) -> list[tuple]:
    """The row's `runners_from` key must resolve in build-config.yml.

    Runner labels live only in `.github/build-config.yml runners` -- an
    `overrides` entry, or `default`; backends.yaml names the build environment by
    key. An unresolvable key is a plan-time failure on both flagtree lines, but
    those need a dispatch to notice -- and a dispatch that runs the job on the
    fallback would queue forever, which is what the reference exists to prevent.
    """
    key = cfg.get("runners_from")
    if not key:
        return [(row, "RUNNERS", "backends.yaml", "no runners_from declared")]
    labels = runner_info.labels_for(runners, key)
    if not labels:
        return [(row, "RUNNERS", "backends.yaml",
                 f"runners_from '{key}' is not in build-config.yml runners")]
    return [(row, "OK", "runners", f"{key} -> {json.dumps(labels)}")]


def check_builder_image(row: str, cfg: dict) -> list[tuple]:
    """Compare the published builder image's staged inputs with the Containerfile.

    The daily line builds `FROM` this image and its builder stage returns early
    on the readiness marker, so anything the image staged earlier is what the
    wheel is built against. An image older than its Containerfile therefore
    builds a different wheel than the cold path does -- silently, while the
    cache key still matches. That is what this compares.
    """
    containerfile = ROOT / "packaging" / "flagtree" / cfg["containerfile"]
    names = _stamp_names(containerfile)
    if not names:
        return [(row, "UNKNOWN", "image", "the Containerfile records no staged inputs")]

    host, prefix, stack = _registry()
    repo = f"{prefix}/{cfg['builder_image']}"
    try:
        image_args, created = _image_args(host, repo, stack)
    except Exception as e:  # an unreachable registry is not drift
        return [(row, "SKIP", "image", f"{repo}:{stack} unreadable ({e})")]

    file_args = _file_args(containerfile)
    diffs = [(name, image_args.get(name), file_args.get(name)) for name in names
             if image_args.get(name) != file_args.get(name)]
    if not diffs:
        return [(row, "OK", "image", f"{repo}:{stack} matches (built {created[:10]})")]
    detail = "; ".join(f"{name}: image={old!r} file={new!r}" for name, old, new in diffs)
    return [(row, "STALE", "image", f"{repo}:{stack} built {created[:10]}: {detail}")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", nargs="*", help="backend keys (default: the daily-enabled rows)")
    ap.add_argument("--upstream-dir", type=Path, help="read upstream from a local checkout")
    ap.add_argument("--offline", action="store_true", help="fail rather than fetch")
    ap.add_argument("--refresh", action="store_true", help="ignore the fetch cache")
    ap.add_argument("--quiet", action="store_true", help="only the failures")
    ap.add_argument("--builder-images", action="store_true",
                    help="also compare each published builder image's staged inputs with its Containerfile")
    ap.add_argument("--skip-upstream", action="store_true",
                    help="skip the upstream comparison (pairs with --builder-images)")
    args = ap.parse_args()
    if args.refresh:
        # A cached copy is what the daily run must never read: the point is what
        # upstream changed since yesterday.
        shutil.rmtree(CACHE, ignore_errors=True)

    backends = yaml.safe_load(
        (ROOT / "packaging" / "flagtree" / "backends.yaml").read_text(encoding="utf-8")
    )["backends"]
    rows = args.rows or [r for r, cfg in backends.items()
                         if (cfg.get("daily") or {}).get("enabled")
                         or (cfg.get("rc") or {}).get("enabled")]
    unknown = [r for r in rows if r not in backends]
    if unknown:
        raise SystemExit(f"unknown backend(s): {' '.join(unknown)}")

    findings = []
    runners = (yaml.safe_load(
        (ROOT / ".github" / "build-config.yml").read_text(encoding="utf-8")
    ).get("runners") or {})
    for row in rows:
        findings.extend(check_runners_ref(row, backends[row], runners))
        if not args.skip_upstream:
            # A row can be on both wheel lines, on different refs; the builder
            # stage it builds on is one image, so it has to satisfy each.
            cfg = backends[row]
            refs = []
            for line in ("daily", "rc"):
                block = cfg.get(line) or {}
                if block.get("enabled") and block.get("ref") and block["ref"] not in refs:
                    refs.append(block["ref"])
            for ref in refs or [None]:
                findings.extend(check_row(row, cfg, args.upstream_dir, args.offline, ref))
        if args.builder_images:
            findings.extend(check_builder_image(row, backends[row]))

    fatal = [f for f in findings
             if f[1] in ("STALE", "MISSING", "LLVM-HASH", "HOOK", "PYTHON", "RUNNERS")]
    informational = [f for f in findings if f[1] == "UNKNOWN"]
    skipped = [f for f in findings if f[1] == "SKIP"]

    shown = fatal if args.quiet else findings
    for row, verdict, ref, detail in shown:
        print(f"{verdict:<9} {row:<18} {ref:<12} {detail}")

    if informational and not args.quiet:
        print(f"\n{len(informational)} store(s) pin a version marker the staged name cannot be "
              f"compared against; check by hand when the URL path moves.")

    if skipped and not args.quiet:
        print(f"\n{len(skipped)} builder image(s) could not be read; the registry check needs "
              f"the internal Harbor, so it is informational off that network.")

    if fatal:
        if any(f[1] == "RUNNERS" for f in fatal):
            print("\nrunners_from does not resolve: point the row at a key in "
                  ".github/build-config.yml runners (an overrides entry, or default).",
                  file=sys.stderr)
        if any(f[1] != "RUNNERS" for f in fatal):
            print(f"{len(fatal)} drift(s): republish the row's builder stage "
                  f"(flagtree-builder.yml) after updating its Containerfile.", file=sys.stderr)
        return 1
    print(f"\nno drift across {len(rows)} row(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
