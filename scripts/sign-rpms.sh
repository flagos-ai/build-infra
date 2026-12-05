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
# Sign binary .rpm packages in place with an OpenPGP secret key and verify the
# resulting package headers against an isolated RPM keyring before upload.
#
# Environment variables (secrets stay in env so they never appear in argv/ps):
#   RPM_GPG_PRIVATE_KEY  Required. ASCII-armored OpenPGP secret key.
#   RPM_GPG_PASSPHRASE   Optional. Passphrase unlocking RPM_GPG_PRIVATE_KEY.
#
# Usage:
#   scripts/sign-rpms.sh [--container IMAGE] FILE.rpm [FILE.rpm ...]

set -euo pipefail

die() {
  echo "::error::$*" >&2
  exit 1
}

usage() {
  cat >&2 <<'EOF'
usage: sign-rpms.sh [--container IMAGE] FILE.rpm [FILE.rpm ...]

Environment:
  RPM_GPG_PRIVATE_KEY   ASCII-armored OpenPGP secret key (required)
  RPM_GPG_PASSPHRASE    Secret key passphrase, if encrypted (optional)
EOF
  exit 2
}

# Re-invoke this script inside an ephemeral container (e.g. fedora:43) so
# signing uses modern rpmsign + rpm-sequoia policy without touching the runner.
run_in_container() {
  local image="$1"
  shift
  local work_root self_path rel
  local -a rel_files=()

  work_root="$(pwd -P)"
  self_path="$(realpath "${BASH_SOURCE[0]}")"

  for f in "$@"; do
    [ -f "$f" ] || die "RPM file not found: $f"
    rel="$(realpath "$f")"
    case "$rel" in
      "${work_root}/"*)
        rel_files+=("${rel#"${work_root}/"}")
        ;;
      *)
        die "RPM path '$f' must reside under current directory '${work_root}' in --container mode"
        ;;
    esac
  done

  docker run --rm \
    -e RPM_GPG_PRIVATE_KEY \
    -e RPM_GPG_PASSPHRASE \
    -v "${work_root}:/work" \
    -v "${self_path}:/sign-rpms.sh:ro" \
    -w /work \
    "${image}" \
    bash /sign-rpms.sh "${rel_files[@]}"
}

ensure_signing_tools() {
  if command -v gpg >/dev/null 2>&1 \
     && command -v rpmsign >/dev/null 2>&1 \
     && command -v rpmkeys >/dev/null 2>&1; then
    return 0
  fi

  if command -v dnf >/dev/null 2>&1; then
    dnf install -y -q rpm-sign gnupg2 >/dev/null
  elif command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq >/dev/null
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rpm gnupg >/dev/null
  fi

  command -v gpg >/dev/null 2>&1 || die "gpg is required to sign RPM packages"
  command -v rpmsign >/dev/null 2>&1 || die "rpmsign is required to sign RPM packages"
  command -v rpmkeys >/dev/null 2>&1 || die "rpmkeys is required to verify RPM signatures"
}

# Populate an isolated GNUPGHOME and return the primary/signing fingerprint.
setup_isolated_gnupg() {
  local gnupghome="$1"
  local passfile="$2"
  local pubkey="$3"

  install -d -m 0700 "${gnupghome}"
  cat > "${gnupghome}/gpg.conf" <<'EOF'
batch
yes
no-tty
pinentry-mode loopback
digest-algo SHA256
EOF
  cat > "${gnupghome}/gpg-agent.conf" <<'EOF'
allow-loopback-pinentry
EOF

  umask 077
  printf '%s' "${RPM_GPG_PASSPHRASE:-}" > "${passfile}"

  printf '%s\n' "${RPM_GPG_PRIVATE_KEY}" \
    | GNUPGHOME="${gnupghome}" gpg --batch --quiet --import

  local fpr
  fpr="$(GNUPGHOME="${gnupghome}" gpg --batch --with-colons --list-secret-keys \
    | awk -F: '$1 == "sec" { in_sec=1; next } in_sec && $1 == "fpr" { print $10; exit }')"
  [ -n "${fpr}" ] || die "RPM_GPG_PRIVATE_KEY did not yield a usable secret key"

  GNUPGHOME="${gnupghome}" gpg --batch --armor --export "${fpr}" > "${pubkey}"
  [ -s "${pubkey}" ] || die "failed to export public key for fingerprint ${fpr}"

  printf '%s\n' "${fpr}"
}

init_isolated_rpmdb() {
  local rpmdb="$1"
  local pubkey="$2"

  mkdir -p "${rpmdb}"
  rpm --dbpath "${rpmdb}" --initdb
  rpmkeys --dbpath "${rpmdb}" --import "${pubkey}" \
    || die "RPM keyring rejected the exported public key (check RSA/SHA-256 policy compliance)"
}

sign_and_verify_one() {
  local rpm_file="$1"
  local workdir="$2"
  local gnupghome="$3"
  local passfile="$4"
  local rpmdb="$5"
  local fpr="$6"

  [ -f "${rpm_file}" ] || die "RPM file not found: ${rpm_file}"
  case "${rpm_file}" in
    *.src.rpm) die "refusing to sign source RPM in binary publish flow: ${rpm_file}" ;;
  esac

  local owner extra_args
  local -a sign_flags=(--resign)
  owner="$(stat -c '%u:%g' "${rpm_file}")"
  extra_args="--batch --yes --no-tty --pinentry-mode loopback"
  if [ -s "${passfile}" ]; then
    extra_args="${extra_args} --passphrase-file ${passfile}"
  fi
  # RPM >= 6.0 emits v6-only OPENPGP tags on v6 packages unless --rpmv4 is
  # requested, and rejects --addsign when a legacy v4 signature already exists.
  if rpmsign --help 2>&1 | grep -q -- '--rpmv4'; then
    sign_flags+=(--rpmv4)
  fi

  GNUPGHOME="${gnupghome}" rpmsign "${sign_flags[@]}" \
    --define "_tmppath ${workdir}" \
    --define "_dbpath ${rpmdb}" \
    --define "_gpg_path ${gnupghome}" \
    --define "_gpg_name ${fpr}" \
    --define "_gpg_digest_algo sha256" \
    --define "_gpg_sign_cmd_extra_args ${extra_args}" \
    "${rpm_file}" </dev/null >/dev/null

  if [ "$(id -u)" -eq 0 ]; then
    chown "${owner}" "${rpm_file}"
  fi

  # `rpmkeys --checksig` exits 0 with "digests OK" on an unsigned package;
  # require "digests signatures OK" AND a non-empty PGP/RSA header tag.
  local check_out sig_tag
  check_out="$(LC_ALL=C rpmkeys --dbpath "${rpmdb}" --checksig "${rpm_file}")" \
    || die "signature check failed for ${rpm_file}: ${check_out:-unknown error}"
  case "${check_out}" in
    *": digests signatures OK") ;;
    *) die "package lacks a verified cryptographic signature (${check_out})" ;;
  esac

  sig_tag="$(LC_ALL=C rpm --dbpath "${rpmdb}" -qp \
    --qf '%{RSAHEADER:pgpsig}%{DSAHEADER:pgpsig}%{SIGPGP:pgpsig}%{SIGGPG:pgpsig}' "${rpm_file}")"
  if [ -z "${sig_tag}" ] || [ "${sig_tag}" = "(none)" ]; then
    die "no PGP/RSA signature header present in ${rpm_file}"
  fi

  echo "Signed and verified $(basename "${rpm_file}") (${sig_tag})"
}

main() {
  local container_image=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --container)
        [ $# -ge 2 ] || usage
        container_image="$2"
        shift 2
        ;;
      -h|--help)
        usage
        ;;
      --)
        shift
        break
        ;;
      -*)
        die "unknown option: $1"
        ;;
      *)
        break
        ;;
    esac
  done

  [ $# -gt 0 ] || usage
  if [ -z "${RPM_GPG_PRIVATE_KEY:-}" ]; then
    die "RPM_GPG_PRIVATE_KEY secret is empty or unset"
  fi

  if [ -n "${container_image}" ]; then
    run_in_container "${container_image}" "$@"
    return 0
  fi

  ensure_signing_tools

  local workdir gnupghome passfile pubkey rpmdb fpr
  workdir="$(mktemp -d)"
  chmod 0700 "${workdir}"
  gnupghome="${workdir}/gnupg"
  passfile="${workdir}/passphrase"
  pubkey="${workdir}/pubkey.asc"
  rpmdb="${workdir}/rpmdb"
  # shellcheck disable=SC2064
  trap "gpgconf --homedir '${gnupghome}' --kill gpg-agent >/dev/null 2>&1 || true; rm -rf '${workdir}'" EXIT

  fpr="$(setup_isolated_gnupg "${gnupghome}" "${passfile}" "${pubkey}")"
  init_isolated_rpmdb "${rpmdb}" "${pubkey}"

  echo "Signing $# RPM package(s) with key ${fpr}"
  local r
  for r in "$@"; do
    sign_and_verify_one "${r}" "${workdir}" "${gnupghome}" "${passfile}" "${rpmdb}" "${fpr}"
  done
}

main "$@"
