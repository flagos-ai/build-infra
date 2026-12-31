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

"""Pick the first idle accelerator on a verification node.

Read-only node-side probe for the vLLM verify launcher.  Prints the selected
numeric device index on stdout and diagnostics on stderr.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

# A card is idle only when its SMI shows no compute process, low memory use,
# and low utilization.  The memory bound allows for driver reservations
# (ROCm reports ~26 MiB on an idle card) while rejecting real workloads.
MAX_IDLE_MEMORY_USED_MIB = 1024.0
MAX_IDLE_UTILIZATION_PCT = 5.0
PROBE_TIMEOUT_SECONDS = 60

_VALUE_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([A-Za-z%]+)?\s*$")


class ProbeError(RuntimeError):
    """A device query failed or found no usable device."""


@dataclass(frozen=True)
class ComputeProcess:
    pid: str
    name: str
    used_mib: Optional[float] = None

    def describe(self) -> str:
        used = "" if self.used_mib is None else ", {} MiB".format(_fmt(self.used_mib))
        return "{} (pid {}{})".format(self.name, self.pid, used)


@dataclass(frozen=True)
class DeviceState:
    index: int
    used_mib: float
    total_mib: Optional[float]
    utilization_pct: Optional[float]
    processes: Tuple[ComputeProcess, ...] = ()
    label: str = "GPU"

    @property
    def is_idle(self) -> bool:
        return (
            not self.processes
            and self.used_mib <= MAX_IDLE_MEMORY_USED_MIB
            and (
                self.utilization_pct is None
                or self.utilization_pct <= MAX_IDLE_UTILIZATION_PCT
            )
        )

    def describe(self) -> str:
        memory = _fmt(self.used_mib)
        if self.total_mib is not None:
            memory += "/{}".format(_fmt(self.total_mib))
        utilization = (
            "unknown"
            if self.utilization_pct is None
            else "{}%".format(_fmt(self.utilization_pct))
        )
        users = (
            ", ".join(proc.describe() for proc in self.processes)
            if self.processes
            else "no compute process reported"
        )
        return "{} {}: {} MiB used, {} utilization, {}".format(
            self.label, self.index, memory, utilization, users
        )


def _fmt(value: float) -> str:
    return str(int(value)) if value == int(value) else "{:.1f}".format(value)


def _run(command: Sequence[str]) -> str:
    try:
        result = subprocess.run(
            list(command),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ProbeError("{} was not found on PATH".format(command[0])) from exc
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(
            "{} timed out after {}s".format(" ".join(command), PROBE_TIMEOUT_SECONDS)
        ) from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()[:500]
        raise ProbeError(
            "{} failed with exit code {}{}".format(
                " ".join(command),
                result.returncode,
                ": " + detail if detail else "",
            )
        )
    return result.stdout


def _number(value: Any, field: str) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("value")
        if value is None:
            return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text.upper() in ("", "N/A", "[N/A]"):
        return None
    match = _VALUE_RE.match(text)
    if not match:
        raise ProbeError("cannot parse {} from {!r}".format(field, value))
    return float(match.group(1))


def _mib(value: Any, field: str, default_unit: str = "MiB") -> Optional[float]:
    """Parse an SMI measurement and convert it to MiB.

    ROCm labels binary MiB as MB (49136 MB for 49,136 MiB), so MB is MiB.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        number = _number(value.get("value"), field)
        unit = value.get("unit") or default_unit
    elif isinstance(value, (int, float)):
        number, unit = float(value), default_unit
    else:
        text = str(value).strip()
        if text.upper() in ("", "N/A", "[N/A]"):
            return None
        match = _VALUE_RE.match(text)
        if not match:
            raise ProbeError("cannot parse {} from {!r}".format(field, value))
        number, unit = float(match.group(1)), match.group(2) or default_unit
    if number is None:
        return None
    unit = str(unit).lower()
    if unit in ("b", "byte", "bytes"):
        return number / (1024.0 * 1024.0)
    if unit in ("kb", "kib"):
        return number / 1024.0
    if unit in ("mb", "mib"):
        return number
    if unit in ("gb", "gib"):
        return number * 1024.0
    raise ProbeError("unsupported unit {!r} for {}".format(unit, field))


def _required_mib(value: Any, field: str, default_unit: str = "MiB") -> float:
    parsed = _mib(value, field, default_unit)
    if parsed is None:
        raise ProbeError("SMI output is missing {}".format(field))
    return parsed


def _load_json(output: str, tool: str) -> Any:
    try:
        return json.loads(output)
    except (TypeError, ValueError) as exc:
        raise ProbeError("{} returned invalid JSON: {}".format(tool, exc)) from exc


def parse_xpu_smi_xml(output: str) -> List[DeviceState]:
    """Parse ``xpu-smi -q -x`` into ordered device states."""
    try:
        root = ET.fromstring(output)
    except ET.ParseError as exc:
        raise ProbeError("xpu-smi returned invalid XML: {}".format(exc)) from exc

    devices = []
    for node in root.findall("xpu"):
        index = _number(node.findtext("minor_number"), "minor_number")
        if index is None:
            raise ProbeError("xpu-smi output is missing minor_number")
        processes = []
        for proc in node.findall("processes/process_info"):
            used = _required_mib(proc.findtext("used_memory"), "process used_memory")
            processes.append(
                ComputeProcess(
                    pid=(proc.findtext("pid") or "unknown").strip(),
                    name=(proc.findtext("process_name") or "unknown").strip(),
                    used_mib=used,
                )
            )
        devices.append(
            DeviceState(
                index=int(index),
                used_mib=_required_mib(
                    node.findtext("fb_memory_usage/used"), "fb_memory_usage.used"
                ),
                total_mib=_required_mib(
                    node.findtext("fb_memory_usage/total"), "fb_memory_usage.total"
                ),
                utilization_pct=_number(
                    node.findtext("utilization/xpu_util"), "xpu_util"
                ),
                processes=tuple(processes),
                label="XPU",
            )
        )
    if not devices:
        raise ProbeError("xpu-smi reported no XPU devices")
    devices.sort(key=lambda device: device.index)
    return devices


def parse_nvidia_smi(gpu_output: str, process_output: str) -> List[DeviceState]:
    """Parse NVIDIA GPU and compute-process CSV queries."""
    gpu_rows = [
        [cell.strip() for cell in row]
        for row in csv.reader(io.StringIO(gpu_output), skipinitialspace=True)
        if any(cell.strip() for cell in row)
    ]
    if not gpu_rows:
        raise ProbeError("nvidia-smi reported no GPU devices")

    process_map: Dict[str, List[ComputeProcess]] = {}
    for row in csv.reader(io.StringIO(process_output), skipinitialspace=True):
        row = [cell.strip() for cell in row]
        if not any(row) or (len(row) == 1 and "no running" in row[0].lower()):
            continue
        if len(row) < 4:
            raise ProbeError(
                "unexpected nvidia-smi compute-process row: {!r}".format(row)
            )
        process_map.setdefault(row[0], []).append(
            ComputeProcess(
                pid=row[1] or "unknown",
                name=",".join(row[2:-1]).strip() or "unknown",
                used_mib=_required_mib(row[-1], "compute_apps.used_memory"),
            )
        )

    devices = []
    seen = set()
    for row in gpu_rows:
        if len(row) < 5:
            raise ProbeError("unexpected nvidia-smi GPU row: {!r}".format(row))
        index = _number(row[0], "GPU index")
        if index is None:
            raise ProbeError(
                "nvidia-smi returned an invalid GPU index: {!r}".format(row[0])
            )
        seen.add(row[1])
        devices.append(
            DeviceState(
                index=int(index),
                used_mib=_required_mib(row[2], "memory.used"),
                total_mib=_required_mib(row[3], "memory.total"),
                utilization_pct=_number(row[4], "utilization.gpu"),
                processes=tuple(process_map.get(row[1], ())),
            )
        )
    unknown = sorted(set(process_map) - seen)
    if unknown:
        raise ProbeError(
            "nvidia-smi reported compute processes for unknown GPU UUID(s): {}".format(
                ", ".join(unknown)
            )
        )
    devices.sort(key=lambda device: device.index)
    return devices


def _amd_processes(process_output: str) -> Dict[int, List[ComputeProcess]]:
    data = _load_json(process_output, "amd-smi process")
    if isinstance(data, dict):
        data = data.get("gpu_data") or data.get("processes") or [data]
    if not isinstance(data, list):
        raise ProbeError("amd-smi process output is not a list of GPUs")
    process_map: Dict[int, List[ComputeProcess]] = {}
    for group in data:
        if not isinstance(group, dict):
            continue
        try:
            index = int(group.get("gpu"))
        except (TypeError, ValueError) as exc:
            raise ProbeError("amd-smi process output has no valid GPU index") from exc
        for entry in group.get("process_list") or []:
            info = entry.get("process_info", entry) if isinstance(entry, dict) else None
            if isinstance(info, str):
                if "no running" in info.lower():
                    continue
                proc = ComputeProcess("unknown", info)
            elif isinstance(info, dict) and info:
                marker = info.get("process_info")
                if isinstance(marker, str) and "no running" in marker.lower():
                    continue
                proc = ComputeProcess(
                    str(info.get("pid") or info.get("process_id") or "unknown"),
                    str(info.get("name") or info.get("process_name") or "unknown"),
                )
            else:
                continue
            process_map.setdefault(index, []).append(proc)
    return process_map


def parse_amd_smi_json(metric_output: str, process_output: str) -> List[DeviceState]:
    """Parse ``amd-smi metric -m -u --json`` and ``amd-smi process --json``."""
    metric_data = _load_json(metric_output, "amd-smi metric")
    gpu_data = metric_data.get("gpu_data") if isinstance(metric_data, dict) else None
    if not isinstance(gpu_data, list) or not gpu_data:
        raise ProbeError("amd-smi reported no GPU devices")
    process_map = _amd_processes(process_output)

    devices, seen = [], set()
    for item in gpu_data:
        if not isinstance(item, dict):
            raise ProbeError("amd-smi metric entry is not an object")
        try:
            index = int(item.get("gpu"))
        except (TypeError, ValueError) as exc:
            raise ProbeError("amd-smi metric entry has no valid GPU index") from exc
        seen.add(index)
        usage = item.get("usage") or {}
        gfx = usage.get("gfx_activity") if isinstance(usage, dict) else None
        mem = item.get("mem_usage") or {}
        used = mem.get("used_vram") if isinstance(mem, dict) else None
        if used is None and isinstance(mem, dict):
            used = mem.get("used_visible_vram")
        devices.append(
            DeviceState(
                index=index,
                used_mib=_required_mib(used, "mem_usage.used_vram"),
                total_mib=_mib(mem.get("total_vram") if isinstance(mem, dict) else None, "total_vram"),
                utilization_pct=_number(gfx, "usage.gfx_activity"),
                processes=tuple(process_map.get(index, ())),
            )
        )
    unknown = sorted(set(process_map) - seen)
    if unknown:
        raise ProbeError(
            "amd-smi reported compute processes for unknown GPU index(es): {}".format(
                ", ".join(str(index) for index in unknown)
            )
        )
    devices.sort(key=lambda device: device.index)
    return devices


def _probe_rocm_smi() -> List[DeviceState]:
    payload = _load_json(
        _run(["rocm-smi", "--showmeminfo", "vram", "--showuse", "--json"]),
        "rocm-smi",
    )
    pids = _run(["rocm-smi", "--showpids"])
    if "No KFD PIDs currently running" not in pids:
        # rocm-smi does not reliably map KFD PIDs to individual cards, so do
        # not guess when any compute process is present.
        active = " ".join(line.strip() for line in pids.splitlines() if line.strip())
        raise ProbeError(
            "rocm-smi reported active KFD processes and cannot map them to cards "
            "({}); install amd-smi for per-card process mapping".format(active[:500])
        )
    if not isinstance(payload, dict):
        raise ProbeError("rocm-smi output is not a JSON object")
    devices = []
    for key, card in payload.items():
        match = re.match(r"^card(\d+)$", str(key))
        if not match or not isinstance(card, dict):
            continue
        devices.append(
            DeviceState(
                index=int(match.group(1)),
                used_mib=_required_mib(
                    card.get("VRAM Total Used Memory (B)"), "VRAM used", "B"
                ),
                total_mib=_mib(card.get("VRAM Total Memory (B)"), "VRAM total", "B"),
                utilization_pct=_number(card.get("GPU use (%)"), "GPU use"),
            )
        )
    if not devices:
        raise ProbeError("rocm-smi reported no GPU devices")
    devices.sort(key=lambda device: device.index)
    return devices


def _probe_amd() -> List[DeviceState]:
    try:
        return parse_amd_smi_json(
            _run(["amd-smi", "metric", "-m", "-u", "--json"]),
            _run(["amd-smi", "process", "--json"]),
        )
    except ProbeError as amd_error:
        try:
            return _probe_rocm_smi()
        except ProbeError as rocm_error:
            raise ProbeError(
                "amd-smi probe failed ({}); rocm-smi fallback failed ({})".format(
                    amd_error, rocm_error
                )
            ) from rocm_error


def _probe_nvidia_smi() -> List[DeviceState]:
    return parse_nvidia_smi(
        _run(
            [
                "nvidia-smi",
                "--query-gpu=index,uuid,memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ]
        ),
        _run(
            [
                "nvidia-smi",
                "--query-compute-apps=gpu_uuid,pid,process_name,used_memory",
                "--format=csv,noheader,nounits",
            ]
        ),
    )


_PROBES = {
    "amd": _probe_amd,
    "kunlunxin": lambda: parse_xpu_smi_xml(_run(["xpu-smi", "-q", "-x"])),
    "nvidia": _probe_nvidia_smi,
}


def select_idle_device(devices: Sequence[DeviceState]) -> DeviceState:
    if not devices:
        raise ProbeError("device probe returned no devices")
    for device in devices:
        if device.is_idle:
            return device
    raise ProbeError(
        "no idle device found (idle requires no compute process, "
        "<= {} MiB used, and <= {}% utilization): {}".format(
            _fmt(MAX_IDLE_MEMORY_USED_MIB),
            _fmt(MAX_IDLE_UTILIZATION_PCT),
            "; ".join(device.describe() for device in devices),
        )
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Select the first idle accelerator for node-side verification."
    )
    parser.add_argument("vendor", choices=sorted(_PROBES))
    args = parser.parse_args(argv)
    try:
        print(select_idle_device(_PROBES[args.vendor]()).index)
    except ProbeError as exc:
        print("Error: {}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
