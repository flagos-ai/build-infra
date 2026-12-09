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

"""Unit tests for scripts/vllm_plugin.py."""

import unittest

from vllm_plugin import label, pin, public

SHARED = "flagos-pypi-230"


class VendorLaneTest(unittest.TestCase):
    """A vendor index carries one flavor per version: only a native wheel with
    a sibling gets a label, and nvidia (single native row) gets none."""

    def test_label(self) -> None:
        self.assertEqual(label(""), "")
        self.assertEqual(label("nvidia-cuda13.3"), "")
        self.assertEqual(label("metax-maca3.8.1.3"), "maca3.8.1.3")
        self.assertEqual(label("hygon-dtk26.04"), "dtk26.4")
        self.assertEqual(label("kunlunxin-xre5.37.1"), "xre5.37.1")
        # A non-native backend builds the pure wheel: no label.
        self.assertEqual(label("amd-rocm7.2.4"), "")

    def test_pin(self) -> None:
        self.assertEqual(pin("", "0.5.0rc1"), "0.5.0rc1")
        self.assertEqual(pin("nvidia-cuda13.3", "0.5.0rc1"), "0.5.0rc1")
        self.assertEqual(pin("metax-maca3.8.1.3", "0.5.0rc1"),
                         "0.5.0rc1+maca3.8.1.3")
        # A temp version extends with '.' — a second '+' is invalid.
        self.assertEqual(pin("hygon-dtk26.04", "0.5.0.dev0+gabc1234.d20261209"),
                         "0.5.0.dev0+gabc1234.d20261209.dtk26.4")

    def test_pin_idempotent(self) -> None:
        self.assertEqual(pin("metax-maca3.8.1.3", "0.5.0rc1+maca3.8.1.3"),
                         "0.5.0rc1+maca3.8.1.3")

    def test_public(self) -> None:
        self.assertEqual(public("metax-maca3.8.1.3", "0.5.0rc1+maca3.8.1.3"),
                         "0.5.0rc1")
        self.assertEqual(public("hygon-dtk26.04", "0.5.0.dev0+gabc.d1.dtk26.4"),
                         "0.5.0.dev0+gabc.d1")
        self.assertEqual(public("", "0.5.0rc1"), "0.5.0rc1")


class SharedLaneTest(unittest.TestCase):
    """A shared lane carries every flavor at one version, so every wheel is
    labelled — the pure wheel +py3, nvidia +cuda13.3."""

    def test_label(self) -> None:
        self.assertEqual(label("", SHARED), "py3")
        self.assertEqual(label("amd-rocm7.2.4", SHARED), "py3")
        self.assertEqual(label("nvidia-cuda13.3", SHARED), "cuda13.3")
        self.assertEqual(label("metax-maca3.8.1.3", SHARED), "maca3.8.1.3")

    def test_pin(self) -> None:
        self.assertEqual(pin("", "0.5.0rc1", SHARED), "0.5.0rc1+py3")
        self.assertEqual(pin("nvidia-cuda13.3", "0.5.0rc1", SHARED),
                         "0.5.0rc1+cuda13.3")
        self.assertEqual(pin("hygon-dtk26.04", "0.5.0.dev0+gabc.d1", SHARED),
                         "0.5.0.dev0+gabc.d1.dtk26.4")

    def test_public_strips_shared_labels(self) -> None:
        # nvidia's RC pin carries a label the vendor lane never gave it.
        self.assertEqual(public("nvidia-cuda13.3", "0.5.0rc1+cuda13.3"),
                         "0.5.0rc1")
        self.assertEqual(public("", "0.5.0rc1+py3"), "0.5.0rc1")

    def test_lane_must_be_digit_only(self) -> None:
        # A vendor index is not a shared lane, even when pypi_repo names it.
        self.assertEqual(label("nvidia-cuda13.3", "flagos-pypi-nvidia"), "")
        self.assertEqual(pin("", "0.5.0rc1", "flagos-pypi-nvidia"), "0.5.0rc1")


if __name__ == "__main__":
    unittest.main()
