#!/usr/bin/env bash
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

# ============================================================
# build-and-repack.sh — Build and repack vllm for one backend
# ============================================================
#
# Usage:
#   build-and-repack.sh metax-maca3.7.2.1
#   build-and-repack.sh nvidia-cuda13.3 --mode standard
#   build-and-repack.sh mthreads-musa5.2.0 --upload
#
# Options:
#   --vllm-version X.Y.Z   vLLM version to build (default: 0.24.0)
#   --mode empty|standard  empty (default): build VLLM_TARGET_DEVICE=empty from
#                          source. standard: download the prebuilt wheel (nvidia).
#   --upload               After repacking, upload the +flagos wheels to the
#                          per-vendor PyPI (flagos-pypi-<vendor>).
#                          Opt-in: uploading publishes artifacts, so it never
#                          runs by default. See the upload target below for
#                          why the whole set stays on one index.
#
# Env:
#   STACK_VERSION        Override the stack version read from configs.yaml
#                        (used for the build image tag).
#   NEXUS_TOKEN          "user:password", required by --upload. TWINE_USERNAME /
#                        TWINE_PASSWORD are accepted instead, for the manual
#                        runs that already set them.
#   DOCKER_RUN_FLAGS     Extra `docker run` flags for the build container.
#                        Defaults to the vendor's run flags from
#                        .github/build-config.yml (toolkit ?: raw) — ptpu
#                        vendors (e.g. sunrise) abort in torch at import when
#                        no device is visible (tangGetDeviceCount failed), so
#                        their build container must see /dev. An explicit env
#                        still overrides the default.
#
# Prerequisites:
#   - Docker with harbor.baai.ac.cn access
#   - python3 + pyyaml on the host (for reading configs.yaml)
#   - runtime image flagos-runtime-<vendor>-<backend>:<version>
#   - empty mode: vllm source tarball at flagos-filestore
#   - standard mode: upstream prebuilt vllm wheel reachable from the build image
#
# --upload needs no twine on the host: it runs in the uploader image, because a
# 22.04 node's pkginfo cannot read the Metadata-Version 2.4 these wheels carry
# (packaging/upload/).
#
# TODO:
#   - Per-backend default vllm_version in configs.yaml
#   - Record empty wheel sha256 in manifest

set -euo pipefail

# ── Parse arguments ─────────────────────────────────────────────────────

if [[ $# -lt 1 ]]; then
    echo "Usage: $0 <vendor>-<backend> [--vllm-version X.Y.Z] [--upload]" >&2
    exit 1
fi

VENDOR_BACKEND="$1"
shift

VLLM_VERSION="0.24.0"
MODE="empty"
UPLOAD=false
# Set in empty mode from the row backend's python: the repacked top-level wheel
# is tagged with it. Standard mode keeps the prebuilt wheel's own tag.
PYTHON_TAG=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --vllm-version) VLLM_VERSION="$2"; shift 2 ;;
        --mode) MODE="$2"; shift 2 ;;
        --upload) UPLOAD=true; shift ;;
        *) echo "Unknown arg: $1" >&2; exit 1 ;;
    esac
done

# CI passes `--mode ""` for rows without a mode key; treat that as the default.
MODE="${MODE:-empty}"
if [[ "$MODE" != "empty" && "$MODE" != "standard" ]]; then
    echo "ERROR: --mode must be 'empty' or 'standard' (got '${MODE}')" >&2
    exit 1
fi

# The vendor is the first dash-separated segment, not everything before the
# last one: backend keys carry dashes of their own (ascend-cann9.0.0-910c), and
# `%-*` turns that one into the vendor "ascend-cann9.0.0", i.e. an image ref
# that does not exist and a pypi index that is not the backend's.
VENDOR="${VENDOR_BACKEND%%-*}"
BACKEND="${VENDOR_BACKEND#*-}"

# ── Paths ───────────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK_DIR="/tmp/vllm-repack-${VENDOR}-${BACKEND}"

# ── Read stack version from configs.yaml ────────────────────────────────

# Try to read version from configs.yaml relative to the script, then from env.
if [[ -n "${STACK_VERSION:-}" ]]; then
    true  # already set via env
elif [[ -f "${SCRIPT_DIR}/../../configs.yaml" ]]; then
    STACK_VERSION=$(python3 -c "
import yaml
with open('${SCRIPT_DIR}/../../configs.yaml') as f:
    print(yaml.safe_load(f)['version'])
")
else
    echo "ERROR: STACK_VERSION not set and configs.yaml not found" >&2
    exit 1
fi

BUILD_IMAGE="harbor.baai.ac.cn/flagos-runtime/flagos-runtime-${VENDOR}-${BACKEND}:${STACK_VERSION}"
FILESTORE="https://resource.flagos.net/repository/flagos-filestore"

# Where repack resolves and downloads the deps it repacks. The internal proxy
# first; repack.py appends the public mirror as a fallback. The public mirror is
# a single-host, no-retry download path per dep, and one stalled connection holds
# the whole step at idle: a run sat at 0.3% CPU for an hour on one hung wheel
# before it was cancelled. Overridable so a node without the internal route can
# name its own mirror.
REPACK_INDEX="${REPACK_INDEX:-https://resource.flagos.net/repository/pypi-proxy/simple/}"

# Upload target.  The whole repacked set — vllm plus the exact
# xgrammar/opencv/compressed-tensors it was repacked against — goes on the
# vendor index, because the top-level wheel pins those deps to `==<ver>+flagos`
# and a local version is satisfyable only by an index that carries it. The
# public fallback serves only upstream versions, so splitting the set would
# leave that pin unsatisfiable. (Same bytes do appear on other vendors'
# indexes; what the index provides here is the resolver's entry point, not
# isolation.) The repository name only: upload-wheels.sh composes the URL from
# the index root it owns.
UPLOAD_REPO="flagos-pypi-${VENDOR}"

# ptpu vendors (e.g. sunrise) abort in torch at import when no device is
# visible (tangGetDeviceCount failed), so the build container must see /dev.
# Default DOCKER_RUN_FLAGS from build-config.yml run.vendors.<vendor> — the
# same single source verify-vllm-backend.sh reads — so CI and manual runs get
# the right flags without hardcoding them here. An explicit DOCKER_RUN_FLAGS
# env still wins. (pyyaml is required on the host anyway for configs.yaml.)
if [[ -z "${DOCKER_RUN_FLAGS:-}" ]]; then
    DOCKER_RUN_FLAGS=$(python3 -c "
import yaml
with open('${SCRIPT_DIR}/../../.github/build-config.yml') as f:
    config = yaml.safe_load(f)
vendor = '${VENDOR}'
vendor_config = config.get('run', {}).get('vendors', {}).get(vendor, {})
toolkit = vendor_config.get('toolkit', '')
raw = vendor_config.get('raw', '')
print(toolkit if toolkit else raw)
")
fi

# Outbound access on some runner nodes (the ascend ones) is proxy-only: the
# runner exports HTTP(S)_PROXY and nothing resolves without them — pip dies on
# NameResolutionError for both Aliyun and the internal index. Relay whatever the
# runner has, verbatim, into the steps that reach the network; the verify
# script relays the same set. no_proxy is passed as-is rather than extended:
# only the runner knows which endpoints are internal.
PROXY_ENV_ARGS=()
for _proxy_var in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY no_proxy NO_PROXY; do
    if [[ -n "${!_proxy_var:-}" ]]; then
        PROXY_ENV_ARGS+=(-e "${_proxy_var}")
    fi
done

CONTAINER="vllm-build-${VENDOR}-${BACKEND}"

# ── Clean up previous run ───────────────────────────────────────────────

docker rm -f "$CONTAINER" 2>/dev/null || true
# The build container writes as root into the bind mount; under /tmp's
# sticky bit a non-root runner cannot rm those files, so a stale work dir
# poisons the next run. Delete from inside the image (root) when it is
# available, then tolerate a leftover (the container may not be pullable
# on a first run). Same pattern as vllm-plugin-wheel.yml's cleanup step.
# Create the dir FIRST as the runner: docker auto-creates a missing
# bind-mount source as root, and a root-owned dir under /tmp's sticky bit
# is then neither rm-able nor mkdir-able by the runner (run 32265302280).
# The docker cleanup also chowns the (emptied) dir back to the runner so a
# stale root-owned dir from a crashed manual build self-heals.
mkdir -p "$WORK_DIR" 2>/dev/null || true
docker run --rm -v "${WORK_DIR}:/work" "$BUILD_IMAGE" \
    bash -c "rm -rf /work; chown -R $(id -u):$(id -g) /work" 2>/dev/null || true
rm -rf "$WORK_DIR" 2>/dev/null || true
mkdir -p "$WORK_DIR/output" "$WORK_DIR/cache"

# ── Copy repack files into work dir ─────────────────────────────────────

cp "$SCRIPT_DIR/../script/repack.py" "$SCRIPT_DIR/config.yaml" "$WORK_DIR/"

# ── Prepare source (host-side; empty mode only) ─────────────────────────
#
# standard mode downloads a prebuilt wheel, so it needs no source — skip this.
if [[ "$MODE" == "empty" ]]; then
    echo "==> Mode: empty (build from source)"
    SRC_TAR="vllm-${VLLM_VERSION}.tar.gz"
    SRC_URL="${FILESTORE}/vllm/vllm-${VLLM_VERSION}.tar.gz"
    echo "==> Downloading ${SRC_URL} …"
    curl -sL -o "${WORK_DIR}/${SRC_TAR}" "${SRC_URL}"
    mkdir -p "${WORK_DIR}/src" "${WORK_DIR}/empty"
    tar xzf "${WORK_DIR}/${SRC_TAR}" -C "${WORK_DIR}/src"
    mv "${WORK_DIR}/src/vllm-${VLLM_VERSION}" "${WORK_DIR}/src/vllm"
    rm "${WORK_DIR}/${SRC_TAR}"

    # Source patches, applied in two scopes: patches/*.patch is universal (the
    # wheel build it guards is the same for every version), patches/<version>/
    # is keyed to the tree it was generated against — hunks are `diff -u` from
    # the pristine tarball, so they only apply to that version and never need a
    # rebase on a bump. GNU patch ignores the license-header preamble before the
    # first `---` line. A hunk failing here means the source tarball drifted —
    # fail loudly rather than ship an unpatched wheel.
    if ! command -v patch >/dev/null 2>&1; then
        echo 'ERROR: patch(1) not found on host' >&2
        exit 1
    fi
    for p in "$SCRIPT_DIR"/patches/*.patch "$SCRIPT_DIR"/patches/"${VLLM_VERSION}"/*.patch; do
        [[ -e "${p}" ]] || continue
        echo "==> Applying $(basename "${p}") …"
        patch -d "${WORK_DIR}/src/vllm" -p1 < "${p}"
    done

    # The top-level wheel is tagged with this row's interpreter, not py3-any.
    # The build is only ever meant for one python: which backends need a cp310
    # wheel is already stated by wheel-platforms.yaml, and the row's backend
    # carries that python in configs.yaml. py3-none-any would let a backend on
    # another python sharing the vendor index resolve it — the exact leak that
    # put a 3.10-patched tree in front of 3.12 backends. cp310-none-any, not
    # cp310-cp310-any: nothing in the wheel claims an ABI (no compiled member).
    PYTHON_TAG=$(python3 -c "
import yaml
with open('${SCRIPT_DIR}/../../configs.yaml') as f:
    config = yaml.safe_load(f)
print('cp' + config['vendors']['${VENDOR}']['${BACKEND}']['python'].replace('.', ''))
")
    echo "==> Top-level wheel tag: ${PYTHON_TAG}-none-any (this row's python)"

    # Drop the upstream requires-python gate before the build. pip reads it from
    # pyproject.toml and refuses to build the wheel on an interpreter below the
    # floor (0.32.0 declares >=3.11, which kills the py3.10 backends' empty build
    # before anything compiles). The floor is upstream's packaging/QA pin, not a
    # runtime contract — the real floor is what the on-node verification says, same
    # reasoning as the repack-side strip (build-infra #1664). Removing the key, not
    # rewriting it, so no version is hard-coded here. A tree without the key is left
    # untouched (no key = no gate), so this is a no-op where upstream set no floor.
    PYPROJECT="${WORK_DIR}/src/vllm/pyproject.toml"
    if [[ -f "${PYPROJECT}" ]]; then
        echo "==> Dropping requires-python from pyproject.toml …"
        python3 - "${PYPROJECT}" <<'PY'
import re, sys
path = sys.argv[1]
text = open(path).read()
# The key lives under [project]; match the whole logical line (it is a single
# quoted string in vllm's pyproject, never a multi-line array).
new = re.sub(r'(?m)^\s*requires-python\s*=.*\n', '', text)
if new != text:
    open(path, "w").write(new)
    print("    removed requires-python")
else:
    print("    no requires-python key — nothing to drop")
PY
    fi
else
    echo "==> Mode: standard (pip download of the upstream prebuilt wheel)"
fi

# ── Start build container ───────────────────────────────────────────────

echo "==> Image:  ${BUILD_IMAGE}"
echo "==> vllm:   ${VLLM_VERSION}"
echo "==> Output: ${WORK_DIR}/output/"
echo ""

docker pull "$BUILD_IMAGE" > /dev/null 2>&1 || true

# Some vendor toolkits (e.g. enflame) already carry `--network host` in their
# run flags; adding it again makes docker abort with "network host is
# specified multiple times" (run 33592252375), so only inject it when the
# flags do not name a network.
if [[ " ${DOCKER_RUN_FLAGS:-} " != *" --network "* ]]; then
    DOCKER_RUN_FLAGS="${DOCKER_RUN_FLAGS:-} --network host"
fi

docker run -d --name "$CONTAINER" \
    -v "${WORK_DIR}:${WORK_DIR}" \
    ${DOCKER_RUN_FLAGS:-} \
    "${PROXY_ENV_ARGS[@]}" \
    "$BUILD_IMAGE" sleep infinity

# ── Build + repack ──────────────────────────────────────────────────────

if [[ "$MODE" == "empty" ]]; then
    # Build deps the runtime image lacks.
    docker exec "$CONTAINER" bash -c "
        pip install -i https://mirrors.aliyun.com/pypi/simple \
            'setuptools-scm>=8,<10' 'setuptools-rust>=1.9.0' wheel \
            > /dev/null 2>&1
    "

    docker exec "$CONTAINER" bash -c "
        set -e
        cd ${WORK_DIR}/src/vllm
        VLLM_TARGET_DEVICE=empty MAX_JOBS=\$(nproc) \
            pip wheel --no-build-isolation --no-deps -w ${WORK_DIR}/empty .
    "
else
    # standard: download the prebuilt wheel instead of building.
    docker exec "$CONTAINER" bash -c "
        set -e
        mkdir -p ${WORK_DIR}/empty
        pip download --no-deps --dest ${WORK_DIR}/empty \
            'vllm==${VLLM_VERSION}' \
            -i https://mirrors.aliyun.com/pypi/simple/
    "
fi

# repack reads the tag from wheel members: prebuilt keeps cp3xx, an empty build
# folds to py3-none-any — overridden by PYTHON_TAG so an empty build lands on
# this row's interpreter instead.
PYTHON_TAG_ARG=""
if [[ -n "${PYTHON_TAG}" ]]; then
    PYTHON_TAG_ARG="--python-tag ${PYTHON_TAG}"
fi
docker exec "$CONTAINER" bash -c "
    set -e
    echo '==> Repacking …'
    cd ${WORK_DIR}
    python3 ${WORK_DIR}/repack.py --extra-index "${REPACK_INDEX}" ${PYTHON_TAG_ARG} ${WORK_DIR}/empty/vllm-*.whl
"

# ── Report ──────────────────────────────────────────────────────────────

echo ""
echo "==> Done.  Output:"
ls -lh "$WORK_DIR/output/" | sed 's/^/  /'

# ── Upload (opt-in) ──────────────────────────────────────────────────────

# Runs on the host: WORK_DIR is bind-mounted, so the repacked wheels are
# already visible outside the container. Publishing to the vendor PyPI is
# outward-facing, so it only happens when --upload is passed.
#
# twine runs in the uploader image, not the host's python: a 22.04 node ships
# pkginfo 1.8, which cannot read the Metadata-Version 2.4 these wheels carry,
# and faking a twine install there means upgrading the host interpreter.
if [[ "$UPLOAD" == true ]]; then
    echo ""
    echo "==> Uploading to ${UPLOAD_REPO} …"
    # The uploader's credential contract is one "user:password" variable; these
    # are the two twine already understood, kept so a manual run need not learn
    # a new one.
    if [[ -z "${NEXUS_TOKEN:-}" && -n "${TWINE_USERNAME:-}" && -n "${TWINE_PASSWORD:-}" ]]; then
        export NEXUS_TOKEN="${TWINE_USERNAME}:${TWINE_PASSWORD}"
    fi
    WHEEL_UPLOAD_REPO="${UPLOAD_REPO}" \
    WHEEL_UPLOAD_PATHS="/wheels/*.whl" \
    WHEEL_UPLOAD_MOUNT="${WORK_DIR}/output:/wheels:ro" \
    bash "${SCRIPT_DIR}/../upload/upload-wheels.sh"
fi

echo ""
echo "Container kept: ${CONTAINER}"
echo "  docker rm -f ${CONTAINER}   # when done"
