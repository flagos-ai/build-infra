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

"""Unit tests for packaging/flagcx/debian/changelog.sh."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parent / "debian" / "changelog.sh"


class FlagCXChangelogTest(unittest.TestCase):
    def _seed_repo(self, root: Path) -> None:
        subprocess.check_call(["git", "init", "-q", "-b", "main"], cwd=root)
        subprocess.check_call(["git", "config", "user.name", "Test"], cwd=root)
        subprocess.check_call(["git", "config", "user.email", "test@example.com"], cwd=root)
        subprocess.check_call(["git", "config", "commit.gpgsign", "false"], cwd=root)
        subprocess.check_call(["git", "config", "tag.gpgSign", "false"], cwd=root)

        commits = (
            ("init", "2026-01-01T00:00:00Z", "v0.1.0", True),
            ("rc0", "2026-08-01T00:00:00Z", "v0.13.0-rc0.1", False),
            ("rc2", "2026-09-25T00:00:00Z", "v0.14.0-rc2.post2", True),
            ("ga", "2026-10-01T00:00:00Z", "v0.14.0", True),
            ("patch", "2026-11-15T00:00:00Z", "v0.14.1", False),
            ("dev0", "2026-12-01T00:00:00Z", "v0.15.0.dev0", True),
            ("head", "2026-12-05T00:00:00Z", None, False),
        )
        for msg, dt, tag, annotated in commits:
            env = {**os.environ, "GIT_AUTHOR_DATE": dt, "GIT_COMMITTER_DATE": dt}
            (root / "file.txt").write_text(f"{msg}\n", encoding="utf-8")
            subprocess.check_call(["git", "add", "file.txt"], cwd=root, env=env)
            subprocess.check_call(["git", "commit", "-q", "-m", f"feat: {msg}"], cwd=root, env=env)
            if tag:
                cmd = ["git", "tag", "-a", tag, "-m", tag] if annotated else ["git", "tag", tag]
                subprocess.check_call(cmd, cwd=root, env=env)
        (root / "debian").mkdir()

    def test_release_tag_ignores_newer_unmerged_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            self._seed_repo(repo)
            subprocess.check_call(["git", "checkout", "-q", "v0.14.0"], cwd=repo)
            subprocess.check_call(
                ["bash", str(SCRIPT), "libflagcx-ascend-cann9.0.0", "debian/changelog"],
                cwd=repo,
            )
            body = (repo / "debian" / "changelog").read_text(encoding="utf-8")
            self.assertTrue(
                body.startswith("libflagcx-ascend-cann9.0.0 (0.14.0-1) unstable; urgency=medium")
            )
            self.assertNotIn("0.14.1-1", body)
            self.assertNotIn("0.15.0", body)

    def test_dev_tag_maps_below_prerelease_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            self._seed_repo(repo)
            subprocess.check_call(["git", "checkout", "-q", "main"], cwd=repo)
            subprocess.check_call(
                ["bash", str(SCRIPT), "libflagcx-ascend-cann9.0.0", "debian/changelog"],
                cwd=repo,
            )
            body = (repo / "debian" / "changelog").read_text(encoding="utf-8")
            self.assertTrue(
                body.startswith("libflagcx-ascend-cann9.0.0 (0.15.0~~dev0-1) unstable; urgency=medium")
            )
            if shutil.which("dpkg"):
                subprocess.check_call(["dpkg", "--compare-versions", "0.14.1-1", "lt", "0.15.0~~dev0-1"])
                subprocess.check_call(["dpkg", "--compare-versions", "0.15.0~~dev0-1", "lt", "0.15.0~rc0-1"])
                subprocess.check_call(["dpkg", "--compare-versions", "0.15.0~~dev0-1", "lt", "0.15.0-1"])

    def test_unhyphenated_rc_tag_maps_below_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            self._seed_repo(repo)
            for tag, version in (
                ("v0.15.0rc1", "0.15.0~rc1-1"),
                ("v0.15.0rc1.post1", "0.15.0~rc1.post1-1"),
                ("v0.15.0", "0.15.0-1"),
            ):
                subprocess.check_call(["git", "commit", "-q", "--allow-empty", "-m", tag], cwd=repo)
                subprocess.check_call(["git", "tag", tag], cwd=repo)
                subprocess.check_call(
                    ["bash", str(SCRIPT), "libflagcx-nvidia-cuda13.3", "debian/changelog"],
                    cwd=repo,
                )
                body = (repo / "debian" / "changelog").read_text(encoding="utf-8")
                self.assertIn(f"libflagcx-nvidia-cuda13.3 ({version}) unstable; urgency=medium", body)
            self.assertIn("(0.15.0~rc1-1)", body)
            if shutil.which("dpkg"):
                subprocess.check_call(["dpkg", "--compare-versions", "0.15.0~~dev0-1", "lt", "0.15.0~rc1-1"])
                subprocess.check_call(["dpkg", "--compare-versions", "0.15.0~rc1-1", "lt", "0.15.0~rc1.post1-1"])
                subprocess.check_call(["dpkg", "--compare-versions", "0.15.0~rc1.post1-1", "lt", "0.15.0-1"])

    def test_rejects_unmapped_tag_reachable_from_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            self._seed_repo(repo)
            env = {
                **os.environ,
                "GIT_AUTHOR_DATE": "2026-12-06T00:00:00Z",
                "GIT_COMMITTER_DATE": "2026-12-06T00:00:00Z",
            }
            subprocess.check_call(["git", "commit", "-q", "--allow-empty", "-m", "bad"], cwd=repo, env=env)
            subprocess.check_call(["git", "tag", "not-a-release-tag"], cwd=repo, env=env)
            proc = subprocess.run(
                ["bash", str(SCRIPT), "libflagcx-ascend-cann9.0.0", "debian/changelog"],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("does not map to a Debian version", proc.stderr)


if __name__ == "__main__":
    unittest.main()
