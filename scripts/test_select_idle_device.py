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

"""Tests for scripts/select_idle_device.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from select_idle_device import (
    MAX_IDLE_MEMORY_USED_MIB,
    ProbeError,
    parse_amd_smi_json,
    parse_nvidia_smi,
    parse_xpu_smi_xml,
    select_idle_device,
)

SCRIPT = SCRIPT_DIR / "select_idle_device.py"


def xpu_xml(devices: str) -> str:
    return (
        '<?xml version="1.0" ?>\n'
        "<xpu_smi_log>\n"
        "  <attached_xpus>2</attached_xpus>\n"
        f"{devices}\n"
        "</xpu_smi_log>\n"
    )


def xpu_node(
    index: int,
    used_mib: int,
    utilization: int,
    processes: str = "",
) -> str:
    return f"""  <xpu id="00000000:22:00.0">
    <minor_number>{index}</minor_number>
    <fb_memory_usage>
      <total>98304 MiB</total>
      <used>{used_mib} MiB</used>
      <free>{98304 - used_mib} MiB</free>
    </fb_memory_usage>
    <utilization><xpu_util>{utilization} %</xpu_util></utilization>
    <processes>
{processes}
    </processes>
  </xpu>"""


def xpu_process(pid: int, name: str, used_mib: int) -> str:
    return f"""      <process_info>
        <pid>{pid}</pid>
        <type>C</type>
        <process_name>{name}</process_name>
        <used_memory>{used_mib} MiB</used_memory>
      </process_info>"""


class XpuProbeTest(unittest.TestCase):
    def test_picks_first_idle_xpu_by_minor_number(self) -> None:
        output = xpu_xml(
            "\n".join(
                [
                    xpu_node(
                        0,
                        90596,
                        45,
                        xpu_process(583248, "VLLM::EngineCore", 90564)
                        + "\n"
                        + xpu_process(580256, "python3", 32),
                    ),
                    xpu_node(2, 0, 0),
                    xpu_node(1, 0, 0),
                ]
            )
        )
        devices = parse_xpu_smi_xml(output)
        self.assertEqual([device.index for device in devices], [0, 1, 2])
        self.assertEqual(select_idle_device(devices).index, 1)
        self.assertIn("VLLM::EngineCore (pid 583248, 90564 MiB)", devices[0].describe())

    def test_no_idle_xpu_names_busy_devices_and_users(self) -> None:
        output = xpu_xml(
            "\n".join(
                [
                    xpu_node(
                        0,
                        90596,
                        45,
                        xpu_process(583248, "VLLM::EngineCore", 90564),
                    ),
                    xpu_node(1, 2048, 0),
                ]
            )
        )
        with self.assertRaises(ProbeError) as ctx:
            select_idle_device(parse_xpu_smi_xml(output))
        message = str(ctx.exception)
        self.assertIn("no idle device found", message)
        self.assertIn("XPU 0", message)
        self.assertIn("VLLM::EngineCore (pid 583248, 90564 MiB)", message)
        self.assertIn("XPU 1", message)
        self.assertIn("2048/98304 MiB used", message)

    def test_high_utilization_without_process_is_not_idle(self) -> None:
        output = xpu_xml(xpu_node(0, 0, 50))
        with self.assertRaises(ProbeError):
            select_idle_device(parse_xpu_smi_xml(output))


class NvidiaProbeTest(unittest.TestCase):
    def test_picks_first_idle_nvidia_gpu(self) -> None:
        gpu_output = "\n".join(
            [
                "0, GPU-busy, 90596, 98304, 45",
                "1, GPU-idle, 0, 98304, 0",
                "2, GPU-idle-2, 0, 98304, 0",
            ]
        )
        process_output = "\n".join(
            [
                "GPU-busy, 583248, VLLM::EngineCore, 90564",
                "GPU-busy, 580256, python3, 32",
            ]
        )
        devices = parse_nvidia_smi(gpu_output, process_output)
        self.assertEqual(select_idle_device(devices).index, 1)

    def test_nvidia_no_free_reports_each_reason_and_user(self) -> None:
        gpu_output = "\n".join(
            [
                "0, GPU-busy, 0, 98304, 0",
                f"1, GPU-memory, {int(MAX_IDLE_MEMORY_USED_MIB) + 1}, 98304, 0",
                "2, GPU-util, 0, 98304, 20",
            ]
        )
        process_output = "GPU-busy, 1234, python3, 512"
        with self.assertRaises(ProbeError) as ctx:
            select_idle_device(parse_nvidia_smi(gpu_output, process_output))
        message = str(ctx.exception)
        self.assertIn("GPU 0", message)
        self.assertIn("python3 (pid 1234, 512 MiB)", message)
        self.assertIn("GPU 1", message)
        self.assertIn("GPU 2", message)


class AmdProbeTest(unittest.TestCase):
    def metric_json(self, devices: list[dict]) -> str:
        return json.dumps({"gpu_data": devices})

    def metric(self, index: int, used_mb: int, gfx: object = 0) -> dict:
        return {
            "gpu": index,
            "usage": {"gfx_activity": {"value": gfx, "unit": "%"}},
            "mem_usage": {
                "total_vram": {"value": 49136, "unit": "MB"},
                "used_vram": {"value": used_mb, "unit": "MB"},
            },
        }

    def process_json(self, processes: list[dict]) -> str:
        return json.dumps(processes)

    def test_prefers_amd_smi_and_skips_driver_memory_reservation(self) -> None:
        metric_output = self.metric_json(
            [
                self.metric(0, 0),
                self.metric(1, 26),
                self.metric(2, 0),
            ]
        )
        process_output = self.process_json(
            [
                {
                    "gpu": 0,
                    "process_list": [
                        {
                            "process_info": {
                                "name": "python3",
                                "pid": 4321,
                                "vram_used": {"value": 512, "unit": "MB"},
                            }
                        }
                    ],
                },
                {
                    "gpu": 1,
                    "process_list": [
                        {"process_info": "No running processes detected"}
                    ],
                },
                {
                    "gpu": 2,
                    "process_list": [
                        {"process_info": "No running processes detected"}
                    ],
                },
            ]
        )
        devices = parse_amd_smi_json(metric_output, process_output)
        self.assertEqual(select_idle_device(devices).index, 1)

    def test_amd_no_free_names_process(self) -> None:
        metric_output = self.metric_json([self.metric(0, 0), self.metric(1, 0)])
        process_output = self.process_json(
            [
                {
                    "gpu": 0,
                    "process_list": [
                        {"process_info": {"name": "vllm", "pid": 99}}
                    ],
                },
                {
                    "gpu": 1,
                    "process_list": [{"process_info": {"name": "python3", "pid": 100}}],
                },
            ]
        )
        with self.assertRaises(ProbeError) as ctx:
            select_idle_device(parse_amd_smi_json(metric_output, process_output))
        message = str(ctx.exception)
        self.assertIn("vllm (pid 99)", message)
        self.assertIn("python3 (pid 100)", message)


class CliFakeSmiTest(unittest.TestCase):
    def run_with_fake_tool(
        self, vendor: str, tool: str, script: str
    ) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / tool
            fake.write_text("#!/bin/sh\n" + script, encoding="utf-8")
            fake.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = tmp + os.pathsep + env.get("PATH", "")
            return subprocess.run(
                [sys.executable, str(SCRIPT), vendor],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                check=False,
            )

    def test_xpu_smi_cli_selects_idle_card(self) -> None:
        output = xpu_xml(
            "\n".join(
                [
                    xpu_node(0, 90596, 45, xpu_process(583248, "python3", 90564)),
                    xpu_node(1, 0, 0),
                ]
            )
        )
        result = self.run_with_fake_tool(
            "kunlunxin",
            "xpu-smi",
            "cat <<'EOF'\n{}\nEOF\n".format(output),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "1")

    def test_xpu_smi_cli_fails_when_all_cards_busy(self) -> None:
        output = xpu_xml(xpu_node(0, 90596, 45, xpu_process(583248, "vllm", 90564)))
        result = self.run_with_fake_tool(
            "kunlunxin",
            "xpu-smi",
            "cat <<'EOF'\n{}\nEOF\n".format(output),
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("XPU 0", result.stderr)
        self.assertIn("vllm (pid 583248, 90564 MiB)", result.stderr)

    def test_nvidia_smi_cli_selects_idle_gpu(self) -> None:
        script = """case "$1" in
  --query-gpu=*) printf '%s\\n' '0, GPU-busy, 0, 98304, 0' '1, GPU-idle, 0, 98304, 0' ;;
  --query-compute-apps=*) printf '%s\\n' 'GPU-busy, 4321, python3, 512' ;;
  *) exit 2 ;;
esac
"""
        result = self.run_with_fake_tool("nvidia", "nvidia-smi", script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "1")


if __name__ == "__main__":
    unittest.main()
