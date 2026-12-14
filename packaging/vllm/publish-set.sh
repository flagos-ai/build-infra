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
#
# Upload the repacked vllm wheel set to one Nexus PyPI repository, skipping the
# files the index already serves byte for byte.
#
# Usage: publish-set.sh <wheel-dir> <repository-url>
#
# The set is vllm's wheel plus the indirect deps it was repacked against
# (xgrammar, opencv-python-headless, compressed-tensors), and those names carry
# versions an earlier vllm build already published to the same index. Nexus
# answers a second upload of an existing name with 400 "cannot be updated", so
# a set upload that stops there can never be re-run — and twine's
# --skip-existing is warehouse-only (it refuses any other repository-url). A
# same-named file whose sha256 matches is the same artifact, so it is skipped;
# the same name with different bytes is a conflict and fails.

set -euo pipefail

[ "$#" -eq 2 ] || { echo "usage: $0 <wheel-dir> <repository-url>" >&2; exit 2; }
dir="$1"
repo="${2%/}"
PYTHON="${PYTHON:-/flagos/bin/python}"

py() { "$PYTHON" "$@"; }

for wheel in "$dir"/*.whl; do
    name="$(basename "$wheel")"
    # The project name as the index spells it in a simple path: PEP 503
    # normalisation, which is why a raw `compressed_tensors` page is a 404.
    project="$(printf '%s' "${name%%-*}" | tr '[:upper:]_.' '[:lower:]--')"
    sha="$(py - "$wheel" <<'PY'
import hashlib, sys
with open(sys.argv[1], "rb") as fh:
    print(hashlib.sha256(fh.read()).hexdigest())
PY
)"
    state="$(py - "${repo}/simple/${project}/" "$name" "$sha" <<'PY'
import sys, urllib.parse, urllib.request
try:
    page = urllib.request.urlopen(sys.argv[1], timeout=60).read().decode()
except urllib.error.HTTPError as exc:
    if exc.code == 404:      # the project has no files yet
        page = ""
    else:
        print(f"error: {sys.argv[1]}: {exc}", file=sys.stderr)
        raise SystemExit(2)
page = urllib.parse.unquote(page)
if sys.argv[3] in page:
    print("skip")
elif sys.argv[2] in page:
    print("conflict")
else:
    print("upload")
PY
)"
    case "$state" in
        skip)
            echo ">>> ${repo##*/}: ${name} is already there with these bytes"
            ;;
        upload)
            echo ">>> ${repo##*/}: ${name}"
            py -m twine upload --repository-url "${repo}/" --non-interactive "$wheel"
            ;;
        *)
            echo "error: ${repo##*/} serves a ${name} with other bytes" >&2
            exit 1
            ;;
    esac
done
