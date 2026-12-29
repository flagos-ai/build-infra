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

"""Tag-specific launch pages and Harbor descriptions."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import gen_descriptions as gd


class AppReleaseNotesTest(unittest.TestCase):
    def setUp(self):
        self.stem = "example1.0-generic"
        self.image = f"registry.example/app/{self.stem}:2.0"
        body = f"```bash\nIMG={self.image}\ndocker pull \"$IMG\"\n```"
        self.notes = {"en": f"## Launch\n\n{body}", "zh-cn": f"## 启动\n\n{body}"}
        self.change = {"date": "2000-01-01", "reason": "Example", "reason_zh": "示例"}
        self.tag = {"tag": "2.0", "entries": [self.change], "release_notes": self.notes}
        self.log = {"image": self.stem, "tags": [self.tag]}
        self.path = Path("example.yaml")
        for name, value in (("find_changelog", self.path), ("load_changelog", self.log)):
            handle = patch.object(gd, name, return_value=value)
            handle.start()
            self.addCleanup(handle.stop)

    def read(self, lang="en"):
        return gd._app_release_notes(self.stem, self.image, lang)

    def test_web_and_plain_share_body_only(self):
        entry = {"name": "internal", "app_public": {"name": "generic"},
                 "app": {"images": {"example1.0": {"published": True, "image": self.image}}}}
        for lang, note in self.notes.items():
            web = gd.render_app(entry, "example1.0", lang)
            self.assertIn(f'title: "{self.stem}"', web)
            self.assertEqual(web.split(gd.GENERATED_MARK)[1].strip(), note)
        plain = gd.render_app(entry, "example1.0", "en", "plain")
        self.assertEqual(plain, self.notes["en"] + "\n")
        full = gd.with_changelog(plain, self.stem, "app", "en")
        self.assertEqual(gd.with_changelog(full, self.stem, "app", "en"), full)
        self.assertEqual(full.count("IMG="), 1)
        self.assertEqual(full.count("Example"), 1)
        self.assertNotIn("示例", full)

    def test_default_renderer_for_unrelated_tag_or_no_notes(self):
        self.assertIsNone(gd._app_release_notes(self.stem, self.image + ".1", "en"))
        del self.tag["release_notes"]
        self.assertIsNone(self.read())

    def test_reject_wrong_identity_or_duplicate(self):
        self.log["image"] = "another"
        with self.assertRaises(SystemExit):
            self.read()
        self.log["image"] = self.stem
        self.log["tags"].append(deepcopy(self.tag))
        with self.assertRaises(SystemExit):
            self.read()

    def test_reject_pending_entry(self):
        self.change["date"] = ""
        with self.assertRaises(SystemExit):
            self.read()

    def test_reject_incomplete_or_conflicting_translations(self):
        zh = self.notes["zh-cn"]
        for value in (None, "", zh.replace("docker pull", "docker run"),
                      zh.replace(self.image, self.image + ".1"), "---\n" + zh,
                      zh + "\n<!-- comment -->", zh + "\n## Changelog"):
            with self.subTest(value=value), self.assertRaises(SystemExit):
                self.notes["zh-cn"] = value
                self.read()
        del self.notes["zh-cn"]
        with self.assertRaises(SystemExit):
            self.read()


if __name__ == "__main__":
    unittest.main()
