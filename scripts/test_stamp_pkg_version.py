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

"""Unit tests for scripts/stamp_pkg_version.py."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from stamp_pkg_version import (
    compute_deb_version,
    compute_rpm_version_release,
    main,
    select_release_version,
)


class StampPkgVersionTest(unittest.TestCase):
    def test_deb_revision_and_distro_suffix_handling(self) -> None:
        self.assertEqual(compute_deb_version("0.2.0-2", "v0.2.0"), "0.2.0-2")
        self.assertEqual(compute_deb_version("0.2.0-2+b1", "v0.2.0"), "0.2.0-2+b1")
        self.assertEqual(compute_deb_version("0.2.0-3+ubuntu24.04", "0.2.0"), "0.2.0-3")
        self.assertEqual(compute_deb_version("0.2.0-3+debian12", "0.2.0"), "0.2.0-3")
        self.assertEqual(compute_deb_version("0.2.0-3+openkylin2.0", "0.2.0"), "0.2.0-3")
        self.assertEqual(compute_deb_version("0.7.0+triton3.6-2", "0.7.0"), "0.7.0-1")
        self.assertEqual(compute_deb_version("0.2.0-2", "0.3.0"), "0.3.0-1")
        self.assertEqual(compute_deb_version("0.3.0-1", "v0.3.0-rc2.post1"), "0.3.0~rc2.post1-1")
        self.assertEqual(compute_deb_version("0.7.0-1", "0.7.0rc1"), "0.7.0~rc1-1")
        self.assertEqual(compute_deb_version("1.0-1", "1.0.rc1"), "1.0~rc1-1")
        self.assertEqual(compute_deb_version("0.3.0-1", "0.3.0~rc2.post1"), "0.3.0~rc2.post1-1")

    def test_rejects_revision_in_requested_deb_version(self) -> None:
        with self.assertRaises(ValueError):
            select_release_version("main", False, requested="0.2.0-3")
        with self.assertRaises(ValueError):
            select_release_version("main", False, requested="5.4.0-2", strict_pep440=True)

    def test_flaggems_strict_pep440_gate(self) -> None:
        rel, _ = select_release_version("v5.4.0-rc0.post1", True, strict_pep440=True)
        self.assertEqual(compute_deb_version("5.3.5-1", rel, strict_pep440=True), "5.4.0~rc0.post1-1")
        rel_dev, _ = select_release_version("main", False, requested="5.5.0.dev1", strict_pep440=True)
        deb_dev = compute_deb_version("5.4.0-1", rel_dev, strict_pep440=True)
        self.assertEqual(deb_dev, "5.5.0~~dev1-1")
        deb_a_dev = compute_deb_version("5.4.0-1", "5.5.0a1.dev1", strict_pep440=True)
        deb_a = compute_deb_version("5.4.0-1", "5.5.0a1", strict_pep440=True)
        deb_b = compute_deb_version("5.4.0-1", "5.5.0b1", strict_pep440=True)
        deb_rc = compute_deb_version("5.4.0-1", "5.5.0rc1", strict_pep440=True)
        chain = [deb_dev, deb_a_dev, deb_a, deb_b, deb_rc, "5.5.0-1"]
        for lo, hi in zip(chain, chain[1:]):
            subprocess.check_call(["dpkg", "--compare-versions", lo, "lt", hi])
        subprocess.check_call(["dpkg", "--compare-versions", "1.0~rc1-1", "lt", "1.0-1"])
        for deb_v, expected_w in ((deb_dev, "5.5.0.dev1"), (deb_a_dev, "5.5.0a1.dev1")):
            wheel_ver = re.sub(r"~", "", re.sub(r"~~dev", ".dev", deb_v.rsplit("-", 1)[0]))
            self.assertEqual(wheel_ver, expected_w)
        for bad in ("v5.3.0-rc0.1", "5.5.0-~rc1", "v5.4.0-exp"):
            with self.assertRaises(ValueError):
                select_release_version(bad, True, strict_pep440=True)
        # Non-version tag keeps existing changelog entry.
        self.assertIsNone(select_release_version("experiment-tag", True, strict_pep440=True))

    def test_rpm_release_preservation(self) -> None:
        self.assertEqual(
            compute_rpm_version_release("0.2.0", "2%{?dist}", "v0.2.0"),
            ("0.2.0", "2%{?dist}"),
        )
        self.assertEqual(
            compute_rpm_version_release("0.2.0", "2.post1%{?dist}", "v0.2.0.post2"),
            ("0.2.0", "2.post2%{?dist}"),
        )
        self.assertEqual(
            compute_rpm_version_release("0.2.0", "2%{?dist}", "v0.3.0-rc1.post1"),
            ("0.3.0", "0.rc1.post1%{?dist}"),
        )

    def test_cli_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clog = Path(tmp) / "changelog"
            clog.write_text("flagfft (0.2.0-2+debian12) unstable; urgency=medium\n\n  * Init.\n", encoding="utf-8")
            rc = main(["deb", str(clog), "--ref", "v0.2.0", "--is-tag", "true"])
            self.assertEqual(rc, 0)
            self.assertTrue(clog.read_text(encoding="utf-8").startswith("flagfft (0.2.0-2) unstable;"))

            rc_bad = main(["deb", str(clog), "--ref", "main", "--is-tag", "false", "--requested", "0.2.0-5"])
            self.assertEqual(rc_bad, 1)

            spec = Path(tmp) / "pkg.spec"
            spec.write_text("Name: pkg\nVersion: 0.2.0\nRelease: 3%{?dist}\n", encoding="utf-8")
            rc_rpm = main(["rpm", str(spec), "--ref", "v0.2.0.post1", "--is-tag", "true"])
            self.assertEqual(rc_rpm, 0)
            self.assertIn("Release: 3.post1%{?dist}", spec.read_text(encoding="utf-8"))

    def test_triton_tag_suffix_and_dev_ordering(self) -> None:
        rel, _ = select_release_version("0.8.0rc1+triton3.6", True)
        self.assertEqual(compute_deb_version("0.6.1-3", rel), "0.8.0~rc1-1")
        self.assertEqual(
            compute_rpm_version_release("0.6.1", "2%{?dist}", rel),
            ("0.8.0", "0.rc1%{?dist}"),
        )
        rel_ga, _ = select_release_version("0.8.0+triton3.6", True)
        self.assertEqual(compute_deb_version("0.8.0-2+ubuntu24.04", rel_ga), "0.8.0-2")
        self.assertEqual(
            compute_rpm_version_release("0.8.0", "2%{?dist}", rel_ga),
            ("0.8.0", "2%{?dist}"),
        )

        # Reject arbitrary local labels that are not Triton baseline tags.
        self.assertIsNone(select_release_version("0.8.0rc1+ubuntu24.04", True))
        with self.assertRaises(ValueError):
            select_release_version("main", False, requested="0.8.0rc1+ubuntu24.04")

        # Preserve Debian epoch and RPM base release across ~dev transitions and Release-before-Version specs.
        self.assertEqual(compute_deb_version("1:0.3.0-2", "v0.4.0"), "1:0.4.0-1")
        self.assertEqual(compute_deb_version("1:0.4.0-3+ubuntu24.04", "v0.4.0"), "1:0.4.0-3")
        subprocess.check_call(["dpkg", "--compare-versions", "1:0.3.0-2", "lt", compute_deb_version("1:0.3.0-2", "v0.4.0")])
        self.assertEqual(
            compute_rpm_version_release("1.0", "2.post1~dev1%{?dist}", "v1.0.post1"),
            ("1.0", "2.post1%{?dist}"),
        )
        with tempfile.TemporaryDirectory() as td:
            rev_spec = Path(td) / "rev.spec"
            rev_spec.write_text("Release: 1%{?dist}\nVersion: 0.1.0\n", encoding="utf-8")
            self.assertEqual(main(["rpm", str(rev_spec), "--ref", "v0.10.0rc1", "--is-tag", "true"]), 0)
            self.assertEqual(rev_spec.read_text(encoding="utf-8"), "Release: 0.rc1%{?dist}\nVersion: 0.10.0\n")

        # Dev pre-releases and FlagSparse downward overwrite (1.0.0 -> 0.4.0rc1 -> 0.4.0).
        self.assertEqual(compute_deb_version("1.0.0-1", "v0.4.0rc1"), "0.4.0~rc1-1")
        self.assertEqual(compute_deb_version("1.0.0-1", "v0.4.0"), "0.4.0-1")
        self.assertEqual(
            compute_rpm_version_release("1.0.0", "1%{?dist}", "v0.4.0rc1"),
            ("0.4.0", "0.rc1%{?dist}"),
        )
        self.assertEqual(
            compute_rpm_version_release("1.0.0", "1%{?dist}", "v0.4.0"),
            ("0.4.0", "1%{?dist}"),
        )

        deb_chain = [
            "0.3.0~rc2.post1-1",
            compute_deb_version("1.0.0-1", "0.4.0-dev1"),
            compute_deb_version("1.0.0-1", "0.4.0rc1.dev1"),
            compute_deb_version("1.0.0-1", "v0.4.0rc1"),
            compute_deb_version("1.0.0-1", "v0.4.0rc1.post1"),
            compute_deb_version("1.0.0-1", "v0.4.0"),
            compute_deb_version("1.0.0-1", "v0.4.0.post1.dev1"),
            compute_deb_version("1.0.0-1", "v0.4.0.post1"),
        ]
        for lo, hi in zip(deb_chain, deb_chain[1:]):
            subprocess.check_call(["dpkg", "--compare-versions", lo, "lt", hi])

        if shutil.which("rpm"):
            def rpm_evr(release_str: str) -> str:
                v, r = compute_rpm_version_release("1.0.0", "1%{?dist}", release_str)
                return f"{v}-{r.replace('%{?dist}', '.el9')}"

            rpm_chain = [
                "0.3.0-1.el9",
                rpm_evr("0.4.0-dev1"),
                rpm_evr("0.4.0rc1.dev1"),
                rpm_evr("v0.4.0rc1"),
                rpm_evr("v0.4.0rc1.post1"),
                rpm_evr("v0.4.0"),
                rpm_evr("v0.4.0.post1.dev1"),
                rpm_evr("v0.4.0.post1"),
            ]
            for lo, hi in zip(rpm_chain, rpm_chain[1:]):
                cmp_out = subprocess.check_output(
                    ["rpm", "--eval", f"%{{lua:print(rpm.vercmp('{lo}', '{hi}'))}}"],
                    text=True,
                ).strip()
                self.assertEqual(cmp_out, "-1", f"expected {lo} < {hi}, got {cmp_out}")

    def test_23_rc_candidates_fixture(self) -> None:
        # Representative 12 recipe-bearing 2.3 RC entries:
        # (name, tag, raw_deb, raw_spec_ver, raw_spec_rel, pep440, exp_deb, exp_rpm_ver, exp_rpm_rel)
        cases = [
            ("FlagTree", "0.8.0rc1+triton3.6", "0.6.1-3", "0.6.1", "2%{?dist}", False, "0.8.0~rc1-1", "0.8.0", "0.rc1%{?dist}"),
            ("flagtree-cpu", "v0.2.0rc1", "0.1.0-1", "0.1.0", "1%{?dist}", False, "0.2.0~rc1-1", "0.2.0", "0.rc1%{?dist}"),
            ("FlagCX", "v0.15.0rc1", "0.13.0-rc0.1-1", "0.8.0", "1%{?dist}", False, "0.15.0~rc1-1", "0.15.0", "0.rc1%{?dist}"),
            ("FlagGems", "v5.5.0rc1", "5.4.0-1", "5.4.0", "1%{?dist}", True, "5.5.0~rc1-1", "5.5.0", "0.rc1%{?dist}"),
            ("FlagFFT", "v0.3.0rc1", "0.2.0-2", "0.2.0", "2%{?dist}", False, "0.3.0~rc1-1", "0.3.0", "0.rc1%{?dist}"),
            ("FlagSparse", "v0.4.0rc1", "1.0.0-1", "1.0.0", "1%{?dist}", False, "0.4.0~rc1-1", "0.4.0", "0.rc1%{?dist}"),
            ("FlagDNN", "v0.4.0rc1", "0.3.0~rc2.post2-1", "0.3.0", "1%{?dist}", False, "0.4.0~rc1-1", "0.4.0", "0.rc1%{?dist}"),
            ("FlagBLAS", "v0.4.0rc1", "0.3.0-1", "0.3.0", "1%{?dist}", False, "0.4.0~rc1-1", "0.4.0", "0.rc1%{?dist}"),
            ("FlagTensor", "v0.4.0rc1", "0.3.0-1", "0.3.0", "1%{?dist}", False, "0.4.0~rc1-1", "0.4.0", "0.rc1%{?dist}"),
            ("FlagAttention", "v0.5.0rc1", "0.4.0-1", "0.4.0", "1%{?dist}", False, "0.5.0~rc1-1", "0.5.0", "0.rc1%{?dist}"),
            ("FlagAudio", "v0.4.0rc1", "0.1.0-1", "0.4.0", "1%{?dist}", False, "0.4.0~rc1-1", "0.4.0", "0.rc1%{?dist}"),
            ("FlagGems-sglang", "v0.2.0rc1", "0.1.0-1", "0.1.0", "1%{?dist}", False, "0.2.0~rc1-1", "0.2.0", "0.rc1%{?dist}"),
        ]
        for name, tag, raw_deb, raw_sv, raw_sr, pep, exp_deb, exp_rv, exp_rr in cases:
            with self.subTest(component=name):
                sel = select_release_version(tag, True, strict_pep440=pep)
                self.assertIsNotNone(sel)
                got_deb = compute_deb_version(raw_deb, sel[0], strict_pep440=pep)
                self.assertEqual(got_deb, exp_deb)
                ga_tag = re.sub(r"rc\d+", "", tag)
                ga_sel = select_release_version(ga_tag, True, strict_pep440=pep)
                self.assertIsNotNone(ga_sel)
                ga_deb = compute_deb_version(raw_deb, ga_sel[0], strict_pep440=pep)
                subprocess.check_call(["dpkg", "--compare-versions", got_deb, "lt", ga_deb])

                rpm_sel = select_release_version(tag, True, strict_pep440=False)
                self.assertIsNotNone(rpm_sel)
                got_rv, got_rr = compute_rpm_version_release(raw_sv, raw_sr, rpm_sel[0])
                self.assertEqual((got_rv, got_rr), (exp_rv, exp_rr))
                ga_rpm_sel = select_release_version(ga_tag, True, strict_pep440=False)
                self.assertIsNotNone(ga_rpm_sel)
                ga_rv, ga_rr = compute_rpm_version_release(raw_sv, raw_sr, ga_rpm_sel[0])
                if shutil.which("rpm"):
                    rc_evr = f"{got_rv}-{got_rr.replace('%{?dist}', '.fc43')}"
                    ga_evr = f"{ga_rv}-{ga_rr.replace('%{?dist}', '.fc43')}"
                    cmp_out = subprocess.check_output(
                        ["rpm", "--eval", f"%{{lua:print(rpm.vercmp('{rc_evr}', '{ga_evr}'))}}"],
                        text=True,
                    ).strip()
                    self.assertEqual(cmp_out, "-1")


if __name__ == "__main__":
    unittest.main()
