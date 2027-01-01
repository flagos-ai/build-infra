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

"""Select idle accelerator(s) for app verify launchers (vLLM, Megatron).

SMI commands and the 120s/600s retry defaults follow FlagGems
tools/gpu_check_<vendor>.sh.  A card is idle when it has no compute process,
where the SMI exposes compute processes cheaply; the first such device is
selected; `--count N` picks the first N idle devices in that order.
Vendors whose SMI reports no process list keep the first-device rule.
Memory usage and utilization are diagnostics only.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

DEFAULT_POLL_SECONDS = 120.0
DEFAULT_MAX_WAIT_SECONDS = 600.0
POLL_ENV = "VERIFY_IDLE_DEVICE_POLL_SECONDS"
MAX_WAIT_ENV = "VERIFY_IDLE_DEVICE_MAX_WAIT_SECONDS"
LEGACY_POLL_ENV = "VLLM_VERIFY_DEVICE_POLL_SECONDS"
LEGACY_MAX_WAIT_ENV = "VLLM_VERIFY_DEVICE_MAX_WAIT_SECONDS"
CAPTURE_TIMEOUT = 120


class ProbeError(RuntimeError):
    """The SMI query failed or returned unusable output."""


class NoIdleDevice(ProbeError):
    """The query worked, but no device became idle."""


@dataclass(frozen=True)
class Proc:
    pid: str
    name: str
    mem: float | None = None

    def __str__(self) -> str:
        bits = ([f"pid {self.pid}"] if self.pid else []) + ([f"{_fmt(self.mem)} MiB"] if self.mem is not None else [])
        return f"{self.name or 'unknown'} ({', '.join(bits)})" if bits else (self.name or "unknown")


@dataclass(frozen=True)
class Card:
    index: int
    used: float
    total: float
    util: float | None
    procs: tuple[Proc, ...]
    pins: tuple[int, ...]
    label: str
    proc_known: bool = True

    def idle(self) -> bool:
        return not self.procs

    def describe(self) -> str:
        util = "util n/a" if self.util is None else f"util {_fmt(self.util)}%"
        procs = ("processes: " + ", ".join(map(str, self.procs)) if self.procs else "no compute process" if self.proc_known
                 else "compute processes not reported by SMI (first device kept, no process check)")
        pins = f" [pins {','.join(map(str, self.pins))}]" if self.pins != (self.index,) else ""
        return f"{self.label} {self.index}{pins}: {_fmt(self.used)}/{_fmt(self.total)} MiB used, {util}, {procs}"


NUM = r"\d+(?:\.\d+)?"
UNIT = r"[KMGTP]?i?B"
PUNIT = r"[KMGTP]?i?B?"
PAIR = rf"\|\s*(?P<used>{NUM})\s*(?P<used_unit>{UNIT})\s*/\s*(?P<total>{NUM})\s*(?P<total_unit>{UNIT})\s*\|\s*(?P<util>{NUM})%"
CARD_PAIR = rf"^\|\s*(?P<card>\d+)\s[^\n]*\n[^\n]*\|\s*(?P<used>{NUM})\s*(?P<used_unit>{UNIT})\s*/\s*(?P<total>{NUM})\s*(?P<total_unit>{UNIT})\s*\|\s*(?P<util>{NUM})%"
SECTION = r"Process(?:es)?:"
GI_PROC = rf"^\|\s*(?P<card>\d+)\s+\S+\s+\S+\s+(?P<pid>\d+)\s+\S+\s+(?P<name>.+?)\s+(?P<used>{NUM}|\[?N/A\]?)\s*(?P<used_unit>{PUNIT})?\s*\|"
SIMPLE_PROC = rf"^\s*\|?\s*(?P<card>\d+)\s+(?P<pid>\d+)\s+(?P<name>.+?)\s+(?P<used>{NUM}|\[?N/A\]?)\s*(?P<used_unit>{PUNIT})?\s*\|?\s*$"
ASCEND_MEM = rf"^\|\s*(?P<card>\d+)\s+\S+[^\n]*\n\|\s*\d+(?:\s+(?P<pin>\d+))?\s*\|[^\n]*\|\s*(?P<util>{NUM})\s+\d+\s*/\s*\d+\s+(?P<used>{NUM})\s*/\s*(?P<total>{NUM})"
ASCEND_PROC = rf"^\|\s*(?P<card>\d+)(?:\s+\d+)?\s*\|?\s*(?P<pid>\d+)\s*\|?\s*(?P<name>.+?)\s*\|?\s*(?P<used>{NUM})\s*\|"
METAX_MEM = rf"^\|\s*(?P<card>\d+)\s+[^|\n]*\|[^|\n]*\|[^|\n]*\|\s*(?P<util>{NUM})%[^\n]*\n[^\n]*\|\s*(?P<used>{NUM})\s*/\s*(?P<total>{NUM})\s*MiB"
MTHREADS_MEM = rf"Total\s*:\s*(?P<total>{NUM})\s*(?P<total_unit>{UNIT})\s*\n\s*Used\s*:\s*(?P<used>{NUM})\s*(?P<used_unit>{UNIT})"
HYGON_RE = (
    rf"HCU\[(?P<card>\d+)\][^\n]*Total Memory \(MiB\):\s*(?P<total>{NUM})",
    rf"HCU\[(?P<card>\d+)\][^\n]*Total Used Memory \(MiB\):\s*(?P<used>{NUM})",
    rf"HCU\[(?P<card>\d+)\][^\n]*HCU use \(%\):\s*(?P<util>{NUM})",
)
CN_MEM = rf"^\|\s*(?P<card>\d+)\s+[^|\n]*\|[^|\n]*\|\s*(?P<util>{NUM})\s*%[^\n]*\n[^\n]*\|\s*(?P<used>{NUM})\s*MiB\s*/\s*(?P<total>{NUM})\s*MiB"
CN_PROC = rf"^\|\s*(?P<card>\d+)\s+\S+\s+(?P<pid>\d+)\s+(?P<name>.+?)\s+(?P<used>{NUM}|\[?N/A\]?)\s*(?P<used_unit>{PUNIT})?\s*\|"
TSM_MEM = rf"^\|\s*(?:(?P<card>\d+)\s+[^|\n]*?)?\|\s*(?P<pin>\d+)\s+[^|\n]*?\s+(?P<used>{NUM})\s*M\s*/\s*(?P<total>{NUM})\s*M\s+(?P<util>{NUM})%"
ENF_TOTAL = rf"Device Mem Info\s+Total Size\s*:\s*(?P<total>{NUM})\s*MiB"
ENF_USED = rf"Used Size\s*:\s*(?P<used>{NUM})\s*MiB"
ENF_PROC = r"^\*?(?P<card>\d+)\s+(?P<pid>\d+)\s+\S+\s+\S+\s+(?P<name>.+?)\s*$"
LIST_GPU = r"^GPU\s+(?P<card>\d+)\s*:"
LIST_PPU = r"^\s*(?:PPU\s*)?(?P<card>\d+)\s*:"
LIST_ENF = r"^\s*(?P<card>\d+)\s+\S+\s+\S+\s+\S+\s+[0-9A-Fa-f]{4}:"

MUSA = (("MUSA_INSTALL_PATH", "/usr/local/musa"),)
HYGON_PATHS = ("/opt/hyhal/bin", "/opt/dtk-26.10/.hyhal/bin", "/opt/dtk-26.04/.hyhal/bin", "/opt/dtk-25.04.4/.hyhal/bin", "/usr/local/hyhal/bin")
CORE_X = (("/usr/local/corex/bin", "/usr/local/corex-4.5.0/bin"), ("/usr/local/corex/lib",))
XPU = (("XPU_HOME", "/usr/local/xpu"),)
KUIPER = (("KUIPER_HOME", "/home/secure/runtime/kuiper"),)
EVAS = (("EVAS_SDK_ROOT", "/opt/evas"),)


# Shared descriptor defaults; a vendor row only lists its quirks.
DEFAULTS: dict[str, Any] = dict(label="GPU", pins=(), kind="text", mem=(), mem_re=(), proc=(), proc_re=(SIMPLE_PROC,), section=SECTION,
                                fallback=(), list_cmd=(), list_re="", env=(), paths=(), libs=())

# One row per vendor.  Commands mirror FlagGems tools/gpu_check_<vendor>.sh; quirks are
# plain fields (command templates, regexes with the group names used by the generic
# readers).  Informational memory/util are parsed only for the report.
VENDORS: dict[str, dict[str, Any]] = {
    "amd": dict(label="GPU", pins=("HIP_VISIBLE_DEVICES",), kind="json", mem=(("rocm-smi", "--showmeminfo", "vram", "--json"),), proc=("amd-smi", "process", "--json"), fallback=("rocm-smi", "--showpids")),
    "nvidia": dict(label="GPU", pins=("CUDA_VISIBLE_DEVICES",), list_cmd=("nvidia-smi", "-L"), list_re=LIST_GPU, mem=(("nvidia-smi", "-i", "{idx}"),), mem_re=(PAIR,), proc_re=(GI_PROC,)),
    "ascend": dict(label="NPU", pins=("ASCEND_VISIBLE_DEVICES",), mem=(("npu-smi", "info"),), mem_re=(ASCEND_MEM,), section=r"Process id", proc_re=(ASCEND_PROC,)),
    "hygon": dict(label="DCU", pins=("DCU_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES"), mem=(("hy-smi", "--showmeminfo", "vram"), ("hy-smi", "--showuse")), mem_re=HYGON_RE, fallback=("hy-smi", "--showpids"), paths=HYGON_PATHS),
    "metax": dict(label="GPU", pins=("MACA_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES"), mem=(("mx-smi",),), mem_re=(METAX_MEM,)),
    "mthreads": dict(label="GPU", pins=("MTHREADS_VISIBLE_DEVICES", "MUSA_VISIBLE_DEVICES"), env=MUSA, paths=("$MUSA_INSTALL_PATH/bin",), libs=("$MUSA_INSTALL_PATH/lib",), list_cmd=("mthreads-gmi", "-L"), list_re=LIST_GPU, mem=(("mthreads-gmi", "-q", "-d", "MEMORY", "-i", "{idx}"),), mem_re=(MTHREADS_MEM,), proc=("mthreads-gmi",)),
    "iluvatar": dict(label="GPU", pins=("IX_VISIBLE_DEVICES",), kind="csv", paths=CORE_X[0], libs=CORE_X[1], mem=(("ixsmi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"), ("ixsmi", "--query-gpu=memory.total", "--format=csv,noheader,nounits")), proc=("ixsmi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits")),
    "cambricon": dict(label="MLU", pins=("MLU_VISIBLE_DEVICES",), mem=(("cnmon",),), mem_re=(CN_MEM,), proc_re=(CN_PROC,)),
    "kunlunxin": dict(label="XPU", pins=("CXPU_VISIBLE_DEVICES",), env=XPU, paths=("$XPU_HOME/bin",), libs=("$XPU_HOME/lib",), mem=(("xpu-smi",),), mem_re=(CARD_PAIR,), proc_re=(GI_PROC,)),
    "tsingmicro": dict(label="NPU", pins=("TSINGMICRO_VISIBLE_DEVICES", "TXDA_VISIBLE_DEVICES"), env=KUIPER, paths=("$KUIPER_HOME/bin",), libs=("$KUIPER_HOME/lib",), mem=(("tsm_smi",),), mem_re=(TSM_MEM,)),
    "enflame": dict(label="GCU", pins=("ENFLAME_VISIBLE_DEVICES", "TENCENT_VISIBLE_DEVICES"), list_cmd=("efsmi", "-L"), list_re=LIST_ENF, mem=(("efsmi", "-i", "{idx}", "-q", "-d", "MEMORY"),), mem_re=(ENF_TOTAL, ENF_USED), proc=("efsmi", "pmon", "-c", "1"), proc_re=(ENF_PROC,), section=""),
    "sunrise": dict(label="GPU", pins=("TANG_VISIBLE_DEVICES",), mem=(("pt_smi",),), mem_re=(CARD_PAIR,), proc_re=(GI_PROC,)),
    "evas": dict(label="TPU", env=EVAS, paths=("$EVAS_SDK_ROOT/tools/ev-smi/bin",), mem=(("ev-smi",),), mem_re=(CARD_PAIR,)),
    "thead": dict(label="PPU", pins=("CUDA_VISIBLE_DEVICES",), list_cmd=("ppu-smi", "-L"), list_re=LIST_PPU, mem=(("ppu-smi", "-i", "{idx}"),), mem_re=(PAIR,), proc_re=(GI_PROC,)),
}


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def _num(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    match = re.match(r"\s*[-+]?\d+(?:\.\d+)?", str(value)) if value is not None else None
    return float(match.group(0)) if match else None


def _mib(value: Any, unit: str = "MiB") -> float:
    if isinstance(value, dict):
        value = f"{value.get('value', value.get('VALUE', ''))} {value.get('unit', value.get('UNIT', unit))}"
    match = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)\s*([A-Za-z]*)\s*$", str(value))
    if not match:
        raise ProbeError(f"cannot parse memory value {value!r}")
    number, mark = float(match.group(1)), match.group(2) or unit
    key = mark.upper()
    if key in ("B", "BYTE", "BYTES"):
        return number / 1048576.0
    factor = {"K": 1.0 / 1024.0, "M": 1.0, "G": 1024.0, "T": 1048576.0}.get(key.rstrip("B").rstrip("I"))
    if factor is None:
        raise ProbeError(f"unknown memory unit {mark!r}")
    return number * factor


def _no_proc(value: Any) -> bool:
    text = str(value).strip().strip("|").strip().lower()
    if re.search(r"\bno\b.*\b(?:process(?:es)?|pids?)\b", text) and len(text) < 100:
        return True
    return not text or text in ("n/a", "na", "-", "none", "[n/a]")


def _proc_mem(value: Any, unit: str = "MiB") -> float | None:
    try:
        return None if value in (None, "") or _no_proc(value) else _mib(value, unit)
    except ProbeError:
        return None


def _expand(text: str, env: Mapping[str, str]) -> str:
    return re.sub(r"\$\{?(\w+)\}?", lambda m: env.get(m.group(1), ""), text)


def _spec(vendor: str) -> dict[str, Any]:
    """Table row with the shared defaults filled in."""
    return {**DEFAULTS, **VENDORS[vendor]}


def _environment(spec: dict[str, Any]) -> dict[str, str]:
    env = {**os.environ, **{name: os.environ.get(name, default) for name, default in spec["env"]}}
    for var, entries in (("PATH", spec["paths"]), ("LD_LIBRARY_PATH", spec["libs"])):
        env[var] = os.pathsep.join(p for p in (*map(lambda e: _expand(e, env), entries), env.get(var, "")) if p)
    return env


def _capture(argv: Sequence[str], env: Mapping[str, str], timeout: int = CAPTURE_TIMEOUT) -> str:
    try:
        done = subprocess.run(list(argv), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout, check=False, env=dict(env))
    except FileNotFoundError as exc:
        raise ProbeError(f"{argv[0]} was not found on PATH") from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProbeError(f"failed to run {' '.join(argv)}: {exc}") from exc
    if done.returncode:
        detail = (done.stderr or done.stdout or "").strip()
        raise ProbeError(f"{' '.join(argv)} exited {done.returncode}" + (f": {detail}" if detail else ""))
    return done.stdout


def _json_load(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProbeError(f"{what} did not return valid JSON: {exc}") from exc


def _key_unit(key: str, default: str = "B") -> str:
    if "byte" in key.lower():
        return "B"
    match = re.search(r"([KMGTP]?i?B)\b", key, re.I)
    return match.group(1) if match else default


def _json_mem(spec: dict[str, Any], text: str) -> list[dict[str, Any]]:
    label = spec["label"]
    data = _json_load(text, f"{label} SMI")
    if isinstance(data, dict) and "gpu_data" in data:
        items = list(enumerate(data["gpu_data"]))
    elif isinstance(data, list):
        items = list(enumerate(data))
    elif isinstance(data, dict):
        items = list(data.items())
    else:
        raise ProbeError(f"{label} SMI returned unexpected JSON")
    rows = []
    for key, item in items:
        if not isinstance(item, dict):
            continue
        card = _num(item.get("gpu", item.get("index")))
        found = re.search(r"(\d+)$", str(key)) if card is None else None
        card = int(found.group(1)) if found else card
        if card is None:
            continue
        used = total = util = None
        for name, value in item.items():
            low = name.lower()
            if "used" in low and ("mem" in low or "vram" in low):
                used = _mib(value, _key_unit(name))
            elif "total" in low and ("mem" in low or "vram" in low):
                total = _mib(value, _key_unit(name))
            elif "use" in low or "util" in low:
                util = _num(value)
        if total is not None and used is not None:
            rows.append({"card": int(card), "pin": int(card), "used": used, "total": total, "util": util})
    if not rows:
        raise ProbeError(f"{label} SMI returned no device memory")
    return rows


def _json_procs(spec: dict[str, Any], text: str) -> tuple[dict[int, list[Proc]], list[Proc], bool]:
    label = spec["label"]
    data = _json_load(text, f"{label} process query")
    items = data if isinstance(data, list) else data.get("gpu_data", []) if isinstance(data, dict) else []
    by_card: dict[int, list[Proc]] = {}
    shared: list[Proc] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        card = _num(item.get("gpu", item.get("gpu_id", item.get("index"))))
        for entry in item.get("process_list") or item.get("processes") or [item]:
            info = entry.get("process_info", entry) if isinstance(entry, dict) else None
            if isinstance(info, str):
                name, pid, raw = info, entry.get("pid", ""), entry.get("vram_used")
            elif isinstance(info, dict):
                name = str(info.get("name") or info.get("process_name") or info.get("cmd") or "")
                pid, raw = info.get("pid") or info.get("process_id") or entry.get("pid") or "", info.get("vram_used", info.get("used_memory", info.get("memory")))
            else:
                continue
            if not _no_proc(name):
                proc = Proc(str(pid), name, _proc_mem(raw, "B"))
                (by_card.setdefault(int(card), []) if card is not None else shared).append(proc)
    return by_card, shared, True


def _csv_mem(spec: dict[str, Any], texts: Sequence[str]) -> list[dict[str, Any]]:
    label = spec["label"]
    if len(texts) != 2:
        raise ProbeError(f"{label} SMI expected used and total queries")
    columns = []
    for text in texts:
        values = [_mib(next(csv.reader([line]))[0].strip()) for line in text.splitlines() if line.strip()]
        if not values:
            raise ProbeError(f"{label} SMI returned no memory values")
        columns.append(values)
    if len(columns[0]) != len(columns[1]):
        raise ProbeError(f"{label} SMI returned mismatched memory columns")
    return [{"card": i, "pin": i, "used": u, "total": t, "util": None} for i, (u, t) in enumerate(zip(*columns))]


def _csv_procs(spec: dict[str, Any], text: str) -> tuple[dict[int, list[Proc]], list[Proc], bool]:
    by_card: dict[int, list[Proc]] = {}
    shared: list[Proc] = []
    seen = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _no_proc(line):
            continue
        parts = [part.strip() for part in next(csv.reader([line]))]
        if not parts or any(_no_proc(part) for part in parts):
            continue
        if parts[0].lower() in ("pid", "gpu", "gpu_uuid", "index"):
            seen = True
            continue
        card = None
        if len(parts) >= 4 and parts[0].isdigit() and parts[1].isdigit():
            card, parts = int(parts[0]), parts[1:]
        elif len(parts) < 3 or not parts[0].isdigit():
            continue
        pid, name, used = parts[0], ",".join(parts[1:-1]), parts[-1]
        if pid.isdigit():
            proc = Proc(pid, name, _proc_mem(used))
            (by_card.setdefault(card, []) if card is not None else shared).append(proc)
    if by_card or shared or seen or not text.strip():
        return by_card, shared, True
    return by_card, shared, any(line.strip() and _no_proc(line) for line in text.splitlines())


def _shared_procs(text: str) -> tuple[list[Proc], bool]:
    if not text.strip():
        return [], True
    procs: list[Proc] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("=", "-")) or _no_proc(line):
            continue
        match = re.search(r"\bPIDs?\s*[:=]?\s*(?P<pids>\d+(?:[\s,]+(?:\d+))*)", line, re.I)
        if match:
            owner = re.search(r"(?:Process Name|Name)\s*[:=]?\s*([^,|]+)", line[match.end():], re.I)
            procs.extend(Proc(pid, owner.group(1).strip() if owner else "unknown") for pid in re.findall(r"\d+", match.group("pids")))
            continue
        match = re.search(r"process\s*id\s*[:=]?\s*(?P<pid>\d+).*?(?:process\s*name|name)\s*[:=]?\s*(?P<name>[^,|\n]+)", line, re.I)
        if match:
            procs.append(Proc(match.group("pid"), match.group("name").strip()))
            continue
        match = re.match(r"^(?:\w+\[\d+\]\s*[:=]?\s*)?(?P<pid>\d+)\s+(?P<name>.+?)\s*$", line)
        if match and not _no_proc(match.group("name")):
            procs.append(Proc(match.group("pid"), re.split(r"\s{2,}|\t", match.group("name").strip())[0]))
    if procs:
        return procs, True
    return [], any(line.strip() and _no_proc(line) for line in text.splitlines())


def _text_mem(spec: dict[str, Any], texts: Sequence[str], default_card: int | None = None) -> list[dict[str, Any]]:
    rows: dict[tuple[int, int], dict[str, Any]] = {}
    for text in texts:
        last_card = default_card
        for pattern in spec["mem_re"]:
            for match in re.finditer(pattern, text, re.M):
                groups = match.groupdict()
                if groups.get("card") not in (None, ""):
                    last_card = int(groups["card"])
                if last_card is None:
                    continue
                pin = int(groups["pin"]) if groups.get("pin") not in (None, "") else last_card
                row = rows.setdefault((last_card, pin), {"card": last_card, "pin": pin})
                for field in ("used", "total"):
                    if groups.get(field) not in (None, ""):
                        row[field] = _mib(groups[field], groups.get(f"{field}_unit") or "MiB")
                if groups.get("util") not in (None, ""):
                    row["util"] = _num(groups["util"])
    result = []
    for row in rows.values():
        if "total" not in row:
            continue
        if "used" in row:
            result.append(row)
    return sorted(result, key=lambda row: (row["card"], row["pin"]))


def _text_procs(spec: dict[str, Any], text: str, default_card: int | None = None) -> tuple[dict[int, list[Proc]], list[Proc], bool]:
    if spec["section"]:
        marker = re.search(spec["section"], text, re.I | re.M)
        if not marker:
            return {}, [], False
        text = text[marker.end():]
    if _no_proc(text.strip()):
        return {}, [], True
    by_card: dict[int, list[Proc]] = {}
    shared: list[Proc] = []
    seen: set[tuple[Any, ...]] = set()
    for pattern in spec["proc_re"]:
        for match in re.finditer(pattern, text, re.M):
            groups = match.groupdict()
            pid, name = (groups.get("pid") or "").strip(), (groups.get("name") or "").strip()
            if not pid.isdigit() or _no_proc(name):
                continue
            card = int(groups["card"]) if groups.get("card") not in (None, "") and default_card is None else default_card
            raw = groups.get("used")
            proc = Proc(pid, name, _proc_mem(raw, groups.get("used_unit") or "MiB") if raw else None)
            key = (card, proc.pid, proc.name, proc.mem)
            if key in seen:
                continue
            seen.add(key)
            (by_card.setdefault(card, []) if card is not None else shared).append(proc)
    return by_card, shared, True


def _assemble(spec: dict[str, Any], rows: list[dict[str, Any]], procs: Mapping[int, list[Proc]], shared: Sequence[Proc], known: bool) -> list[Card]:
    label = spec["label"]
    if not rows:
        raise ProbeError(f"{label} SMI reported no {label} devices")
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["card"], []).append(row)
    cards = []
    for index in sorted(grouped):
        members = grouped[index]
        utils = [m["util"] for m in members if m.get("util") is not None]
        pins = tuple(sorted({m.get("pin", index) for m in members}))
        found = tuple(dict.fromkeys([*shared, *procs.get(index, [])]))
        cards.append(Card(index, sum(m["used"] for m in members), sum(m["total"] for m in members), max(utils) if utils else None, found, pins, spec["label"], known))
    return cards


def _parse_procs(spec: dict[str, Any], text: str, default_card: int | None = None) -> tuple[dict[int, list[Proc]], list[Proc], bool]:
    if spec["kind"] == "json":
        return _json_procs(spec, text)
    if spec["kind"] == "csv":
        return _csv_procs(spec, text)
    return _text_procs(spec, text, default_card)


def probe_vendor(vendor: str, runner: Callable[[Sequence[str]], str] | None = None) -> list[Card]:
    spec = _spec(vendor)
    env = _environment(spec)

    def run(argv: Sequence[str], idx: int | None = None) -> str:
        cmd = [part.replace("{idx}", str(idx)) for part in argv]
        return runner(cmd) if runner else _capture(cmd, env)

    rows: list[dict[str, Any]] = []
    procs: dict[int, list[Proc]] = {}
    shared: list[Proc] = []
    known = False

    def absorb(more: Mapping[int, list[Proc]], extra: Sequence[Proc], ok: bool) -> None:
        nonlocal known
        for card, entries in more.items():
            procs.setdefault(card, []).extend(entries)
        shared.extend(proc for proc in extra if proc not in shared)
        known = known or ok

    label = spec["label"]
    if spec["list_cmd"]:
        indices = sorted({int(m.group("card")) for m in re.finditer(spec["list_re"], run(spec["list_cmd"]), re.M)})
        if not indices:
            raise ProbeError(f"{label} SMI listed no {label} devices")
        for index in indices:
            texts = [run(cmd, index) for cmd in spec["mem"]]
            rows.extend(_text_mem(spec, texts, default_card=index))
            if spec["section"] and not spec["proc"]:
                absorb(*_parse_procs(spec, "\n".join(texts), default_card=index))
    else:
        texts = [run(cmd) for cmd in spec["mem"]]
        rows = _json_mem(spec, texts[0]) if spec["kind"] == "json" else _csv_mem(spec, texts) if spec["kind"] == "csv" else _text_mem(spec, texts)
        if spec["kind"] == "text" and spec["section"] and not spec["proc"]:
            absorb(*_parse_procs(spec, "\n".join(texts)))
    if spec["proc"]:
        try:
            absorb(*_parse_procs(spec, run(spec["proc"])))
        except ProbeError:
            pass
    if not known and spec["fallback"]:
        try:
            extra, ok = _shared_procs(run(spec["fallback"]))
            absorb({}, extra, ok)
        except ProbeError:
            pass
    return _assemble(spec, rows, procs, shared, known)


def select_idle(cards: Sequence[Card], count: int = 1) -> Card | list[Card]:
    if count < 1:
        raise ProbeError("device count must be >= 1")
    if not cards:
        raise ProbeError("device probe returned no devices")
    idle = [card for card in cards if card.idle()]
    if len(idle) >= count:
        return idle[0] if count == 1 else idle[:count]
    detail = "; ".join(card.describe() for card in cards)
    reason = "every device has a compute process" if not idle else f"need {count} process-free devices, found {len(idle)}"
    raise NoIdleDevice(f"no idle {cards[0].label} ({reason}): {detail}")


def wait_for_idle(probe: Callable[[], Sequence[Card]], poll_seconds: float = DEFAULT_POLL_SECONDS,
                  max_wait_seconds: float = DEFAULT_MAX_WAIT_SECONDS, sleep: Callable[[float], None] = time.sleep,
                  clock: Callable[[], float] = time.monotonic, count: int = 1) -> Card | list[Card]:
    deadline = clock() + max_wait_seconds
    while True:
        try:
            return select_idle(probe(), count)
        except NoIdleDevice as exc:
            report = str(exc)
        now = clock()
        if now >= deadline:
            raise NoIdleDevice(f"timed out after waiting {_fmt(max_wait_seconds)}s; {report}")
        delay = min(poll_seconds, max(0.0, deadline - now))
        print(f"No idle device yet; retrying in {_fmt(delay)}s: {report}", file=sys.stderr)
        sleep(delay)


def load_settings(env: Mapping[str, str] | None = None) -> tuple[float, float]:
    env = os.environ if env is None else env

    def setting(name: str, default: float) -> float:
        raw = (env.get(name) or "").strip()
        if not raw:
            return default
        try:
            value = float(raw)
        except ValueError as exc:
            raise ProbeError(f"{name} must be a number, got {raw!r}") from exc
        if not math.isfinite(value) or value < 0:
            raise ProbeError(f"{name} must be a finite number >= 0, got {raw!r}")
        return value

    def pick(names: Sequence[str], default: float) -> float:
        for name in names:
            if (env.get(name) or "").strip():
                return setting(name, default)
        return default

    return (pick((POLL_ENV, LEGACY_POLL_ENV), DEFAULT_POLL_SECONDS),
            pick((MAX_WAIT_ENV, LEGACY_MAX_WAIT_ENV), DEFAULT_MAX_WAIT_SECONDS))


def docker_env(vendor: str, card: Card) -> list[str]:
    value = ",".join(str(pin) for pin in card.pins)
    return [f"{name}={value}" for name in _spec(vendor)["pins"]]


def docker_env_for(vendor: str, cards: Sequence[Card]) -> list[str]:
    pinned = list(dict.fromkeys(pin for card in cards for pin in card.pins))
    value = ",".join(map(str, pinned))
    return [f"{name}={value}" for name in _spec(vendor)["pins"]] if pinned else []


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Select idle accelerator(s) for app verification.")
    parser.add_argument("vendor", choices=sorted(VENDORS))
    parser.add_argument("--count", type=int, default=1, help="number of idle devices to select (default: 1)")
    parser.add_argument("--docker-env", action="store_true", help="print KEY=VALUE visibility lines for docker -e")
    args = parser.parse_args(argv)
    try:
        poll, max_wait = load_settings()
        chosen = wait_for_idle(lambda: probe_vendor(args.vendor), poll, max_wait, count=args.count)
        cards = [chosen] if isinstance(chosen, Card) else list(chosen)
        pinned = list(dict.fromkeys(pin for card in cards for pin in card.pins))
        entries = docker_env_for(args.vendor, cards)
        if len(pinned) == 1:
            entries = docker_env(args.vendor, cards[0])
        if not entries:
            names = ",".join(str(pin) for pin in pinned)
            target = f"{cards[0].label} {names}"
            print(f"Warning: {args.vendor} has no usable visibility environment variable; selected {target} is not pinned in the container", file=sys.stderr)
        if args.docker_env:
            if entries:
                print("\n".join(entries))
        else:
            print(",".join(map(str, pinned)))
        for card in cards:
            print(f"Selected {card.describe()}", file=sys.stderr)
    except ProbeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
