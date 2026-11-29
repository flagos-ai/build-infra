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
#
# Keep the GitHub Actions runner alive on a node without systemd.
#
# `svc.sh` only knows systemd and launchd, and a PAI-DSW pod has neither, so
# the runner needs its own restart loop. Run it under supervisord (see
# actions-runner.supervisor.conf) so it also comes back with the pod; nohup is
# the fallback when supervisord is unavailable.
#
# Install next to run.sh in the runner directory: it resolves its own location.

set -uo pipefail

RUNNER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIAG="${RUNNER_DIR}/_diag"
EVENT_LOG="${DIAG}/run-forever.log"
RUNNER_LOG="${DIAG}/run.sh.out"
LOCK="${RUNNER_DIR}/.run-forever.lock"
MIN_BACKOFF=5
MAX_BACKOFF=60

mkdir -p "${DIAG}"

# One loop per runner directory. A second copy registers the same agent twice
# and the two listeners steal each other's jobs.
exec 9>"${LOCK}"
if ! flock -n 9; then
    echo "another run-forever already holds ${LOCK}" >&2
    exit 0
fi

log() { printf '%s %s\n' "$(date -Is)" "$*" >>"${EVENT_LOG}"; }

child=""
stop() {
    log "stopping on signal"
    if [[ -n "${child}" ]] && kill -0 "${child}" 2>/dev/null; then
        kill -TERM "${child}" 2>/dev/null
        for _ in $(seq 1 30); do
            kill -0 "${child}" 2>/dev/null || break
            sleep 1
        done
        kill -KILL "${child}" 2>/dev/null
    fi
    exit 0
}
trap stop TERM INT

[[ -f "${RUNNER_LOG}" ]] && (( $(stat -c %s "${RUNNER_LOG}") > 100*1024*1024 )) && : >"${RUNNER_LOG}"

backoff=${MIN_BACKOFF}
while true; do
    log "starting run.sh"
    started=$(date +%s)
    "${RUNNER_DIR}/run.sh" >>"${RUNNER_LOG}" 2>&1 &
    child=$!
    wait "${child}"
    rc=$?
    child=""
    ran=$(( $(date +%s) - started ))
    # A run that lasted minutes was healthy; do not inherit its predecessor's
    # backoff after a crash-on-start.
    (( ran >= 300 )) && backoff=${MIN_BACKOFF}
    log "run.sh exited rc=${rc} after ${ran}s; restarting in ${backoff}s"
    sleep "${backoff}"
    (( backoff = backoff * 2 > MAX_BACKOFF ? MAX_BACKOFF : backoff * 2 ))
done
