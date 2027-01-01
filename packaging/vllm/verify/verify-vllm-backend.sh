#!/bin/bash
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
# verify-vllm-backend.sh — Install and verify vllm on a specific backend
# ============================================================
#
# Usage:
#   ./verify-vllm-backend.sh <vendor-backend> [options]
#
# Examples:
#   ./verify-vllm-backend.sh mthreads-musa5.2.0
#   ./verify-vllm-backend.sh metax-maca3.7.2.1 --model /data/models/Qwen3-4B
#
# Prerequisites:
#   - Running on target node with hardware access
#   - Docker with runtime image access
#   - repacked vllm wheel already uploaded to vendor PyPI
#
# Steps:
#   1. Start runtime container with hardware access
#   2. Verify torch/triton/flaggems environment
#   3. Install repacked vllm (with +flagos suffix)
#   4. Verify torch version not overwritten
#   5. Install vllm-plugin-FL
#   6. Test vllm serve and inference
#
# --app-image <image>: instead of steps 3-5, verify a prebuilt
#   {host}/{app_prefix}/vllm{vllm_version}-{app_name}:{version}[-{plugin}] image
#   (built by the vllm-app-image workflow; {app_name} is the backend's
#   app-layer public name, not the backend key): the critical-package matrix
#   (torch/triton/flagtree/flag_gems/numpy, plus torch_npu on ascend) must be
#   identical to the runtime image's, and vllm + vllm_fl + flagcx.api must
#   import. The flagcx check reads the distribution out of the image rather
#   than the --flagcx-version argument — what shipped is the fact, the
#   argument is only what the dispatch asked for. No installs run; the serve
#   test (Step 6) still runs against the app image — a cell only earns ✅ by
#   returning a real completion.

set -euo pipefail

# ── Parse arguments ─────────────────────────────────────────────────────

VENDOR_BACKEND="${1:-}"
MODEL_PATH="${MODEL_PATH:-/data/models/Qwen/Qwen3-4B}"
VLLM_VERSION="${VLLM_VERSION:-0.24.0}"
PLUGIN_FL_VERSION="${PLUGIN_FL_VERSION:-}"
# flagcx wheel version baked into an app image. Empty = the image carries no
# flagcx distribution, which is the ordinary state of a backend with no wheel
# on its vendor index — so an empty value skips the check rather than failing
# it here.
FLAGCX_VERSION="${FLAGCX_VERSION:-}"
SKIP_SERVE=false
# Serve-test time budget in seconds, shared by the readiness poll window and
# the completion request. 1800s default because first-compile cold starts
# vary wildly by backend: cambricon ~250s, tsingmicro engine init alone was
# 899s + startup ≈ 18.5 min (docs/vllm-0.24.0/backends/tsingmicro.md §15).
SERVE_TIMEOUT=1800
APP_IMAGE=""
COMPILER=""
# Tensor-parallel size for the serve test. Empty = today's behaviour: the flag
# is not passed to `vllm serve` at all, so vLLM keeps its own default (TP1 for
# the matrix models) instead of being pinned to a value this script picked.
TP_SIZE=""
# Stack version driving the runtime image tag. Empty = read from the repo's
# own configs.yaml (REPO_ROOT below); explicit --stack-version = use exactly
# this version, for when the checkout is stale and you don't want to refresh.
STACK_VERSION=""
# The app image under test must carry the NATIVE vllm-plugin-FL wheel
# (vllm_fl._C compiled in). Set by the caller (vllm-app-image.yml) for the
# backends listed in packaging/vllm/plugin-build.yaml; the check asserts the
# extension imports AND registers weak_ref_tensor on CUDA, independent of the
# serve flags — the identity fallback a pure-python wheel installs is a strong
# reference that OOMs cudagraph capture (flagos-ai/build-infra#1428/#1431), and
# `--enforce-eager` in the default CMD hid that defect class entirely.
EXPECT_NATIVE_PLUGIN=false

shift || true
while [[ $# -gt 0 ]]; do
    case "$1" in
        --model) MODEL_PATH="$2"; shift 2 ;;
        --vllm-version) VLLM_VERSION="$2"; shift 2 ;;
        --plugin-fl-version) PLUGIN_FL_VERSION="$2"; shift 2 ;;
        --flagcx-version) FLAGCX_VERSION="$2"; shift 2 ;;
        --expect-native-plugin) EXPECT_NATIVE_PLUGIN=true; shift ;;
        --skip-serve) SKIP_SERVE=true; shift ;;
        --serve-timeout) SERVE_TIMEOUT="$2"; shift 2 ;;
        --app-image) APP_IMAGE="$2"; shift 2 ;;
        --compiler) COMPILER="$2"; shift 2 ;;
        --tensor-parallel-size) TP_SIZE="$2"; shift 2 ;;
        --stack-version) STACK_VERSION="$2"; shift 2 ;;
        --help)
            echo "Usage: $0 <vendor-backend> [options]"
            echo ""
            echo "Arguments:"
            echo "  vendor-backend     Vendor-backend combo (e.g., mthreads-musa5.2.0)"
            echo ""
            echo "Options:"
            echo "  --model <path>       Path to model for serve test"
            echo "  --vllm-version <ver> vLLM version to install (default: 0.24.0)"
            echo "  --plugin-fl-version <ver> vllm-plugin-FL wheel version (default: skip plugin)"
            echo "  --flagcx-version <ver> flagcx wheel version baked into the image (default: skip flagcx)"
            echo "  --expect-native-plugin Assert the app image carries the native vllm_fl._C"
            echo "                         extension (CUDA-registered weak_ref_tensor)"
            echo "  --skip-serve          Skip serve test, only install and verify imports"
            echo "  --serve-timeout <sec> Time budget for serve readiness + completion (default: 1800)"
            echo "  --app-image <image>   Verify a prebuilt vllm app image (matrix + import)"
            echo "  --compiler <c>        Compiler path to verify: flagtree | triton (default: runtime default)"
            echo "  --tensor-parallel-size <n> Tensor-parallel size for the serve test (default: vLLM's own, TP1)"
            echo "  --stack-version <ver> Stack version for the runtime image tag; default: read from the discovered configs.yaml"
            exit 0
            ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
done

if [[ -z "$VENDOR_BACKEND" ]]; then
    echo "Error: vendor-backend argument required"
    exit 1
fi

# Parse vendor and backend
VENDOR="${VENDOR_BACKEND%%-*}"
BACKEND="${VENDOR_BACKEND#*-}"

if [[ -n "$COMPILER" && "$COMPILER" != "flagtree" && "$COMPILER" != "triton" ]]; then
    echo "Error: --compiler must be 'flagtree' or 'triton' (got '$COMPILER')" >&2
    exit 1
fi

if ! [[ "$SERVE_TIMEOUT" =~ ^[0-9]+$ ]] || [[ "$SERVE_TIMEOUT" -lt 60 ]]; then
    echo "Error: --serve-timeout must be an integer ≥ 60 (got '$SERVE_TIMEOUT')" >&2
    exit 1
fi

if [[ -n "$TP_SIZE" ]] && { ! [[ "$TP_SIZE" =~ ^[0-9]+$ ]] || [[ "$TP_SIZE" -lt 1 ]]; }; then
    echo "Error: --tensor-parallel-size must be an integer ≥ 1 (got '$TP_SIZE')" >&2
    exit 1
fi

# ── Configuration ───────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Locate the repo root: this script lives at packaging/vllm/verify/ in the
# checkout, so the root is a FIXED relative path — never a walk-up search. A
# copy staged elsewhere (the old "sed SCRIPT_DIR" → /tmp pattern) resolves to
# a directory with no configs.yaml and fails loudly here, instead of silently
# picking up whatever configs.yaml happens to be nearby. (Three levels up:
# packaging/vllm/verify/ — the megatron verify script at the same depth uses
# the same ../../.. .)
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
if [[ ! -f "${REPO_ROOT}/configs.yaml" ]]; then
    echo "Error: configs.yaml not found at ${REPO_ROOT} (expected the repo root). Run this script from the repo checkout — do not stage it to /tmp." >&2
    exit 1
fi

# Read stack version from configs.yaml. Explicit --stack-version wins;
# otherwise it is read from ${REPO_ROOT}/configs.yaml — only correct if the
# checkout is fresh (refresh the node first). The source is echoed in the
# header so every log line shows which one drove the image tag.
if [[ -z "${STACK_VERSION}" ]]; then
    STACK_VERSION=$(python3 -c "
import yaml
with open('${REPO_ROOT}/configs.yaml') as f:
    print(yaml.safe_load(f)['version'])
")
    STACK_VERSION_SOURCE="${REPO_ROOT}/configs.yaml (discovered)"
else
    STACK_VERSION_SOURCE="--stack-version (explicit)"
fi

# Registry host and image prefixes come from .github/build-config.yml — the
# same file the app workflow builds its tags from, so the verifier cannot
# disagree with the builder about where an image lives. Nothing here is
# hardcoded: an app image may be retagged into another project (the SVT
# delivery copy) and the runtime prefix is not the app prefix.
REGISTRY_HOST=$(python3 -c "
import yaml
with open('${REPO_ROOT}/.github/build-config.yml') as f:
    print(yaml.safe_load(f)['registry']['host'])
")
RUNTIME_PREFIX=$(python3 -c "
import yaml
with open('${REPO_ROOT}/.github/build-config.yml') as f:
    print(yaml.safe_load(f)['registry']['prefixes']['runtime'])
")
RUNTIME_IMAGE="${REGISTRY_HOST}/${RUNTIME_PREFIX}/flagos-runtime-${VENDOR_BACKEND}:${STACK_VERSION}"
VENDOR_PYPI="https://resource.flagos.net/repository/flagos-pypi-${VENDOR}/simple"
ALIYUN_PYPI="https://mirrors.cloud.tencent.com/pypi/simple"
CONTAINER="vllm-verify-${VENDOR}-${BACKEND}"
APP_CONTAINER="vllm-app-verify-${VENDOR}-${BACKEND}"
# Which container the serve test (Step 6) runs against: the app image container
# in --app-image mode, the installed runtime container otherwise.
SERVE_CONTAINER="${CONTAINER}"
[[ -n "${APP_IMAGE}" ]] && SERVE_CONTAINER="${APP_CONTAINER}"
WORK_DIR="/tmp/vllm-verify-${VENDOR}-${BACKEND}-$$"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${GREEN}[INFO]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step() { echo -e "${BLUE}[STEP]${NC} $*"; }

# --compiler <flagtree|triton>: switch the in-container compiler for the runtime
# steps (env check + serve). The runtime's `compiler` bash function is sourced in
# every shell (BASH_ENV → /etc/profile.d/zz-flagos.sh); `compiler <name>` exports
# PYTHONPATH to the selected side dir and fails (rc 1) if that compiler is absent.
# Empty = leave the runtime's default compiler active.
COMPILER_GUARD=""
[[ -n "$COMPILER" ]] && COMPILER_GUARD="compiler ${COMPILER} || exit 1"

# Outbound access on some runner nodes is proxy-only: the runner exports
# HTTP(S)_PROXY and *nothing* resolves without them (pip dies on
# NameResolutionError for both the vendor index and Aliyun).
PROXY_ENV_ARGS=()
for _v in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; do
    if [[ -n "${!_v:-}" ]]; then PROXY_ENV_ARGS+=(-e "${_v}"); fi
done
if [[ ${#PROXY_ENV_ARGS[@]} -gt 0 ]]; then
    # no_proxy goes verbatim: only the runner knows which endpoints are
    # internal, and the vendor index (flagos.net) is on its host NO_PROXY.
    # Substituting loopback sent that index through the tunnel, whose CONNECT
    # got answered 500.
    _np="${no_proxy:-${NO_PROXY:-}}"
    if [[ -n "$_np" ]]; then
        _np_sanitized=""
        IFS=, read -ra _np_entries <<< "$_np"
        for _np_entry in "${_np_entries[@]}"; do
            [[ "$_np_entry" == ".tencent.com" ]] && continue
            _np_sanitized+="${_np_sanitized:+,}${_np_entry}"
        done
        PROXY_ENV_ARGS+=(-e "no_proxy=${_np_sanitized}" -e "NO_PROXY=${_np_sanitized}")
    fi
    PROXY_RELAY_DESC="relayed into install steps (no_proxy=${_np:-unset})"
else
    PROXY_RELAY_DESC="none in the runner env"
fi

# ── Print header ────────────────────────────────────────────────────────

echo "========================================"
echo "vLLM Backend Verification"
echo "========================================"
echo "Vendor-Backend:   ${VENDOR_BACKEND}"
echo "Runtime Image:    ${RUNTIME_IMAGE}"
echo "Stack Version:    ${STACK_VERSION} (${STACK_VERSION_SOURCE})"
echo "vLLM Version:     ${VLLM_VERSION}+flagos"
echo "Plugin Version:   ${PLUGIN_FL_VERSION:-<none requested>}"
if [[ -n "${APP_IMAGE}" ]]; then
    echo "App Image:        ${APP_IMAGE}"
fi
echo "Compiler:         ${COMPILER:-<runtime default>}"
echo "Model Path:       ${MODEL_PATH}"
echo "Proxy relay:      ${PROXY_RELAY_DESC}"
echo ""

# ── Cleanup function ────────────────────────────────────────────────────

cleanup() {
    echo ""
    log_info "Cleaning up containers..."
    docker rm -f "${CONTAINER}" 2>/dev/null || true
    docker rm -f "${APP_CONTAINER}" 2>/dev/null || true
}
trap cleanup EXIT

# ── Step 1: Start runtime container with hardware access ────────────────

log_step "Step 1: Starting runtime container"

mkdir -p "${WORK_DIR}"
docker rm -f "${CONTAINER}" 2>/dev/null || true

# Read device flags from build-config.yml (the single reader owns the
# toolkit-over-raw rule and the toolkit_cmd distinction).
RUN_FLAGS=$(python3 "${REPO_ROOT}/scripts/run_flags.py" "${VENDOR}")

# Some vendor toolkits (e.g. enflame) already carry `--network host` in their
# run flags; adding it again makes docker abort with "network host is
# specified multiple times", so only inject it when the flags do not name one.
if [[ " ${RUN_FLAGS} " != *" --network "* ]]; then
    RUN_FLAGS="${RUN_FLAGS} --network host"
fi

# Pick an idle accelerator before starting either container: the first card
# with no compute process (memory usage and utilization are reported only, and
# a vendor whose SMI cannot list compute processes is not filtered at all). The
# visibility env is spliced after RUN_FLAGS so Docker's last-wins -e override
# replaces the toolkit default in build-config.yml. The app container gets the
# same pin because it is the one that serves in --app-image mode.
DEVICE_ENV=()
_device_env_output=$(python3 "${REPO_ROOT}/scripts/select_idle_device.py" "${VENDOR}" --docker-env) || { _device_rc=$?; }
if [[ "${_device_rc:-0}" -ne 0 ]]; then
    log_error "No idle ${VENDOR} device available (no card without a compute process); refusing to start the verify container"
    exit 1
fi
while IFS= read -r _device_entry; do
    [[ -n "${_device_entry}" ]] || continue
    DEVICE_ENV+=(-e "${_device_entry}")
done <<< "${_device_env_output}"

if [[ ${#DEVICE_ENV[@]} -eq 0 ]]; then
    log_warn "${VENDOR} has no usable visibility environment variable; the selected device is not pinned in the container"
else
    log_info "Selected ${VENDOR} device: ${_device_env_output//$'\n'/ }"
fi

# The model mount is only needed for the serve test. Mount it read-only when
# the node has the model dir; the serve test (Step 6) exits 1 when it is absent
# rather than silently skipping.
MODEL_MOUNT=""
[[ -d "${MODEL_PATH}" ]] && MODEL_MOUNT="-v ${MODEL_PATH}:${MODEL_PATH}:ro"

docker run -d --name "${CONTAINER}" \
    ${RUN_FLAGS} \
    "${DEVICE_ENV[@]}" \
    -v "${WORK_DIR}:${WORK_DIR}" \
    ${MODEL_MOUNT} \
    "${RUNTIME_IMAGE}" \
    sleep infinity

log_info "Container started: ${CONTAINER}"

# ── App-image mode: verify a prebuilt vllm app image ─────────────────────
#
# Facility 2 (vllm-app-image.yml) verifies the built
# flagos-app/vllm{vllm_version}-{vendor}-{backend}:{version}[-{plugin}] image
# instead of installing
# from scratch: BEFORE snapshot from the runtime image, AFTER from the app
# image — the critical-package matrix (torch / torch_npu / triton /
# flag_gems / numpy) must match item by item, proving the single-step wheel
# installs baked into the image were inert. Then import vllm + vllm_fl on
# the app container. No install steps run; the serve test still runs against
# the app container.
if [[ -n "${APP_IMAGE}" ]]; then
    log_step "App-image mode: verifying ${APP_IMAGE}"

    docker rm -f "${APP_CONTAINER}" 2>/dev/null || true

    # torch_npu only exists on an NPU backend, so watching it everywhere
    # prints NOT_INSTALLED for 12 of 13 vendors — noise that reads as a
    # missing package. torch_npu is watched exactly where it can exist.
    WATCH_PKGS="torch triton flagtree flag_gems numpy"
    [[ "${VENDOR}" == "ascend" ]] && WATCH_PKGS="torch torch_npu triton flagtree flag_gems numpy"
    # flagcx is watched too but never diffed: it is the one package the app
    # image exists to *add*, so the runtime image has nothing to compare
    # against and the comparison would always report a change. It is asserted
    # on its own below instead.
    ADDED_PKGS="flagcx"
    # flagtree and triton are side dirs (/opt/flagtree, /opt/triton), not
    # site-packages distributions, so importlib.metadata cannot see either —
    # the old snapshot printed NOT_INSTALLED for both on every image. Their
    # versions come from the tree's own dist-info name; flagtree bundles
    # triton/ without a dist-info of its own, which is why the side dirs are
    # read separately rather than through the interpreter.
    snapshot() {
        local cid="$1" pkg ver dir
        shift
        for pkg in "$@"; do
            case "$pkg" in
                flagtree) dir=/opt/flagtree ;;
                triton)   dir=/opt/triton ;;
                *)        dir="" ;;
            esac
            if [[ -n "$dir" ]]; then
                # Any *.dist-info, not "${pkg}-*": FlagTree's daily line installs
                # per-backend names (flagtree_nvidia-<ver>) into the same tree.
                ver=$(docker exec "${cid}" bash -c \
                    "ls -d ${dir}/*.dist-info 2>/dev/null | head -1 | xargs -r basename | sed 's/\.dist-info\$//; s/^[^-]*-//'" \
                    2>/dev/null || true)
                [[ -n "$ver" ]] || ver="NOT_INSTALLED"
            else
                ver=$(docker exec "${cid}" python3 -c \
                    "import importlib.metadata as m; print(m.version('${pkg}'))" \
                    2>/dev/null || echo "NOT_INSTALLED")
            fi
            echo "${pkg}=${ver}"
        done
    }

    log_step "BEFORE snapshot (runtime image)"
    snapshot "${CONTAINER}" ${WATCH_PKGS} | tee "${WORK_DIR}/before.txt"

    docker run -d --name "${APP_CONTAINER}" \
        ${RUN_FLAGS} \
        "${DEVICE_ENV[@]}" \
        ${MODEL_MOUNT} \
        "${APP_IMAGE}" \
        sleep infinity
    log_info "App container started: ${APP_CONTAINER}"

    log_step "AFTER snapshot (app image)"
    snapshot "${APP_CONTAINER}" ${WATCH_PKGS} | tee "${WORK_DIR}/after.txt"
    # Recorded for the log, never diffed — see ADDED_PKGS above.
    snapshot "${APP_CONTAINER}" ${ADDED_PKGS}

    log_step "Comparing critical-package matrix"
    if diff -u "${WORK_DIR}/before.txt" "${WORK_DIR}/after.txt"; then
        log_info "✅ Matrix unchanged: the app image did not overwrite runtime packages"
    else
        log_error "❌ Matrix changed: the app image overwrote a runtime package"
        docker rm -f "${APP_CONTAINER}" 2>/dev/null || true
        exit 1
    fi

    log_step "Import check (vllm + vllm_fl)"
    # Report what actually shipped, not just "ok": the plugin commit and the
    # flaggems_vllm build are the two pins a vllm 0.32 image is judged by, and
    # neither was visible anywhere in the old output.
    if docker exec "${APP_CONTAINER}" bash -c '
        python3 - <<PY
import importlib.metadata as m
def v(p):
    try: return m.version(p)
    except Exception: return "ABSENT"
import vllm, vllm_fl
print("vllm", vllm.__version__)
print("vllm-plugin-fl", v("vllm-plugin-fl"))
print("flaggems_vllm", v("flaggems_vllm"))
PY'; then
        log_info "✅ vllm + vllm_fl import OK"
    else
        log_error "❌ import failed"
        docker rm -f "${APP_CONTAINER}" 2>/dev/null || true
        exit 1
    fi

    # Native-plugin gate: the issue's release check. A pure-python wheel has no
    # vllm_fl._C, so _C_ops_registry falls back to ("weak_ref_tensor", identity)
    # — a strong reference that leaks VRAM per captured graph until OOM. Assert
    # BOTH that the extension imports and that it registered its op on CUDA
    # (a .so that built but never dispatched would pass the import alone).
    #
    # One interpreter only: the op exists solely where the extension was loaded,
    # so a second `python3 -c` queries an empty dispatch table and fails a
    # correct image. The `bash -c` is what sources zz-flagos.sh, which puts the
    # compiler side dir (triton) on PYTHONPATH.
    if [[ "${EXPECT_NATIVE_PLUGIN}" == "true" ]]; then
        log_step "Native plugin check (vllm_fl._C weak_ref_tensor on CUDA)"
        if docker exec "${APP_CONTAINER}" bash -c '
            python3 -c "import vllm_fl._C, torch; d = torch._C._dispatch_dump(\"_C::weak_ref_tensor\"); print(d); import sys; sys.exit(0 if any(\"CUDA\" in line for line in d.splitlines()) else 1)"'; then
            log_info "✅ vllm_fl._C imports and registers weak_ref_tensor on CUDA"
        else
            log_error "❌ native plugin missing or weak_ref_tensor not CUDA-registered"
            docker rm -f "${APP_CONTAINER}" 2>/dev/null || true
            exit 1
        fi
    fi

    log_step "Import check (flagcx)"
    # flagcx.api, not the package root: the symbols the plugin needs live in
    # the api submodule, and version() must resolve too — a bare `.so`, or a
    # src-tree symlink on the path, satisfies the import while leaving no
    # distribution metadata behind.
    #
    # The check is driven by what the IMAGE carries, not by --flagcx-version:
    # that argument is only what the dispatch asked for, and a missing one made
    # the old gated form skip the check on images that did ship flagcx (nvidia
    # 0.32 does, and the log said "skipping"). A present distribution is always
    # asserted to import; an absent one is only an error when the dispatch
    # explicitly expected one.
    flagcx_ver=$(docker exec "${APP_CONTAINER}" python3 -c \
        'import importlib.metadata as m; print(m.version("flagcx"))' 2>/dev/null || true)
    if [[ -n "${flagcx_ver}" ]]; then
        if docker exec "${APP_CONTAINER}" bash -c \
            'python3 -c "import flagcx.api; print(\"flagcx.api ok\")"'; then
            log_info "✅ flagcx ${flagcx_ver} present, flagcx.api imports OK"
        else
            log_error "❌ flagcx ${flagcx_ver} present but flagcx.api failed to import"
            docker rm -f "${APP_CONTAINER}" 2>/dev/null || true
            exit 1
        fi
    elif [[ -n "${FLAGCX_VERSION}" ]]; then
        log_error "❌ --flagcx-version ${FLAGCX_VERSION} was requested but the image carries no flagcx distribution"
        docker rm -f "${APP_CONTAINER}" 2>/dev/null || true
        exit 1
    else
        log_info "flagcx not in this image (no wheel on this vendor index) — not applicable"
    fi

    log_info "App-image import check PASSED — proceeding to serve test (Step 6)"
fi

# ── Step 2: Verify runtime environment ──────────────────────────────────

log_step "Step 2: Verifying runtime environment"

docker exec "${CONTAINER}" bash -c "
    ${COMPILER_GUARD}
    echo '--- Python ---'
    python3 --version

    echo ''
    echo '--- Torch ---'
    python3 -c 'import torch; print(f\"torch: {torch.__version__}\")'

    echo ''
    echo '--- NumPy ---'
    python3 -c 'import numpy; print(f\"numpy: {numpy.__version__}\")'

    echo ''
    echo '--- Triton ---'
    # Two different numbers are both correct here and the bare word "triton"
    # named neither: the ACTIVE import resolves through whichever compiler side
    # dir is on PYTHONPATH (flagtree by default, which bundles its own triton
    # tree and has no dist-info of its own), while /opt/triton is the vendor
    # Triton install. Label both so one log line cannot be read as the other.
    python3 -c 'import triton; print(f\"triton (active import): {triton.__version__}\")'
    if [ -d /opt/triton/triton ]; then
        _tv=\$(ls -d /opt/triton/*.dist-info 2>/dev/null | head -1 | xargs -r basename | sed 's/\.dist-info\$//; s/^[^-]*-//')
        echo \"triton (side dir /opt/triton): \${_tv:-unknown}\"
    else
        echo 'triton (side dir /opt/triton): not installed'
    fi

    echo ''
    echo '--- FlagGems ---'
    python3 -c 'import flag_gems; print(f\"flag_gems: {flag_gems.__version__}\")'

    echo ''
    echo '--- Device availability ---'
    case '${VENDOR}' in
        nvidia)
            # One line per GPU, not the full nvidia-smi table: the verifier
            # needs [are the devices free and how much memory is left], and a
            # 30-line ASCII table buries that in the log.
            # { cmd || echo } | head, not cmd | head || echo: the container's
            # bash -c has no pipefail, so the pipeline's status is head's and a
            # failing smi would print nothing instead of saying it failed.
            { nvidia-smi --query-gpu=index,name,memory.used,memory.total \
                --format=csv,noheader 2>/dev/null || echo 'nvidia-smi not available'; } \
                | sed 's/^/  gpu /'
            ;;
        mthreads)
            # Plain invocation piped through head, not a -L/-q flag: the flags
            # differ per vendor tool and an unsupported one exits nonzero,
            # which would report a working tool as missing.
            { mthreads-gmi 2>/dev/null || echo 'mthreads-gmi not available'; } | head -12
            ;;
        metax)
            { mx-smi 2>/dev/null || echo 'mx-smi not available'; } | head -12
            ;;
        hygon)
            { hy-smi 2>/dev/null || echo 'hy-smi not available'; } | head -12
            ;;
        iluvatar)
            { ixsmi 2>/dev/null || echo 'ixsmi not available'; } | head -12
            ;;
        tsingmicro)
            { tsm_smi 2>/dev/null || echo 'tsm_smi not available'; } | head -12
            ;;
        ascend)
            # A die held by another container is the one ascend failure that
            # does not look like one: the driver warns on stderr, device_count
            # collapses to 0, and serve dies much later with an EngineCore
            # traceback that names nothing. Report both here, where an empty
            # count reads unambiguously as \"not ours to use\".
            { npu-smi info 2>&1 || echo 'npu-smi not available'; } | head -8
            python3 -c 'import torch, torch_npu; print(f\"torch.npu device_count: {torch.npu.device_count()}\")' 2>&1 | tail -3 || true
            ;;
    esac
"

# ── Steps 3-5: install vllm + plugin into the RUNTIME container ─────────
#
# From-scratch path only. In --app-image mode these installs are already baked
# into the image and were verified by the matrix diff above, so they are
# skipped; Step 6 (serve) still runs against the app image.
if [[ -z "${APP_IMAGE}" ]]; then

# ── Step 3: Install repacked vllm ───────────────────────────────────────

log_step "Step 3: Installing repacked vllm"

# Install vllm+flagos from the vendor PyPI (primary), with Aliyun as
# fallback.  All repacked wheels (vllm + xgrammar + compressed-tensors +
# opencv-python-headless, all carrying the +flagos suffix) live on the
# vendor index alongside that backend's torch/flag_gems; everything else
# resolves from Aliyun.  opencv's numpy declaration is stripped in the
# repacked wheel, so a single-step install with a pinned numpy no longer
# hits ResolutionImpossible.
docker exec "${PROXY_ENV_ARGS[@]}" "${CONTAINER}" bash -c "
    pip install \
        --index-url '${VENDOR_PYPI}' \
        --extra-index-url '${ALIYUN_PYPI}' \
        'vllm==${VLLM_VERSION}+flagos'
"

log_info "vllm installed:"
docker exec "${CONTAINER}" pip show vllm | grep -E "^(Name|Version|Location)"

# ── Step 4: Verify torch not overwritten ────────────────────────────────

log_step "Step 4: Verifying torch version"

docker exec "${CONTAINER}" bash -c "
    TORCH_VER=\$(python3 -c 'import torch; print(torch.__version__)')
    echo \"Torch version: \${TORCH_VER}\"

    case '${VENDOR}' in
        mthreads)
            if [[ \"\${TORCH_VER}\" == *musa* ]]; then
                echo '✅ Torch is vendor version (+musa)'
            else
                echo '❌ ERROR: Torch overwritten! Expected +musa suffix'
                exit 1
            fi
            ;;
        metax)
            if [[ \"\${TORCH_VER}\" == *metax* ]]; then
                echo '✅ Torch is vendor version (+metax)'
            else
                echo '❌ ERROR: Torch overwritten! Expected +metax suffix'
                exit 1
            fi
            ;;
        nvidia)
            if [[ \"\${TORCH_VER}\" == *cu* ]]; then
                echo '✅ Torch is CUDA version'
            else
                echo '❌ ERROR: Torch overwritten! Expected +cuXXX suffix'
                exit 1
            fi
            ;;
        tsingmicro)
            if [[ \"\${TORCH_VER}\" == *+cpu* ]]; then
                echo '✅ Torch is vendor version (+cpu)'
            else
                echo '❌ ERROR: Torch overwritten! Expected +cpu suffix'
                exit 1
            fi
            ;;
        *)
            echo '⚠️  Manual verification needed for vendor: ${VENDOR}'
            ;;
    esac
"

# ── Step 5: Install vllm-plugin-FL (wheel) ──────────────────────────────

log_step "Step 5: Installing vllm-plugin-FL"

if [[ -z "${PLUGIN_FL_VERSION}" ]]; then
    log_warn "No --plugin-fl-version given; skipping plugin install"
    log_warn "Pass --plugin-fl-version <version> to install the audited plugin wheel"
else
    # Clean single-step install from the vendor PyPI, same index pair as
    # vllm. The wheel's Requires-Dist is audited to be empty of the runtime's
    # critical packages (packaging/script/audit-deps.py), so pip has no reason
    # to touch the baked torch/triton/flag_gems matrix.
    docker exec "${PROXY_ENV_ARGS[@]}" "${CONTAINER}" bash -c "
        pip install \
            --index-url '${VENDOR_PYPI}' \
            --extra-index-url '${ALIYUN_PYPI}' \
            'vllm-plugin-fl==${PLUGIN_FL_VERSION}'

        echo ''
        echo 'Plugin installed:'
        pip show vllm-plugin-fl | grep -E '^(Name|Version|Location)'
    "
fi

fi

# ── Step 6: Test vllm serve (real completion required) ───────────────────

if [[ "$SKIP_SERVE" == true ]]; then
    log_info "Step 6: Skipping serve test (--skip-serve — manual debugging only)"
else
    log_step "Step 6: Testing vllm serve (real completion required)"

    if [[ ! -d "$MODEL_PATH" ]]; then
        log_error "Model not found at: $MODEL_PATH"
        log_error "A serve test needs a real model — refusing to skip. Set MODEL_PATH"
        log_error "(or pass --skip-serve for manual debugging only)."
        exit 1
    fi

    log_info "Starting vllm serve on ${SERVE_CONTAINER} (this may take several minutes)..."

    # A decode that actually answers "The capital of France is" names Paris.
    # Broken decodes (mojibake / sampling corruption — e.g. enflame served
    # under the wrong compiler, 2026-09-03) still return HTTP 200 + non-empty
    # text, so a status check alone lets garbage pass as a ✅. Assert the
    # anchor for the matrix model; custom-model runs (mthreads-4.3.6 serves a
    # DeepSeek model, no Qwen3-4B) opt out so they do not false-fail.
    EXPECT_ANCHOR=""
    MAX_TOKENS=16
    PROMPT_TEXT="The capital of France is"
    case "$MODEL_PATH" in
        *Qwen3-4B*)
            EXPECT_ANCHOR="Paris"
            # Qwen3-4B can spend its opening completion tokens on a natural-
            # language analysis preamble before emitting the answer (observed
            # on tsingmicro as "<|start_of_sentence|>Okay, so I need to figure
            # out how"). At 16 tokens that cut off before "Paris"; leave room
            # for the preamble while still stopping at EOS.
            MAX_TOKENS=512
            ;;
    esac

    # Empty TP_SIZE must leave the serve command line untouched rather than
    # expand to a `--tensor-parallel-size 1` this script invented: the meaning
    # of a TP>1 run is that it differs from the default run in this flag alone.
    TP_ARG=""
    [[ -n "$TP_SIZE" ]] && TP_ARG="--tensor-parallel-size ${TP_SIZE}"

    docker exec "${SERVE_CONTAINER}" bash -c "
        ${COMPILER_GUARD}
        export VLLM_PLUGINS=fl
        export VLLM_FL_DISPATCH_DEBUG=1
        export SERVE_TIMEOUT=${SERVE_TIMEOUT}

        echo ''
        echo 'Starting serve...'
        vllm serve '${MODEL_PATH}' \
            --port 8031 \
            --gpu-memory-utilization 0.4 \
            --enforce-eager \
            --trust-remote-code \
            --max-model-len 2048 \
            ${TP_ARG} \
            > /tmp/vllm-serve.log 2>&1 &

        SERVE_PID=\$!
        # Poll the log for readiness (up to SERVE_TIMEOUT). First-compile
        # warmup varies wildly by backend — cambricon MLU590 Qwen3-4B warmup
        # + kv-cache profile took 249.9s on a clean node, tsingmicro engine
        # init alone was 899s + startup ≈ 18.5 min cold (docs/
        # vllm-0.24.0/backends/tsingmicro.md §15) — so the window is
        # configurable via --serve-timeout (default 1800s).
        echo 'Waiting for serve to become ready...'
        ready=0
        for i in \$(seq 1 \$((SERVE_TIMEOUT / 5))); do
            if ! kill -0 \${SERVE_PID} 2>/dev/null; then
                echo 'serve process exited during startup'
                break
            fi
            if grep -qE 'Application startup complete|Uvicorn running' /tmp/vllm-serve.log 2>/dev/null; then
                ready=1
                echo \"serve ready after ~\$((i*5))s\"
                break
            fi
            sleep 5
        done
        if [ \"\$ready\" != \"1\" ]; then
            # The APIServer prefixes every line it writes with its own pid and
            # emits its summary last, so a plain tail shows only
            # '(APIServer pid=N) Engine core initialization failed. See root
            # cause above.' — which names nothing. The root cause belongs to
            # the EngineCore child and sits earlier in the log. Dump the error
            # boundary and the child's own lines, then a tail wide enough to
            # have contained them anyway.
            echo 'serve did not become ready in time.'
            echo '--- first error boundary (line numbers) ---'
            grep -nE 'Traceback|Error|ERROR|assert|Failed|failed|RuntimeError|Engine core' /tmp/vllm-serve.log 2>/dev/null | head -30 || true
            echo '--- EngineCore child output ---'
            grep -E 'EngineCore' /tmp/vllm-serve.log 2>/dev/null | tail -60 || true
            echo '--- last 120 lines ---'
            tail -120 /tmp/vllm-serve.log 2>/dev/null || true
            kill \${SERVE_PID} 2>/dev/null || true
            exit 1
        fi

        echo ''
        echo 'Sending test request: POST /v1/completions'
        echo \"  prompt: '${PROMPT_TEXT}'  max_tokens: ${MAX_TOKENS}  temperature: 0\"
        echo \"  expected anchor: ${EXPECT_ANCHOR:-<none>}\"
        python3 - <<PY
import json, urllib.request, sys
prompt = '''${PROMPT_TEXT}'''
req = urllib.request.Request(
    'http://127.0.0.1:8031/v1/completions',
    data=json.dumps({'prompt': prompt, 'max_tokens': ${MAX_TOKENS}, 'temperature': 0}).encode(),
    headers={'Content-Type': 'application/json'},
)
try:
    # First request on a cold serve compiles triton kernels per-shape — on
    # cambricon MLU590 that runs ~60s+ (docs/vllm-0.20.2/backends/cambricon.md
    # §2.7: 60s curl timed out, 300s returned). SERVE_TIMEOUT leaves headroom
    # on a shared node and on slow-cold-start backends (tsingmicro §15).
    with urllib.request.urlopen(req, timeout=$SERVE_TIMEOUT) as resp:
        status, body = resp.status, json.loads(resp.read())
except Exception as e:
    print('request failed:', e)
    sys.exit(1)
text = (body.get('choices') or [{}])[0].get('text') or ''
if status != 200 or not text:
    print('no completion: status=%s body=%r' % (status, body))
    sys.exit(1)
expect = \"${EXPECT_ANCHOR}\"
if expect and expect not in text:
    print('completion failed semantic check: expected %r in text %r' % (expect, text))
    sys.exit(1)
print('completion returned (status=%s): %r' % (status, text))
PY

        rc=\$?
        kill \${SERVE_PID} 2>/dev/null || true
        exit \$rc
    "
fi

# ── Summary ─────────────────────────────────────────────────────────────

echo ""
echo "========================================"
echo "Verification Summary"
echo "========================================"
echo "Backend:          ${VENDOR_BACKEND}"
echo "vLLM Version:     ${VLLM_VERSION}+flagos"
echo "Compiler:         ${COMPILER:-<runtime default>}"
echo "Container:        ${SERVE_CONTAINER}"
echo ""
echo "Status:"
# Report the pins the image is judged by, including the two side-dir
# compilers (invisible to importlib.metadata) and the plugin's own dependency
# (flaggems_vllm) — the old summary printed three lines and none of them said
# which plugin commit had actually been verified.
docker exec "${SERVE_CONTAINER}" bash -c '
# printf-padded rows so the column lines up for every label length.
row() { printf "%-16s %s\n" "$1:" "$2"; }
dist() { python3 -c "import importlib.metadata as m; print(m.version(\"$1\"))" 2>/dev/null || echo ABSENT; }
ver() { python3 -c "import $1; print($1.__version__)" 2>/dev/null || echo FAILED; }
# Side dirs have no site-packages dist-info: read the version off the tree.
sidelib() {
    local d
    d=$(ls -d "$1"/*.dist-info 2>/dev/null | head -1)
    if [ -n "$d" ]; then basename "$d" .dist-info | sed "s/^[^-]*-//"; else echo NOT_INSTALLED; fi
}
row vllm "$(ver vllm)"
row torch "$(ver torch)"
row numpy "$(ver numpy)"
row flag_gems "$(ver flag_gems)"
# Labelled apart for the same reason as the Step 2 block: the active triton
# import and the /opt/triton side dir are different builds, and an unlabelled
# "triton:" row reads as whichever the reader assumed.
row "flagtree" "$(sidelib /opt/flagtree)"
row "triton (side)" "$(sidelib /opt/triton)"
row vllm-plugin-fl "$(dist vllm-plugin-fl)"
row flaggems_vllm "$(dist flaggems_vllm)"
row flagcx "$(dist flagcx)"
'
echo ""
echo "To debug:"
echo "  docker exec -it ${SERVE_CONTAINER} bash"
echo ""
