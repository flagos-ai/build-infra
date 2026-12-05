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
"""Unit and container integration tests for scripts/sign-rpms.sh."""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIGN_SCRIPT = ROOT / "scripts" / "sign-rpms.sh"

# RPM v3/v4 signature header tags indicating a cryptographic PGP/RSA/DSA signature
# readable by both RPM 4.x (openEuler 24.03, RHEL 9) and RPM 6.x (Fedora 43).
CRYPTO_SIG_TAGS = {259, 267, 268, 1002, 1005}


def read_rpm_sig_tags(rpm_path: pathlib.Path) -> set[int]:
    """Parse the binary RPM signature header and return present tag IDs."""
    data = rpm_path.read_bytes()
    offset = 96
    if data[offset : offset + 3] != b"\x8e\xad\xe8":
        raise AssertionError(f"{rpm_path}: missing RPM signature header magic")
    nindex, _ = struct.unpack_from(">II", data, offset + 8)
    tags = set()
    for idx in range(nindex):
        tag, _, _, _ = struct.unpack_from(">IIII", data, offset + 16 + idx * 16)
        tags.add(tag)
    return tags


def generate_gpg_keypair(
    tmpdir: pathlib.Path, name: str, passphrase: str = "", bits: int = 4096
) -> tuple[str, str, str]:
    """Generate an RSA + SHA-256 keypair and return (priv_asc, pub_asc, key_fpr)."""
    gnupg = tmpdir / f"gnupg-{name}"
    gnupg.mkdir(mode=0o700)
    (gnupg / "gpg-agent.conf").write_text("allow-loopback-pinentry\n")
    protection = f"Passphrase: {passphrase}" if passphrase else "%no-protection"
    spec = "\n".join(
        [
            "Key-Type: RSA",
            f"Key-Length: {bits}",
            "Key-Usage: sign",
            f"Name-Real: FlagOS Test {name}",
            f"Name-Email: {name}@flagos.test",
            "Expire-Date: 1y",
            "Preferences: SHA512 SHA384 SHA256 AES256",
            protection,
            "%commit",
            "",
        ]
    )
    env = {**os.environ, "GNUPGHOME": str(gnupg)}
    try:
        subprocess.run(
            ["gpg", "--batch", "--pinentry-mode", "loopback", "--generate-key"],
            input=spec,
            text=True,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        colons = subprocess.run(
            ["gpg", "--batch", "--with-colons", "--list-secret-keys"],
            text=True,
            env=env,
            check=True,
            capture_output=True,
        ).stdout
        fpr = ""
        in_sec = False
        for line in colons.splitlines():
            parts = line.split(":")
            if parts[0] == "sec":
                in_sec = True
            elif in_sec and parts[0] == "fpr":
                fpr = parts[9]
                break
        if not fpr:
            raise RuntimeError("failed to read generated secret key fingerprint")

        export_cmd = ["gpg", "--batch", "--pinentry-mode", "loopback", "--armor"]
        if passphrase:
            export_cmd += ["--passphrase", passphrase]
        priv_asc = subprocess.run(
            [*export_cmd, "--export-secret-keys", fpr],
            text=True,
            env=env,
            check=True,
            capture_output=True,
        ).stdout
        pub_asc = subprocess.run(
            ["gpg", "--batch", "--armor", "--export", fpr],
            text=True,
            env=env,
            check=True,
            capture_output=True,
        ).stdout
        return priv_asc, pub_asc, fpr
    finally:
        subprocess.run(
            ["gpgconf", "--homedir", str(gnupg), "--kill", "gpg-agent"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )


def build_fixture_rpms(tmpdir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """Build a minimal unsigned binary RPM and SRPM using rpmbuild."""
    topdir = tmpdir / "rpmbuild"
    for sub in ("BUILD", "RPMS", "SOURCES", "SPECS", "SRPMS", "tmp", "rpmdb"):
        (topdir / sub).mkdir(parents=True)
    subprocess.run(["rpm", "--dbpath", str(topdir / "rpmdb"), "--initdb"], check=True)
    spec = topdir / "SPECS" / "fxsign.spec"
    spec.write_text(
        "\n".join(
            [
                "Name:           flagos-sign-fixture",
                "Version:        1.0.0",
                "Release:        1",
                "Summary:        Fixture package for RPM signing tests",
                "License:        Apache-2.0",
                "BuildArch:      noarch",
                "%description",
                "Fixture package for RPM signing tests.",
                "%install",
                "mkdir -p %{buildroot}/usr/share/flagos-sign-fixture",
                "echo ok > %{buildroot}/usr/share/flagos-sign-fixture/marker.txt",
                "%files",
                "/usr/share/flagos-sign-fixture/marker.txt",
                "",
            ]
        )
    )
    subprocess.run(
        [
            "rpmbuild",
            "--nodeps",
            # Force RPM v4 package format even on hosts where upstream rpmbuild 6.x
            # defaults %_rpmformat to 6, matching Fedora/RHEL/openEuler target builds.
            "--define", "_rpmformat 4",
            "--define", f"_topdir {topdir}",
            "--define", f"_tmppath {topdir / 'tmp'}",
            "--define", f"_dbpath {topdir / 'rpmdb'}",
            "-ba",
            str(spec),
        ],
        env={**os.environ, "HOME": str(tmpdir)},
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    bin_rpms = list((topdir / "RPMS").rglob("*.rpm"))
    src_rpms = list((topdir / "SRPMS").glob("*.src.rpm"))
    if len(bin_rpms) != 1 or len(src_rpms) != 1:
        raise RuntimeError(f"unexpected rpmbuild outputs: {bin_rpms}, {src_rpms}")
    return bin_rpms[0], src_rpms[0]


def verify_against_pubkey(tmpdir: pathlib.Path, rpm_path: pathlib.Path, pub_asc: str, tag: str) -> subprocess.CompletedProcess[str]:
    """Import pub_asc into a fresh rpmdb and run rpmkeys --checksig."""
    rpmdb = tmpdir / f"rpmdb-{tag}"
    rpmdb.mkdir()
    pub_file = tmpdir / f"pub-{tag}.asc"
    pub_file.write_text(pub_asc)
    subprocess.run(["rpm", "--dbpath", str(rpmdb), "--initdb"], check=True)
    subprocess.run(["rpmkeys", "--dbpath", str(rpmdb), "--import", str(pub_file)], check=True)
    return subprocess.run(
        ["rpmkeys", "--dbpath", str(rpmdb), "--checksig", str(rpm_path)],
        env={**os.environ, "LC_ALL": "C"},
        text=True,
        capture_output=True,
        check=False,
    )


class SignRpmsUnitTest(unittest.TestCase):
    RUN_DOCKER = False

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmpdir = pathlib.Path(cls._tmp.name)
        cls.unsigned_rpm, cls.src_rpm = build_fixture_rpms(cls.tmpdir)
        cls.priv_nopass, cls.pub_nopass, cls.fpr_nopass = generate_gpg_keypair(
            cls.tmpdir, "nopass", bits=3072
        )
        cls.priv_pass, cls.pub_pass, cls.fpr_pass = generate_gpg_keypair(
            cls.tmpdir, "withpass", passphrase="Correct-Horse-Battery-2026!"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _copy_unsigned(self, name: str) -> pathlib.Path:
        dst = self.tmpdir / f"{name}.noarch.rpm"
        shutil.copy2(self.unsigned_rpm, dst)
        return dst

    def test_rejects_missing_secret(self) -> None:
        rpm_copy = self._copy_unsigned("missing-secret")
        env = {k: v for k, v in os.environ.items() if k not in ("RPM_GPG_PRIVATE_KEY", "RPM_GPG_PASSPHRASE")}
        res = subprocess.run(
            ["bash", str(SIGN_SCRIPT), str(rpm_copy)],
            env=env,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("RPM_GPG_PRIVATE_KEY", res.stderr)

    def test_rejects_source_rpm(self) -> None:
        env = {**os.environ, "RPM_GPG_PRIVATE_KEY": self.priv_nopass}
        res = subprocess.run(
            ["bash", str(SIGN_SCRIPT), str(self.src_rpm)],
            env=env,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("source RPM", res.stderr)

    def test_signs_unencrypted_and_resigns_encrypted_key(self) -> None:
        rpm_copy = self._copy_unsigned("sign-cycle")
        self.assertEqual(read_rpm_sig_tags(rpm_copy) & CRYPTO_SIG_TAGS, set())

        # 1. Sign with unencrypted key.
        env_a = {**os.environ, "RPM_GPG_PRIVATE_KEY": self.priv_nopass, "RPM_GPG_PASSPHRASE": ""}
        res_a = subprocess.run(
            ["bash", str(SIGN_SCRIPT), str(rpm_copy)],
            env=env_a,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
        self.assertEqual(res_a.returncode, 0, msg=res_a.stderr)
        self.assertTrue(read_rpm_sig_tags(rpm_copy) & CRYPTO_SIG_TAGS)

        chk_a = verify_against_pubkey(self.tmpdir, rpm_copy, self.pub_nopass, "a-ok")
        self.assertEqual(chk_a.returncode, 0, msg=chk_a.stdout + chk_a.stderr)
        self.assertIn(": digests signatures OK", chk_a.stdout)

        chk_wrong_key = verify_against_pubkey(self.tmpdir, rpm_copy, self.pub_pass, "a-wrong")
        self.assertNotEqual(chk_wrong_key.returncode, 0)

        # 2. Reject wrong passphrase on encrypted key.
        env_bad = {
            **os.environ,
            "RPM_GPG_PRIVATE_KEY": self.priv_pass,
            "RPM_GPG_PASSPHRASE": "wrong-passphrase",
        }
        res_bad = subprocess.run(
            ["bash", str(SIGN_SCRIPT), str(rpm_copy)],
            env=env_bad,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(res_bad.returncode, 0)

        # 3. Re-sign in place with encrypted key and correct passphrase.
        env_b = {
            **os.environ,
            "RPM_GPG_PRIVATE_KEY": self.priv_pass,
            "RPM_GPG_PASSPHRASE": "Correct-Horse-Battery-2026!",
        }
        res_b = subprocess.run(
            ["bash", str(SIGN_SCRIPT), str(rpm_copy)],
            env=env_b,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
        self.assertEqual(res_b.returncode, 0, msg=res_b.stderr)
        chk_b = verify_against_pubkey(self.tmpdir, rpm_copy, self.pub_pass, "b-ok")
        self.assertEqual(chk_b.returncode, 0, msg=chk_b.stdout + chk_b.stderr)
        self.assertIn(": digests signatures OK", chk_b.stdout)

    def test_container_sign_and_multi_distro_dnf_gpgcheck(self) -> None:
        if not self.RUN_DOCKER:
            self.skipTest("--docker not enabled")

        work = self.tmpdir / "container-work"
        work.mkdir()
        signed_rpm = work / "signed-fixture.noarch.rpm"
        unsigned_rpm = work / "unsigned-fixture.noarch.rpm"
        pubkey_file = work / "flagos-apt-public-key.asc"
        shutil.copy2(self.unsigned_rpm, signed_rpm)
        shutil.copy2(self.unsigned_rpm, unsigned_rpm)
        pubkey_file.write_text(self.pub_pass)

        env = {
            **os.environ,
            "RPM_GPG_PRIVATE_KEY": self.priv_pass,
            "RPM_GPG_PASSPHRASE": "Correct-Horse-Battery-2026!",
        }
        res = subprocess.run(
            ["bash", str(SIGN_SCRIPT), "--container", "fedora:43", "signed-fixture.noarch.rpm"],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        # Ownership must remain the calling host UID:GID, not root:root.
        st = signed_rpm.stat()
        self.assertEqual((st.st_uid, st.st_gid), (os.getuid(), os.getgid()))

        # Counterexample: unsigned package MUST fail under gpgcheck=1 in fedora:43.
        bad_install = subprocess.run(
            [
                "docker", "run", "--rm", "-v", f"{work}:/pkg:ro", "fedora:43", "bash", "-c",
                "rpmkeys --import /pkg/flagos-apt-public-key.asc && "
                "dnf install -y --disablerepo='*' --setopt=gpgcheck=1 --setopt=localpkg_gpgcheck=1 /pkg/unsigned-fixture.noarch.rpm",
            ],
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(bad_install.returncode, 0, msg="unsigned RPM unexpectedly passed localpkg_gpgcheck=1")

        # Positive check across all 3 FlagOS RPM target distributions with localpkg_gpgcheck=1.
        for image in ("fedora:43", "openeuler/openeuler:24.03-lts", "rockylinux:9"):
            with self.subTest(image=image):
                ok_install = subprocess.run(
                    [
                        "docker", "run", "--rm", "-v", f"{work}:/pkg:ro", image, "bash", "-c",
                        "set -e; rpmkeys --import /pkg/flagos-apt-public-key.asc; "
                        "dnf install -y -q --disablerepo='*' --setopt=gpgcheck=1 --setopt=localpkg_gpgcheck=1 /pkg/signed-fixture.noarch.rpm; "
                        "rpm -q flagos-sign-fixture",
                    ],
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(ok_install.returncode, 0, msg=f"{image} failed:\n{ok_install.stdout}\n{ok_install.stderr}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true", help="also run fedora/openeuler/rocky9 container gpgcheck=1 tests")
    args, remaining = parser.parse_known_args()
    SignRpmsUnitTest.RUN_DOCKER = args.docker
    unittest.main(argv=[parser.prog, *remaining], verbosity=2)
