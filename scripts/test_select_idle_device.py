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

import io
import json
import os
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import select_idle_device as probe


VENDORS_14 = {
    "amd", "nvidia", "ascend", "hygon", "metax", "mthreads", "iluvatar",
    "cambricon", "kunlunxin", "tsingmicro", "enflame", "sunrise", "evas",
    "thead",
}


def runner_for(fixed, per_index=None):
    """Return a fake command runner for one vendor's SMI output."""
    def run(argv):
        key = tuple(argv)
        if key in fixed:
            return fixed[key]
        if per_index is not None:
            prefix, make = per_index
            if key[:len(prefix)] == prefix:
                return make(key)
        raise probe.ProbeError("unexpected fake SMI command: %r" % (key,))
    return run


def nv_block(index, used, total, util=0, proc=None):
    lines = [
        "+-----------------------------------------+----------------------+----------------------+",
        "| GPU  Name                 Persistence-M | Bus-Id        Disp.A | Volatile Uncorr. ECC |",
        "|=========================================+======================+======================|",
        "| %3d  NVIDIA H100 80GB HBM3          On  | 00000000:00:00.0 Off |                    0 |" % index,
        "| N/A   25C    P0              70W / 700W | %7dMiB / %7dMiB |      %3d%%      Default |" % (used, total, util),
        "+-----------------------------------------+----------------------+----------------------+",
    ]
    if proc:
        pid, name, mem = proc
        lines += [
            "| Processes:                                                                              |",
            "|  GPU   GI   CI        PID   Type   Process name                            GPU Memory |",
            "|=======================================================================================|",
            "|    %d    N/A  N/A    %5d      C   %-30s %8dMiB |" % (index, pid, name, mem),
            "+---------------------------------------------------------------------------------------+",
        ]
    return "\n".join(lines) + "\n"


def pair_block(index, used, total, util=0, unit="MiB", prefix="|"):
    return "\n".join([
        "%s %3d  DEVICE            N/A   | 0000:00:00.0 N/A |                    0 |" % (prefix, index),
        "| N/A   30C  N/A   90W / 400W | %8d%s / %8d%s |     %3d%%      Default |" % (used, unit, total, unit, util),
        "+-------------------------------+----------------------+----------------------+",
    ]) + "\n"


def gi_proc_table(index, pid, name, mem):
    return "\n".join([
        "+-------------------------------------------------------------------------------+",
        "| Processes:                                                                    |",
        "|  GPU   GI   CI        PID   Type   Process name                    GPU Memory |",
        "|===============================================================================|",
        "| %4d   N/A  N/A    %5d      C   %-25s %10dMiB |" % (index, pid, name, mem),
        "+-------------------------------------------------------------------------------+",
    ]) + "\n"


def sample_amd():
    metric = {
        "card0": {"GPU use (%)": "0", "VRAM Total Memory (B)": str(49136 * 1048576),
                  "VRAM Total Used Memory (B)": str(45000 * 1048576)},
        "card1": {"GPU use (%)": "0", "VRAM Total Memory (B)": str(49136 * 1048576),
                  "VRAM Total Used Memory (B)": str(26 * 1048576)},
    }
    procs = [
        {"gpu": 0, "process_list": [{"process_info": {"name": "python3", "pid": 4321, "vram_used": {"value": 512, "unit": "MB"}}}]},
        {"gpu": 1, "process_list": [{"process_info": "No running processes detected"}]},
    ]
    return runner_for({
        ("rocm-smi", "--showmeminfo", "vram", "--json"): json.dumps(metric),
        ("amd-smi", "process", "--json"): json.dumps(procs),
    }), 1


def sample_nvidia():
    fixed = {("nvidia-smi", "-L"): "GPU 0: NVIDIA H100\nGPU 1: NVIDIA H100\n"}
    def make(key):
        index = int(key[2])
        if index == 0:
            return nv_block(0, 45000, 81559, 0, (4321, "python3", 512))
        return nv_block(1, 0, 81559)
    return runner_for(fixed, (("nvidia-smi", "-i"), make)), 1


def sample_ascend():
    text = "\n".join([
        "| NPU   Name                | Health        | Power(W)             Temp(C)                 Hugepages-Usage(page)   |",
        "| Chip                      | Bus-Id        | AICore(%)            Memory-Usage(MB)        HBM-Usage(MB)           |",
        "|===========================+===============+======================================================================|",
        "| 0     Ascend910           | OK            | 168.3                41                      0    / 0                |",
        "| 0     0                   | 0000:9D:00.0  | 0                    0    / 0                3196 / 65536            |",
        "+------------------------------------------------------------------------------------------------------------------+",
        "| 0     Ascend910           | OK            | -                    40                      0    / 0                |",
        "| 1     1                   | 0000:9F:00.0  | 0                    0    / 0                2939 / 65536            |",
        "+===========================+===============+======================================================================+",
        "| 1     Ascend910           | OK            | 165.9                43                      0    / 0                |",
        "| 0     2                   | 0000:99:00.0  | 0                    0    / 0                3183 / 65536            |",
        "+------------------------------------------------------------------------------------------------------------------+",
        "| 1     Ascend910           | OK            | -                    41                      0    / 0                |",
        "| 1     3                   | 0000:9B:00.0  | 0                    0    / 0                2932 / 65536            |",
        "+===========================+===============+======================================================================+",
        "+---------------------------+---------------+---------------------+--------------------+",
        "| NPU     Chip              | Process id    | Process name        | Process memory(MB) |",
        "|===========================+===============+=====================+====================|",
        "| 0       0                 | 583248        | VLLM::EngineCore    | 45000              |",
        "+---------------------------+---------------+---------------------+--------------------+",
        "| 1       2                 | N/A           | No running processes found in NPU 1                    |",
        "+---------------------------+---------------+---------------------+--------------------+",
    ]) + "\n"
    return runner_for({("npu-smi", "info"): text}), 1


def sample_hygon():
    mem = "\n".join("HCU[%d]\t\t: vram Total Memory (MiB): 65520\nHCU[%d]\t\t: vram Total Used Memory (MiB): %d" % (i, i, 45000 if i == 0 else 2) for i in range(2)) + "\n"
    use = "\n".join("HCU[%d]\t\t: HCU use (%%): 0.0" % i for i in range(2)) + "\n"
    return runner_for({
        ("hy-smi", "--showmeminfo", "vram"): mem,
        ("hy-smi", "--showuse"): use,
        ("hy-smi", "--showpids"): "No KFD PIDs currently running!\n",
    }), 0


def sample_metax():
    text = "\n".join([
        "Attached GPUs : 2",
        "| 0     MetaX C550 | 0           Off | 0000:2b:00.0        | 19%         Disabled |",
        "| 139W / 450W      | 41C          P9 | 45000/65536 MiB      | Available            |",
        "+------------------+-----------------+---------------------+----------------------+",
        "| 1     MetaX C550 | 1           Off | 0000:3a:00.0        | 0%          Disabled |",
        "| 96W / 450W       | 41C          P0 | 862/65536 MiB       | Available            |",
        "+------------------+-----------------+---------------------+----------------------+",
        "| Process:                                                                        |",
        "|  GPU                    PID         Process Name                 GPU Memory     |",
        "|=================================================================================|",
        "|  0                   224004         python3                      7452           |",
        "+---------------------------------------------------------------------------------+",
    ]) + "\n"
    return runner_for({("mx-smi",): text}), 1


def sample_mthreads():
    fixed = {("mthreads-gmi", "-L"): "GPU 0 : MTT S5000\nGPU 1 : MTT S5000\n"}
    def mem(key):
        index = int(key[-1])
        used = 45000 if index == 0 else 0
        return "GPU%d 00000000:00:00.0\n    FB Memory Usage\n        Total : 81920MiB\n        Used  : %dMiB\n        Free  : %dMiB\n" % (index, used, 81920 - used)
    proc = "Processes:\nID   PID           Process name                           GPU Memory\n  0   4321          python3                                512MiB\n"
    fixed[("mthreads-gmi",)] = proc
    return runner_for(fixed, (("mthreads-gmi", "-q"), mem)), 1


def sample_iluvatar():
    fixed = {
        ("ixsmi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"): "28000\n68\n",
        ("ixsmi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"): "32768\n32768\n",
        ("ixsmi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"): "0, 4321, python3, 512\n",
    }
    return runner_for(fixed), 1


def sample_cambricon():
    text = "\n".join([
        "| 0     /   MLU590-M9DE  v1.1.0 |         0000:04:00.0 | 0%                  0 |",
        "| 7         46C     83 W/ 500 W | 45000 MiB/ 81920 MiB | FULL          Default |",
        "+-------------------------------+----------------------+-----------------------+",
        "| 1     /   MLU590-M9DE  v1.1.0 |         0000:05:00.0 | 0%                  0 |",
        "| 6         40C     82 W/ 500 W |     0 MiB/ 81920 MiB | FULL          Default |",
        "+-------------------------------+----------------------+-----------------------+",
        "| Processes:                                                                   |",
        "|  Card  MI  PID     Command Line                             MLU Memory Usage |",
        "|==============================================================================|",
        "| 0     /   4321    python3                                           512 MiB |",
        "+------------------------------------------------------------------------------+",
    ]) + "\n"
    return runner_for({("cnmon",): text}), 1


def sample_kunlunxin():
    text = "\n".join([
        "|   0  P800 OAM           N/A   | 00000000:22:00.0 N/A |                    0 |",
        "| N/A   37C  N/A    154W / 400W |  45000MiB / 98304MiB |     46%      Default |",
        "+-------------------------------+----------------------+----------------------+",
        "|   1  P800 OAM           N/A   | 00000000:23:00.0 N/A |                    0 |",
        "| N/A   39C  N/A     89W / 400W |      0MiB / 98304MiB |      0%      Default |",
        "+-------------------------------+----------------------+----------------------+",
        "| Processes:                                                                  |",
        "|  XPU   XI   CI        PID   Type   Process name                  XPU Memory |",
        "|=============================================================================|",
        "|    0   N/A  N/A    583248      C   VLLM::EngineCore               45000MiB |",
        "+-----------------------------------------------------------------------------+",
    ]) + "\n"
    return runner_for({("xpu-smi",): text}), 1


def sample_tsingmicro():
    text = "\n".join([
        "|  0    TX8110-256-00      |  0    0000:d1:00.0   45C   65W / 200W    40000M / 65536M     0%    |",
        "|                          |  1    0000:cf:00.0   45C   67W / 200W    40000M / 65536M     0%    |",
        "|                          |  2    0000:de:00.0   45C   65W / 200W    40000M / 65536M     0%    |",
        "|                          |  3    0000:dc:00.0   46C   68W / 200W    40000M / 65536M     0%    |",
        "|  1    TX8110-256-00      |  4    0000:4c:00.0   44C   64W / 200W    8224M / 65536M     0%    |",
        "|                          |  5    0000:4d:00.0   45C   63W / 200W    8224M / 65536M     0%    |",
        "|                          |  6    0000:5c:00.0   45C   66W / 200W    8224M / 65536M     0%    |",
        "|                          |  7    0000:5d:00.0   43C   65W / 200W    8224M / 65536M     0%    |",
    ]) + "\n"
    return runner_for({("tsm_smi",): text}), 0


def sample_enflame():
    fixed = {
        ("efsmi", "-L"): "0 A0D4P60511263 N/A 1ea0:2a22 0000:23:00.0 0-127 TS9P\n1 A0D5460520645 N/A 1ea0:2a22 0000:33:00.0 0-127 TSAF\n",
        ("efsmi", "pmon", "-c", "1"): "*Dev Pid      DevMem  SysMem  Command\n*Idx #        %       M       Name\n0    4321     50      N/A     python3\n1    N/A      N/A     N/A     no process running on\n",
    }
    def mem(key):
        index = int(key[2])
        used = 0 if index == 0 else 0
        return "DEV ID %d\n    Device Mem Info\n        Total Size              : 42976 MiB\n        Used Size               : %d MiB\n        Free Size               : 41846 MiB\n" % (index, used)
    return runner_for(fixed, (("efsmi", "-i"), mem)), 1


def sample_sunrise():
    text = "\n".join([
        "|   0  SR-SUN-S2-X1-PCIE   N/A  | 00000000:08:00.0     N/A |                    0 |",
        "| N/A   41C    P8    57W / 400W |            0B / 62719MiB |       0%         N/A |",
        "+-------------------------------+--------------------------+----------------------+",
        "|   1  SR-SUN-S2-X1-PCIE   N/A  | 00000000:09:00.0     N/A |                    0 |",
        "| N/A   40C    P8    53W / 400W |            0B / 62719MiB |       0%         N/A |",
        "+-------------------------------+--------------------------+----------------------+",
        "| Processes:                                                                      |",
        "|  GPU   GI   CI        PID   Type   Process name                      GPU Memory |",
        "|=================================================================================|",
        "|    0   N/A  N/A   224004      C   python3                                 7452MiB |",
        "+---------------------------------------------------------------------------------+",
    ]) + "\n"
    return runner_for({("pt_smi",): text}), 1


def sample_evas():
    text = "\n".join([
        "|  0  E100                                |  0000:0c:00.0          |                  N/A |",
        "|      40C              149W /     400W   |   1540MiB /   49152MiB |                   0% |",
        "+-----------------------------------------+------------------------+----------------------+",
        "|  1  E100                                |  0000:32:00.0          |                  N/A |",
        "|      37C              146W /     400W   |    512MiB /   49152MiB |                   0% |",
        "+-----------------------------------------+------------------------+----------------------+",
        "| Processes:                                                                              |",
        "|  TPU    PID            Process name                                     TPU Memory Usage|",
        "|=========================================================================================|",
        "|    0    N/A            No running processes                                         N/A |",
        "+-----------------------------------------------------------------------------------------+",
    ]) + "\n"
    text = text.replace("| Processes:", "| Other:").replace("|    0    N/A            No running processes                                         N/A |\n", "")
    return runner_for({("ev-smi",): text}), 0


def sample_thead():
    fixed = {("ppu-smi", "-L"): "PPU 0: PPU-ZW810E (UUID: GPU-01de)\nPPU 1: PPU-ZW810E (UUID: GPU-0332)\n"}
    def mem(key):
        index = int(key[2])
        return nv_block(index, 45000 if index == 0 else 1, 98304, proc=(4321, "python3", 512) if index == 0 else None)
    return runner_for(fixed, (("ppu-smi", "-i"), mem)), 1


SAMPLES = {
    "amd": sample_amd, "nvidia": sample_nvidia, "ascend": sample_ascend,
    "hygon": sample_hygon, "metax": sample_metax, "mthreads": sample_mthreads,
    "iluvatar": sample_iluvatar, "cambricon": sample_cambricon,
    "kunlunxin": sample_kunlunxin, "tsingmicro": sample_tsingmicro,
    "enflame": sample_enflame, "sunrise": sample_sunrise,
    "evas": sample_evas, "thead": sample_thead,
}


REPO_ROOT = SCRIPT_DIR.parent
PROCESS_VENDORS = ("amd", "nvidia", "ascend", "hygon", "metax", "mthreads", "iluvatar", "cambricon", "kunlunxin", "enflame", "sunrise", "thead")
# Vendors whose SMI has no cheap compute-process view at all.
NO_PROCESS_VENDORS = {"evas", "tsingmicro"}
# Whether the fake SMI output for a vendor includes a busy card (rest is "no process").
BUSY_SAMPLE = set(PROCESS_VENDORS) - {"hygon"}
OWNERS = {
    "amd": "python3",
    "nvidia": "python3",
    "ascend": "VLLM::EngineCore",
    "hygon": "python3",
    "metax": "python3",
    "mthreads": "python3",
    "iluvatar": "python3",
    "cambricon": "python3",
    "kunlunxin": "VLLM::EngineCore",
    "enflame": "python3",
    "sunrise": "python3",
    "evas": "python3",
    "tsingmicro": "python3",
    "thead": "python3",
}
EXPECTED_PINS = {
    "amd": (1,), "nvidia": (1,), "ascend": (2, 3), "hygon": (0,), "metax": (1,),
    "mthreads": (1,), "iluvatar": (1,), "cambricon": (1,), "kunlunxin": (1,),
    "tsingmicro": (0, 1, 2, 3), "enflame": (1,), "sunrise": (1,), "evas": (0,),
    "thead": (1,),
}


def build_config_vendors():
    """Return the run.vendors keys and verify.vendors SMI commands."""
    text = (REPO_ROOT / ".github" / "build-config.yml").read_text()
    run_block = text.split("\nrun:\n", 1)[1].split("\n  vendors:\n", 1)[1]
    run_keys = []
    for line in run_block.splitlines():
        if line and not line.startswith(" "):
            break
        match = re.match(r"^    ([a-z0-9_]+):\s*$", line)
        if match:
            run_keys.append(match.group(1))
    verify_block = text.split("\nverify:\n  vendors:\n", 1)[1]
    commands = {}
    for line in verify_block.splitlines():
        match = re.match(r'^    ([a-z0-9_]+):\s*"([^"]+)"', line)
        if match:
            commands[match.group(1)] = match.group(2)
        elif line and not line.startswith(" "):
            break
    return run_keys, commands


class VendorTableTest(unittest.TestCase):
    def test_table_matches_build_config(self) -> None:
        run_keys, commands = build_config_vendors()
        self.assertEqual(set(run_keys), VENDORS_14)
        self.assertEqual(set(commands), VENDORS_14)
        self.assertEqual(set(probe.VENDORS), VENDORS_14)
        for vendor, command in commands.items():
            with self.subTest(vendor=vendor):
                self.assertTrue(" ".join(probe.VENDORS[vendor]["mem"][0]).startswith(command))
        self.assertEqual([v for v in sorted(probe.VENDORS) if not probe.VENDORS[v].get("pins")], ["evas"])
        # A vendor's fake SMI either exposes a process view (the probe learns "no running
        # processes" or an owner) or it never claims to know, keeping the first device.
        no_proc = {vendor for vendor in probe.VENDORS if not probe.probe_vendor(vendor, SAMPLES[vendor]()[0])[0].proc_known}
        self.assertEqual(no_proc, NO_PROCESS_VENDORS)


    def test_smis_without_process_list_keep_first_device(self) -> None:
        for vendor in sorted(NO_PROCESS_VENDORS):
            with self.subTest(vendor=vendor):
                runner, _ = SAMPLES[vendor]()
                cards = probe.probe_vendor(vendor, runner)
                self.assertGreater(len(cards), 1)
                for card in cards:
                    self.assertFalse(card.proc_known)
                    self.assertIn("compute processes not reported by SMI (first device kept, no process check)", card.describe())
                # Less-used cards are not preferred when the SMI has no process list.
                self.assertTrue(any(card.used < cards[0].used for card in cards[1:]))
                chosen = probe.select_idle(cards)
                self.assertEqual((chosen.index, chosen.pins), (0, cards[0].pins))


class VendorProbeTest(unittest.TestCase):
    def test_every_vendor_parses_and_selects(self) -> None:
        self.assertEqual(set(SAMPLES), VENDORS_14)
        for vendor in sorted(SAMPLES):
            with self.subTest(vendor=vendor):
                runner, expected = SAMPLES[vendor]()
                cards = probe.probe_vendor(vendor, runner)
                self.assertEqual([card.index for card in cards], list(range(len(cards))))
                card = probe.select_idle(cards)
                self.assertEqual((card.index, card.pins), (expected, EXPECTED_PINS[vendor]))
                expected_env = [f"{name}={','.join(map(str, card.pins))}" for name in probe.VENDORS[vendor].get("pins", ())]
                self.assertEqual(probe.docker_env(vendor, card), expected_env)

    def test_idle_selection_skips_process_owners(self) -> None:
        for vendor in sorted(SAMPLES):
            with self.subTest(vendor=vendor):
                runner, expected = SAMPLES[vendor]()
                cards = probe.probe_vendor(vendor, runner)
                if vendor in BUSY_SAMPLE:
                    self.assertTrue(any(card.procs for card in cards), vendor)
                card = probe.select_idle(cards)
                first = next(c for c in cards if not c.procs)
                self.assertEqual((card.index, card.pins), (first.index, first.pins))
                self.assertEqual((card.index, card.pins), (expected, EXPECTED_PINS[vendor]))
                self.assertFalse(card.procs)

    def test_no_idle_report_names_every_card_and_process_owner(self) -> None:
        for vendor in sorted(SAMPLES):
            with self.subTest(vendor=vendor):
                runner, expected = SAMPLES[vendor]()
                cards = probe.probe_vendor(vendor, runner)
                owner = probe.Proc("424242", OWNERS[vendor], 123.0)
                marked = [probe.Card(c.index, c.used, c.total, c.util, (owner,), c.pins, c.label, c.proc_known) for c in cards]
                with self.assertRaises(probe.NoIdleDevice) as ctx:
                    probe.select_idle(marked)
                report = str(ctx.exception)
                self.assertIn("every device has a compute process", report)
                for card in marked:
                    self.assertIn(card.describe(), report)
                    self.assertIn(f"{probe._fmt(card.used)}/{probe._fmt(card.total)} MiB used", report)
                self.assertIn(OWNERS[vendor], report)

    def test_process_query_failure_degrades_to_first_device(self) -> None:
        runner, _ = SAMPLES["mthreads"]()
        def run(argv):
            if tuple(argv) == ("mthreads-gmi",):
                raise probe.ProbeError("process query unavailable")
            return runner(argv)
        cards = probe.probe_vendor("mthreads", run)
        self.assertFalse(cards[0].proc_known)
        self.assertIn("compute processes not reported by SMI (first device kept, no process check)", cards[0].describe())
        self.assertEqual(probe.select_idle(cards).index, 0)

    def test_hygon_shared_process_fallback_marks_cards_busy(self) -> None:
        runner, _ = SAMPLES["hygon"]()
        def run(argv):
            if tuple(argv) == ("hy-smi", "--showpids"):
                return "HCU[0] : Process id: 12345, Process name: python3, Used memory: 1024 MB\n"
            return runner(argv)
        cards = probe.probe_vendor("hygon", run)
        self.assertEqual([str(card.procs[0]) for card in cards], ["python3 (pid 12345)", "python3 (pid 12345)"])
        with self.assertRaises(probe.NoIdleDevice) as ctx:
            probe.select_idle(cards)
        self.assertIn("python3 (pid 12345)", str(ctx.exception))


class SelectionTest(unittest.TestCase):
    def test_used_memory_without_process_is_idle_and_no_memory_env_remains(self) -> None:
        env_prefix = "VERIFY_IDLE_DEVICE_"
        legacy_prefix = "VLLM_VERIFY_DEVICE_"
        names = [name for name in dir(probe) if name.isupper() or name.startswith("DEFAULT_")]
        self.assertEqual([name for name in names if "MIN_FREE" in name or "THRESHOLD" in name or "MEM_MIB" in name], [])
        env_names = sorted(v for v in vars(probe).values() if isinstance(v, str) and v.startswith(env_prefix))
        self.assertEqual(env_names, [probe.MAX_WAIT_ENV, probe.POLL_ENV])
        source = (SCRIPT_DIR / "select_idle_device.py").read_text()
        self.assertNotIn(env_prefix + "MIN_FREE_MIB", source)
        self.assertNotIn("DEFAULT_MIN_FREE_MIB", source)
        with mock.patch.dict(os.environ, {env_prefix + "MIN_FREE_MIB": "999999999"}):
            self.assertEqual(probe.load_settings(), (120.0, 600.0))
        with mock.patch.dict(os.environ, {legacy_prefix + "POLL_SECONDS": "3", legacy_prefix + "MAX_WAIT_SECONDS": "4"}):
            self.assertEqual(probe.load_settings(), (3.0, 4.0))
        with mock.patch.dict(os.environ, {legacy_prefix + "POLL_SECONDS": "3", probe.POLL_ENV: "5"}):
            self.assertEqual(probe.load_settings(), (5.0, 600.0))
        with mock.patch.dict(os.environ, {env_prefix + "MIN_FREE_MIB": "999999999"}):
            self.assertEqual(probe.load_settings(), (120.0, 600.0))
            huge = probe.Card(0, 0.0, 100000.0, 0.0, (), (0,), "GPU")
            self.assertEqual(probe.select_idle([huge]).index, 0)
        heavy = probe.Card(0, 80000.0, 100000.0, 100.0, (), (0,), "GPU")
        later = probe.Card(1, 0.0, 100000.0, 0.0, (), (1,), "GPU")
        self.assertTrue(heavy.idle())
        self.assertEqual(probe.select_idle([heavy, later]).index, 0)
        with mock.patch.dict(os.environ, {probe.POLL_ENV: "7", probe.MAX_WAIT_ENV: "9"}):
            self.assertEqual(probe.load_settings(), (7.0, 9.0))

    def test_utilization_is_informational_and_first_process_free_card_wins(self) -> None:
        def card(index, used, util, procs=()):
            return probe.Card(index, float(used), 100000.0, util, tuple(procs), (index,), "GPU")
        self.assertTrue(card(0, 100000.0, 100.0).idle())
        self.assertFalse(card(0, 0.0, 0.0, (probe.Proc("1", "python3"),)).idle())
        chosen = probe.select_idle([card(0, 99999.0, 0.0, (probe.Proc("1", "python3"),)), card(1, 90000.0, 99.0), card(2, 0.0, 0.0)])
        self.assertEqual(chosen.index, 1)


    def test_multi_device_pick_order_and_none_free_failure(self) -> None:
        def card(index, busy=False):
            procs = (probe.Proc("42", "python3"),) if busy else ()
            return probe.Card(index, 0.0, 100000.0, 0.0, procs, (index,), "GPU")
        cards = [card(0), card(1, busy=True), card(2), card(3), card(4, busy=True)]
        picked = probe.select_idle(cards, 2)
        self.assertEqual([c.index for c in picked], [0, 2])
        self.assertEqual(probe.select_idle(cards), cards[0])
        with self.assertRaises(probe.NoIdleDevice) as ctx:
            probe.select_idle(cards, 4)
        self.assertIn("need 4 process-free devices, found 3", str(ctx.exception))
        self.assertIn("python3 (pid 42)", str(ctx.exception))
        cards = [card(0, busy=True), card(1, busy=True)]
        with self.assertRaises(probe.NoIdleDevice) as ctx:
            probe.select_idle(cards, 2)
        self.assertIn("every device has a compute process", str(ctx.exception))
        idle_cards = [card(0), card(1, busy=True), card(2), card(3)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(probe, "probe_vendor", side_effect=[idle_cards, idle_cards, idle_cards]), mock.patch.dict(os.environ, {probe.MAX_WAIT_ENV: "0"}), redirect_stdout(stdout), redirect_stderr(stderr):
            rc = probe.main(["nvidia", "--count", "2", "--docker-env"])
        self.assertEqual(rc, 0)
        self.assertEqual(stdout.getvalue().strip(), "CUDA_VISIBLE_DEVICES=0,2")
        busy_cards = [card(0, busy=True), card(1, busy=True)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(probe, "probe_vendor", side_effect=[busy_cards, busy_cards, busy_cards]), mock.patch.dict(os.environ, {probe.MAX_WAIT_ENV: "0"}), redirect_stdout(stdout), redirect_stderr(stderr):
            rc = probe.main(["nvidia", "--count", "2", "--docker-env"])
        self.assertEqual(rc, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("no idle GPU", stderr.getvalue())

    def test_no_idle_failure_message_names_all_cards(self) -> None:
        cards = [probe.Card(0, 45000.0, 81920.0, 0.0, (probe.Proc("1", "python3", 500.0),), (0,), "GPU")]
        with self.assertRaises(probe.NoIdleDevice) as ctx:
            probe.select_idle(cards)
        message = str(ctx.exception)
        self.assertIn("no idle GPU (every device has a compute process)", message)
        self.assertIn("45000/81920 MiB used", message)
        self.assertIn("python3 (pid 1, 500 MiB)", message)


class WaitTest(unittest.TestCase):
    @staticmethod
    def busy_card(index=0):
        return probe.Card(index, 80000.0, 100000.0, 80.0, (probe.Proc("1", "python3", 500.0),), (index,), "GPU")

    @staticmethod
    def idle_card(index=0):
        return probe.Card(index, 0.0, 100000.0, 0.0, (), (index,), "GPU")

    def test_retry_then_success(self) -> None:
        calls, sleeps, now = [], [], [0.0]
        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds
        def query():
            calls.append(1)
            return [self.idle_card(1)] if len(calls) > 2 else [self.busy_card(0)]
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            card = probe.wait_for_idle(query, 120.0, 600.0, sleep=sleep, clock=lambda: now[0])
        self.assertEqual((card.index, len(calls), sleeps), (1, 3, [120.0, 120.0]))
        self.assertIn("retrying in 120s", stderr.getvalue())

    def test_timeout_reports_every_card_and_owner(self) -> None:
        cards = [self.busy_card(0), self.busy_card(1)]
        sleeps, now = [], [0.0]
        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            with self.assertRaises(probe.NoIdleDevice) as ctx:
                probe.wait_for_idle(lambda: cards, 120.0, 600.0, sleep=sleep, clock=lambda: now[0])
        message = str(ctx.exception)
        self.assertEqual(sleeps, [120.0, 120.0, 120.0, 120.0, 120.0])
        self.assertIn("timed out after waiting 600s", message)
        for card in cards:
            self.assertIn(card.describe(), message)
        self.assertIn("python3 (pid 1, 500 MiB)", message)

    def test_probe_error_is_not_retried(self) -> None:
        calls = []
        def query():
            calls.append(1)
            raise probe.ProbeError("smi broke")
        with self.assertRaises(probe.ProbeError):
            probe.wait_for_idle(query, sleep=lambda seconds: self.fail("must not sleep"))
        self.assertEqual(len(calls), 1)


class MegatronCallerTest(unittest.TestCase):
    def test_megatron_launcher_pins_fake_smi_selection_before_docker_run(self) -> None:
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "packaging/megatron/verify").mkdir(parents=True)
            (root / "scripts").mkdir()
            for rel in ("packaging/megatron/verify/verify-megatron-backend.sh", "scripts/run_flags.py", "scripts/select_idle_device.py"):
                dst = root / rel
                dst.write_text((REPO_ROOT / rel).read_text())
                dst.chmod(0o755)
            (root / "configs.yaml").write_text("version: test\n")
            (root / ".github").mkdir()
            (root / ".github/build-config.yml").write_text(
                "run:\n  default: ''\n  vendors:\n    nvidia:\n      toolkit: '--gpus all'\n"
            )
            fake_bin = root / "bin"
            fake_bin.mkdir()
            log = root / "docker.log"
            (fake_bin / "nvidia-smi").write_text("""#!/bin/sh
case "$1" in
  -L) printf 'GPU 0: fake\\nGPU 1: fake\\nGPU 2: fake\\n' ;;
  -i)
    if [ "$2" = 0 ]; then
      printf '|   0  Fake 0 | 0000:00:00.0 Off | 0 |\\n| N/A 0C P0 1W / 1W | 999MiB / 1000MiB | 0%% Default |\\n'
      printf '| Processes:\\n|  GPU GI CI PID Type Process name GPU Memory |\\n|  0 N/A N/A 123 C python3 500MiB |\\n'
    else
      printf '|   %s  Fake %s | 0000:00:00.0 Off | 0 |\\n| N/A 0C P0 1W / 1W | 0MiB / 1000MiB | 0%% Default |\\n' "$2" "$2"
    fi ;;
esac
""")
            (fake_bin / "docker").write_text("""#!/bin/sh
if [ "$1" = run ]; then printf '%s\\n' "$*" >>"$DOCKER_LOG"; fi
exit 0
""")
            for path in fake_bin.iterdir():
                path.chmod(0o755)
            env = {"PATH": str(fake_bin) + os.pathsep + os.environ["PATH"], "DOCKER_LOG": str(log),
                   "VERIFY_IDLE_DEVICE_MAX_WAIT_SECONDS": "0", "VERIFY_IDLE_DEVICE_POLL_SECONDS": "0"}
            # A missing app image is only a snapshot mismatch; the docker run lines are what matter.
            done = subprocess.run(["bash", "packaging/megatron/verify/verify-megatron-backend.sh", "nvidia-cuda13.3",
                                   "--stack-version", "test", "--app-image", "fake-app", "--device-count", "2"],
                                  cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertIn("-e CUDA_VISIBLE_DEVICES=1,2", log.read_text())
            self.assertGreaterEqual(log.read_text().count("CUDA_VISIBLE_DEVICES=1,2"), 2)
            self.assertIn("Selected GPU 1", done.stderr)

    def test_megatron_launcher_never_starts_docker_when_all_cards_busy(self) -> None:
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "packaging/megatron/verify").mkdir(parents=True)
            (root / "scripts").mkdir()
            for rel in ("packaging/megatron/verify/verify-megatron-backend.sh", "scripts/run_flags.py", "scripts/select_idle_device.py"):
                (root / rel).write_text((REPO_ROOT / rel).read_text())
            (root / "configs.yaml").write_text("version: test\n")
            (root / ".github").mkdir()
            (root / ".github/build-config.yml").write_text("run:\n  default: ''\n  vendors:\n    nvidia:\n      toolkit: '--gpus all'\n")
            fake = root / "bin"; fake.mkdir(); log = root / "docker.log"
            (fake / "nvidia-smi").write_text("""#!/bin/sh
if [ "$1" = -L ]; then printf 'GPU 0: fake\\n'; exit 0; fi
if [ "$1" = -i ]; then printf '|   0  Fake 0 | 0000:00:00.0 Off | 0 |\\n| N/A 0C P0 1W / 1W | 999MiB / 1000MiB | 0%% Default |\\n| Processes:\\n|  GPU GI CI PID Type Process name GPU Memory |\\n|  0 N/A N/A 7 C python3 500MiB |\\n'; fi
""")
            (fake / "docker").write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >>\"$DOCKER_LOG\"\nexit 0\n")
            for f in fake.iterdir(): f.chmod(0o755)
            env = {"PATH": str(fake)+os.pathsep+os.environ["PATH"], "DOCKER_LOG": str(log),
                   "VERIFY_IDLE_DEVICE_MAX_WAIT_SECONDS": "0", "VERIFY_IDLE_DEVICE_POLL_SECONDS": "0"}
            done = subprocess.run(["bash", "packaging/megatron/verify/verify-megatron-backend.sh", "nvidia-cuda13.3", "--stack-version", "test"],
                                  cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("no idle GPU", done.stderr)
            # docker rm -f cleanup may be logged, but there must be no `docker run`.
            self.assertNotIn("run -d", log.read_text() if log.exists() else "")


class SettingsAndMainTest(unittest.TestCase):
    def test_settings_defaults_and_env_overrides(self) -> None:
        self.assertEqual(probe.load_settings({}), (120.0, 600.0))
        overridden = {probe.POLL_ENV: "0", probe.MAX_WAIT_ENV: "2.5"}
        self.assertEqual(probe.load_settings(overridden), (0.0, 2.5))
        for name, value in ((probe.POLL_ENV, "abc"), (probe.POLL_ENV, "-1"), (probe.MAX_WAIT_ENV, "nan")):
            with self.subTest(name=name), self.assertRaises(probe.ProbeError):
                probe.load_settings({name: value})

    def test_main_docker_env_and_unpinned_warning(self) -> None:
        ascend_runner, _ = SAMPLES["ascend"]()
        evas_runner, _ = SAMPLES["evas"]()
        cases = [
            ("ascend", probe.probe_vendor("ascend", ascend_runner), "ASCEND_VISIBLE_DEVICES=2,3", "Selected NPU 1"),
            ("evas", probe.probe_vendor("evas", evas_runner), "", "not pinned in the container"),
        ]
        for vendor, cards, expected_out, expected_err in cases:
            with self.subTest(vendor=vendor):
                stdout, stderr = io.StringIO(), io.StringIO()
                with mock.patch.object(probe, "probe_vendor", return_value=cards), redirect_stdout(stdout), redirect_stderr(stderr):
                    rc = probe.main([vendor, "--docker-env"])
                self.assertEqual(rc, 0)
                self.assertEqual(stdout.getvalue().strip(), expected_out)
                self.assertIn(expected_err, stderr.getvalue())

    def test_main_probe_error_returns_1(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(probe, "probe_vendor", side_effect=probe.ProbeError("smi broke")), redirect_stdout(stdout), redirect_stderr(stderr):
            rc = probe.main(["nvidia"])
        self.assertEqual(rc, 1)
        self.assertIn("Error: smi broke", stderr.getvalue())

    def test_main_env_overrides_control_retry_and_max_wait(self) -> None:
        busy = [WaitTest.busy_card(0)]
        idle = [WaitTest.idle_card(0)]
        for env in ({probe.POLL_ENV: "0", probe.MAX_WAIT_ENV: "600"},
                    {probe.LEGACY_POLL_ENV: "0", probe.LEGACY_MAX_WAIT_ENV: "600"}):
            stdout, stderr = io.StringIO(), io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch.object(probe, "probe_vendor", side_effect=[busy, idle]), redirect_stdout(stdout), redirect_stderr(stderr):
                rc = probe.main(["nvidia"])
            self.assertEqual(rc, 0)
            self.assertEqual(stdout.getvalue().strip(), "0")
            self.assertIn("retrying in 0s", stderr.getvalue())
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {probe.MAX_WAIT_ENV: "0"}), mock.patch.object(probe, "probe_vendor", return_value=busy), redirect_stdout(stdout), redirect_stderr(stderr):
            rc = probe.main(["nvidia"])
        self.assertEqual(rc, 1)
        self.assertIn("timed out after waiting 0s", stderr.getvalue())
