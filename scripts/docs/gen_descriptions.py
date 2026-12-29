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

"""Generate a per-image description markdown — the single source rendered by the
docs site, committed as an in-repo maintainer file, and pushed as the Harbor
repository description.

It combines STATIC data from docs/data/images.yaml (architecture, chip models,
container toolkit, SDK components, env, launch command) with the RESOLVED
system-package versions actually baked into the built image. Those versions come
from a per-backend TSV (`<name>.tsv`, lines "package\tversion") produced in CI by
`dpkg-query` inside the image — see .github/workflows/gendoc-base.yml.

Both languages are generated from the same language-neutral data: only the prose
and section headers differ (the STRINGS table below), while the technical values
(chip models, SDK strings, package names, env, launch/verify commands) are
verbatim in both. This keeps en/ and zh-cn/ in lockstep — the reason both are
emitted from one generator rather than a per-language shortcode.

Two output flavors feed three consumers:
  - "web"   -> docs/content/{en,zh-cn}/<layer>/*.md — the Hugo site. Keeps front
               matter and renders the container-toolkit caveat as an info marker
               that shows a Bootstrap tooltip on hover (styled in
               docs/assets/docs/scss/custom/structure/_content.scss).
  - "plain" -> base/*.md, runtime/*.md and app/<component>/<image>.md (English)
               — the in-repo image readme and the source for the Harbor
               repository description. No front matter, no tooltip.
These are separate files, so the web pages can be polished (HTML/CSS) without
touching the plain readmes.

Each page ends with a Changelog section rebuilt from the image's changelog file.
It is appended rather than rendered into a page body: the bodies have their own
generators and cadences, and whichever ran last would drop a reason written in
between. --changelog-only recomputes just that section, and it is what the
record steps, the site build and the Harbor upload run.

The body starts at H2 (no H1): Hugo supplies the page title from the front
matter, and Harbor shows the repository name as the top heading — so the same
body reads correctly in both.

Web pages carry a provenance marker (GENERATED_MARK) and are written through
write_generated(), which refuses to replace a file this generator did not write
— hand-written pages live in the same directories as generated ones, and a name
collision would otherwise be a silent clobber that --check cannot see either.
The Harbor-bound plain readmes carry no marker (Harbor can't parse HTML
comments) and are not guarded; they are written in the same run as their guarded
web twin, so a collision aborts the run before reaching them.

Usage:
  python scripts/docs/gen_descriptions.py                    # all langs + plain -> files
  python scripts/docs/gen_descriptions.py nvidia-cuda13.3    # one backend, all langs + plain -> stdout
  python scripts/docs/gen_descriptions.py --layer runtime nvidia-cuda13.3  # requested backends, one layer only
  python scripts/docs/gen_descriptions.py --app-only         # regenerate only the app-image pages (no VERSIONS_DIR)
  python scripts/docs/gen_descriptions.py --app-only --check # compare, exit 1 on drift (hook / CI)
  python scripts/docs/gen_descriptions.py --changelog-only   # rebuild only the Changelog section, no VERSIONS_DIR
  python scripts/docs/gen_descriptions.py --changelog-only --check  # compare that section, exit 1 on drift
  python scripts/docs/gen_descriptions.py --changelog-only --layer base nvidia-cuda13.3  # one page stem only
  VERSIONS_DIR=/path python scripts/docs/gen_descriptions.py # resolve versions from <dir>/<name>.tsv
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import yaml

_scripts_dir = Path(__file__).resolve().parents[1]
if str(_scripts_dir) not in sys.path:
    sys.path.insert(0, str(_scripts_dir))
from app_env import app_env as resolve_app_env  # noqa: E402


# Prose and section headers per language. Keys mirror the labels in
# i18n/zh-cn.toml so the two Chinese renderings stay consistent. Everything the
# docs pipeline treats as data (chip models, SDK strings, package names, env,
# launch/verify commands) is language-neutral and NOT listed here — it renders
# verbatim in both languages.
LANGS = ("en", "zh-cn")

STRINGS = {
    "en": {
        "prerequisites": "Prerequisites",
        "last_updated": "Last updated",
        "architecture": "Architecture",
        "chip_models": "Chip models",
        "host_driver": "Host driver",
        "platform": "Applicable platform",
        "toolkit": "Container toolkit",
        "toolkit_optional": "*(optional)*",
        "toolkit_tooltip": "only for the toolkit launch below; the plain docker/podman command needs none",
        "image_contents": "Image contents",
        "base_image": "Base image",
        "base_image_ref": "Built on",
        "base_image_link_title": "View base image details",
        "system_packages": "System packages",
        "system_packages_note": "Explicitly installed; the version is the one baked into this image:",
        "sdk_components": "SDK components",
        "python_version": "Python",
        "major_packages": "Major Python packages",
        "switch_compiler": "Switch compiler",
        "switch_compiler_note": "This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.",
        "flagtree_version": "Choosing a FlagTree version",
        # `{version}` is this backend's own pin. A literal goes stale on the
        # first bump and teaches every other backend's page one backend's value.
        "flagtree_version_note": "To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `{version}` form to pin one build.",
        "flaggems_version": "Choosing a FlagGems version",
        "flaggems_version_note": "Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.",
        "environment": "Environment",
        "launch": "Launch",
        "launch_toolkit_optional": "**With the container toolkit** *(optional)*:",
        "launch_toolkit": "**With the container toolkit**:",
        "launch_raw_both": "**Without a toolkit** — plain docker / podman:",
        "launch_raw_only": "Start an interactive shell (works with docker or podman):",
        "launch_generic": "Start an interactive shell in the container:",
        "launch_toolkit_heading": "With the container toolkit",
        "launch_raw_heading": "Without a toolkit — plain docker / podman",
        "launch_generic_heading": "Plain docker / podman",
        "launch_img_var": "The image name is long — assign it to a variable first:",
        "launch_extra_flags": "The commands below include the extra `docker run` options this backend recommends for this image.",
        "launch_choose": "The two approaches below are alternatives — pick the one that matches how your host runs containers:",
        "launch_shell": "Start an interactive shell:",
        "app_image": "Application image",
        "app_package": "Application package",
        "published": "Published",
        "not_published": "Not published yet — this image is not on the registry yet. `TBD` is the tag the build pipeline assigns when it builds the image for this backend.",
        "launch_default": "Start the app with its default settings:",
        "launch_custom": "Pass arguments to the launcher:",
        "launch_none": "**No launcher yet.** This image doesn't ship a launcher or a default command yet — start an interactive shell to inspect it. The launcher will be added together with the app's entry point.",
        "verify": "Verify",
        "verify_note": "Inside the container, confirm the accelerator is visible:",
        "changelog": "Changelog",
    },
    "zh-cn": {
        "prerequisites": "前置条件",
        "last_updated": "更新时间",
        "architecture": "架构",
        "chip_models": "芯片型号",
        "host_driver": "宿主机驱动",
        "platform": "适用平台",
        "toolkit": "容器工具包",
        "toolkit_optional": "*(可选)*",
        "toolkit_tooltip": "仅用于下方的工具包启动方式；直接使用 docker/podman 的命令无需安装",
        "image_contents": "镜像内容",
        "base_image": "基础镜像",
        "base_image_ref": "基于",
        "base_image_link_title": "查看基础镜像详情",
        "system_packages": "系统软件包",
        "system_packages_note": "显式安装；此处版本即为该镜像中实际打包的版本：",
        "sdk_components": "SDK 组件",
        "python_version": "Python",
        "major_packages": "主要 Python 软件包",
        "switch_compiler": "切换编译器",
        "switch_compiler_note": "本镜像同时包含 FlagTree（默认）和 Triton。在容器内执行 `compiler triton` 可切换到 Triton，执行 `compiler flagtree` 切回，执行 `compiler` 查看当前编译器。",
        "flagtree_version": "指定 FlagTree 版本",
        "flagtree_version_note": "如需使用上述之外的 FlagTree 版本，给 `docker run` 传入 `-e FLAGTREE_VERSION=<版本>`，或容器运行中执行 `compiler flagtree <版本>`：该版本会在应用启动前安装到 `/opt/flagtree`，无需重建镜像。写全 `{version}` 可精确指定某个构建。",
        "flaggems_version": "指定 FlagGems 版本",
        "flaggems_version_note": "给 `docker run` 传入 `-e FLAGGEMS_VERSION=<版本>`，即可在应用启动前装上该 FlagGems 发布版，无需重建镜像。`-e FLAGGEMS_VERSION=latest` 取的是**每日线**上的最新构建（领先于下一个发布版）：它是「每日线最新」，不与镜像里已有的版本比较。wheel 约 13 MB，每个容器只取一次。容器内安装会保持其余依赖与构建时一致；请求装不上时容器直接起不来，而不是带着另一个 FlagGems 启动。",
        "environment": "环境变量",
        "launch": "启动",
        "launch_toolkit_optional": "**使用容器工具包** *(可选)*：",
        "launch_toolkit": "**使用容器工具包**：",
        "launch_raw_both": "**无需工具包** —— 直接使用 docker / podman：",
        "launch_raw_only": "启动交互式 shell（docker 或 podman 均可）：",
        "launch_generic": "在容器中启动交互式 shell：",
        "launch_toolkit_heading": "使用容器工具包",
        "launch_raw_heading": "无需工具包——直接使用 docker / podman",
        "launch_generic_heading": "直接使用 docker / podman",
        "launch_img_var": "镜像名较长——先将其设为变量：",
        "launch_extra_flags": "下方命令已包含本后端为该镜像推荐的额外 `docker run` 选项。",
        "launch_choose": "以下两种方式任选其一：",
        "launch_shell": "启动交互式 shell：",
        "app_image": "应用镜像",
        "app_package": "应用软件包",
        "published": "已发布",
        "not_published": "尚未发布——该镜像还未推送到仓库。`TBD` 为构建管线在本后端构建该镜像时确定的 tag。",
        "launch_default": "以默认设置启动应用：",
        "launch_custom": "向启动器传参：",
        "launch_none": "**暂无启动器。** 该镜像尚未提供启动器或默认命令——可先启动交互式 shell 查看镜像内容；启动器将随应用的入口点一并提供。",
        "verify": "验证",
        "verify_note": "在容器内，确认加速器可见：",
        "changelog": "更新日志",
    },
}

# Apache 2.0 copyright header — HTML comment, web flavor only.
# Harbor can't parse HTML comments in repository descriptions, so the plain
# flavor (base/*.md and runtime/*.md) omits this.
COPYRIGHT = [
    "<!--",
    " Copyright 2026 FlagOS Contributors",
    "",
    " Licensed under the Apache License, Version 2.0 (the \"License\");",
    " you may not use this file except in compliance with the License.",
    " You may obtain a copy of the License at",
    "",
    "     http://www.apache.org/licenses/LICENSE-2.0",
    "",
    " Unless required by applicable law or agreed to in writing, software",
    " distributed under the License is distributed on an \"AS IS\" BASIS,",
    " WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.",
    " See the License for the specific language governing permissions and",
    " limitations under the License.",
    "-->",
]

# Provenance marker every generated page carries — what write_generated() looks
# for before it overwrites a file. The generator writes every page it owns on
# each run and cannot tell a page a human authored from its own output, so a
# hand-written page that takes over a generated name would be silently replaced
# (and ``--check`` cannot see it either: it compares the file against the same
# rendered text). An HTML comment, so it renders nowhere.
GENERATED_MARK = "<!-- Generated by scripts/docs/gen_descriptions.py; edit the generator. -->"


def repo_root() -> Path:
    d = Path(__file__).resolve().parents[2]
    if (d / "configs.yaml").is_file():
        return d
    sys.exit("Error: cannot locate repository root")


def write_generated(path: Path, md: str) -> None:
    """Write a generated page, refusing to overwrite a file this tool did not.

    Provenance is proven two ways, and only two: the file carries the marker,
    or its content is this tool's own output with the marker line removed (a
    page written before the marker existed — which is also how the marker
    bootstrapped itself onto the pages already in the tree). Anything else is
    not ours to replace. That collision must be a named failure: the generator
    cannot tell a page a human authored from its own output, so the alternative
    is a silent clobber that no check would report.
    """
    if path.is_file():
        current = path.read_text()
        if GENERATED_MARK not in current and current != _unmarked(md):
            sys.exit(
                f"Error: {path} exists but is not this generator's output — it "
                f"looks hand-written. Refusing to overwrite it. A generated page "
                f"owns the name {path.name}; give the hand-written page a "
                f"different name, or delete it deliberately."
            )
    path.write_text(md)


def _unmarked(md: str) -> str:
    """`md` as this tool wrote it before pages carried the marker."""
    return md.replace(f"{GENERATED_MARK}\n\n", "", 1)


def clean_version(v: str) -> str:
    """Debian version -> upstream version users recognise.

    Strip the epoch ("4:") and the Debian/Ubuntu revision ("-1ubuntu1") — both
    are packaging bookkeeping. "4:11.2.0-1ubuntu1" -> "11.2.0". Native packages
    (no "-") keep their version as-is.
    """
    if ":" in v:
        v = v.split(":", 1)[1]
    if "-" in v:
        v = v.rsplit("-", 1)[0]
    return v


def load_versions(versions_dir: Path | None, name: str) -> dict:
    """package -> baked upstream version, from <versions_dir>/<name>.tsv."""
    if not versions_dir:
        return {}
    f = versions_dir / f"{name}.tsv"
    if not f.is_file():
        return {}
    out = {}
    for line in f.read_text().splitlines():
        if "\t" in line:
            pkg, ver = line.split("\t", 1)
            out[pkg.strip()] = clean_version(ver.strip())
    return out


def load_meta(versions_dir: Path | None, name: str) -> dict:
    """Build provenance from the ``# header`` lines of <name>.tsv.

    annotate_version_tsv.py prepends ``# run:``, ``# verify:`` and, when
    present, ``# last_updated:`` / ``# revision:`` (from the image's OCI
    labels, via extract_versions.py). Returns the last two, which the
    description renders as a "Last updated" line.
    """
    if not versions_dir:
        return {}
    f = versions_dir / f"{name}.tsv"
    if not f.is_file():
        return {}
    meta = {}
    for line in f.read_text().splitlines():
        if not line.startswith("# "):
            break  # headers are contiguous at the top
        key, _, val = line[2:].partition(": ")
        if key.strip() in ("last_updated", "revision") and val.strip():
            meta[key.strip()] = val.strip()
    return meta


def human_date(ts: str) -> str:
    """RFC3339 -> display form: '2026-08-05T13:59:11+08:00' -> '2026-08-05 13:59:11'."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})", ts)
    return f"{m.group(1)} {m.group(2)}" if m else ts


def _flag_pairs(toks: list[str]) -> list[str]:
    """Group flag tokens into `-flag value` pairs (a value never starts with
    `-`), one pair per continuation line. Shared by `wrap_cmd` (base/runtime
    pages) and `_app_run` (app pages) so both wrap the same way."""
    groups, i = [], 0
    while i < len(toks):
        if toks[i].startswith("-") and i + 1 < len(toks) and not toks[i + 1].startswith("-"):
            groups.append(f"{toks[i]} {toks[i + 1]}"); i += 2
        else:
            groups.append(toks[i]); i += 1
    return groups


def wrap_cmd(cmd: str, width: int = 84, tail_n: int = 2) -> str:
    """Wrap a long `docker run …` / wrapper-launcher command onto multiple lines
    (one flag per continuation line) so the code block doesn't scroll sideways.
    Short commands are left as-is. The last `tail_n` tokens stay together on the
    final line — 2 for `<image> bash`, 1 for a bare `<image>`."""
    if len(cmd) <= width:
        return cmd
    head = "docker run --rm -it"
    if cmd.startswith(head + " "):
        rest = cmd[len(head) + 1:]
    else:  # wrapper launcher, e.g. `metax-docker …`
        head, _, rest = cmd.partition(" ")
    toks = rest.split(" ")
    tail = " ".join(toks[-tail_n:])
    groups = _flag_pairs(toks[:-tail_n])
    out = [f"{head} \\"] + [f"  {g} \\" for g in groups] + [f"  {tail}"]
    return "\n".join(out)


def _app_run(runner: str, flags: str, tail: str) -> str:
    """A docker-run command with the image name as `$IMG` (app pages never put
    the long image ref inline — it's the `IMG=` variable set at the top of the
    Launch section).

    Wrapping rule: no flags -> a single line; any flags -> one flag (pair) per
    continuation line, then the final `$IMG …` line. Deterministic — the same
    command always wraps the same way."""
    if not flags:
        return f"{runner} $IMG {tail}".rstrip()
    out = [f"{runner} \\"]
    out += [f"  {g} \\" for g in _flag_pairs(flags.split())]
    out.append(f"  $IMG {tail}".rstrip())
    return "\n".join(out)


def _tier_parts(template: str) -> tuple[str, str, str]:
    """Split a launch-tier template into (runner, device flags, tail).

    Templates come from gen_data `launch_tiers()` and are either
    `docker run --rm -it {flags}{image} bash` or a wrapper launcher such as
    `metax-docker run --rm -it {image} bash` (no flags). The tail is whatever
    follows the image — what a user appends after `$IMG`."""
    head = "docker run --rm -it"
    if template.startswith(head + " "):
        rest = template[len(head) + 1:]
        img_at = rest.index("{image}")
        return head, rest[:img_at].strip(), rest[img_at + len("{image}"):].strip()
    before, _, after = template.partition("{image}")
    return before.rstrip(), "", after.strip()


def _app_public(entry: dict) -> dict:
    """App-layer public identity of the backend, or {} when it has none.

    Emitted by scripts/docs/gen_data.py from configs.yaml ``app_public``: the vendors
    whose app images are published vendor-neutral (scripts/app_public.py). Only
    the app layer — base and runtime pages keep the real vendor name, which is
    also why an app page's "Built on" ref stays the real runtime image.
    """
    return entry.get("app_public") or {}


def _app_page_name(entry: dict) -> str:
    """Page stem and title segment of an app page, i.e. the app-layer public
    name — the same segment the published image tag carries."""
    return _app_public(entry).get("name") or entry["name"]


def _app_model(entry: dict, lang: str) -> str:
    """Chip-model line of an app page, or "" to inherit the real hardware.

    The config keys are suffixed with the short language code while LANGS
    carries the Hugo codes ("zh-cn"), so the two are mapped rather than
    concatenated.
    """
    suffix = lang.split("-", 1)[0]
    return _app_public(entry).get(f"model_{suffix}") or ""


def _prerequisites(entry: dict, s: dict, web: bool, hardware: list[str] | None = None) -> list[str]:
    """Prerequisites section shared by base and runtime: arch, chip models,
    host driver, container toolkit (with optional tooltip on the web).

    ``hardware`` overrides the backend's configs.yaml ``hardware:`` — an app
    page prints the generic model of a vendor-neutral vendor, not the SKU."""
    base = entry["base"]
    lines = [f"## {s['prerequisites']}", ""]
    platform = base.get("platform") or ""
    if platform:
        lines.append(f"- **{s['platform']}:** {platform}")
    lines.append(f"- **{s['architecture']}:** {base.get('arch', '')}")
    hw = base.get("hardware") or [] if hardware is None else hardware
    if hw:
        lines.append(f"- **{s['chip_models']}:** {', '.join(hw)}")
    drv = base.get("driver") or ""
    if drv:
        lines.append(f"- **{s['host_driver']}:** {drv}")
    toolkit = entry.get("run_prereq") or ""
    if toolkit:
        has_raw = any(t["kind"] in ("raw", "generic") for t in (entry.get("launch") or []))
        if has_raw:
            if web:
                label = s["toolkit_optional"].strip("*")
                opt = (
                    f"<em>{label}</em> "
                    '<button type="button" class="toolkit-optional-info" '
                    'data-bs-toggle="tooltip" '
                    f'data-bs-title="{s["toolkit_tooltip"]}" '
                    f'aria-label="{s["toolkit_tooltip"]}">&#9432;</button>'
                )
            else:
                opt = s["toolkit_optional"]
            lines.append(f"- **{s['toolkit']}** {opt}: {toolkit}")
        else:
            lines.append(f"- **{s['toolkit']}:** {toolkit}")
    lines.append("")
    return lines


def _launch(entry: dict, s: dict, image: str) -> list[str]:
    """Launch section: one tier per block, substituting the given image name."""
    tiers = entry.get("launch") or []
    both = any(t["kind"] == "toolkit" for t in tiers) and any(t["kind"] == "raw" for t in tiers)
    lines = []
    if tiers:
        lines += [f"## {s['launch']}", ""]
        for t in tiers:
            cmd = wrap_cmd(t["template"].replace("{image}", image))
            if t["kind"] == "toolkit":
                hdr = s["launch_toolkit_optional"] if both else s["launch_toolkit"]
            elif t["kind"] == "raw":
                hdr = s["launch_raw_both"] if both else s["launch_raw_only"]
            else:  # generic
                hdr = s["launch_generic"]
            lines += [hdr, "", "```bash", cmd, "```", ""]
    return lines


def _verify(entry: dict, s: dict) -> list[str]:
    """Verify section: command to run inside the launched container."""
    verify = entry.get("verify")
    lines = []
    if verify:
        lines += [f"## {s['verify']}", ""]
        lines += [s["verify_note"], ""]
        lines += ["```bash", verify, "```", ""]
    return lines


# Every image layer keeps a per-image changelog (base/changelogs/<backend>.yaml,
# runtime/changelogs/<backend>.yaml, app/<component>/changelogs/<image>.yaml) —
# why the image was rebuilt and what the rebuild brought. Those reasons are the
# user-facing record of an image whose tag only carries the coarse stack-wide
# version, so they are published: as this section on the image's page, and as
# the same text in the Harbor repository description.
#
# The section is appended to a page rather than rendered into its body, because
# the page bodies have their own generators and cadences (the base pages need
# version TSVs, the runtime pages are rendered once at the end of a release) and
# a reason written in between would be lost by whichever body render came last.
# Recomputing it from the changelog file at publish time — site build, Harbor
# upload, and each layer's record step — keeps what a reader sees equal to what
# the changelog file says, and keeps the committed copy a cache that the next
# run corrects. Idempotent by construction: the section is dropped and rebuilt
# from the file, never edited in place.


def find_changelog(stem: str, layer: str) -> Path | None:
    """The changelog file behind a page stem, or None when there is none.

    A page stem is the image's repository name for every layer: the backend key
    for base and runtime, and ``{app}{version}-{public_name}`` for app images
    (both are what the changelog file is named after). The app layer's component
    directory is discovered from the file's own location rather than derived
    from the app key — one rule, one place, and the plain readme lands beside
    the changelog.
    """
    root = repo_root()
    if layer in ("base", "runtime"):
        path = root / layer / "changelogs" / f"{stem}.yaml"
        return path if path.is_file() else None
    for path in sorted((root / "app").glob(f"*/changelogs/{stem}.yaml")):
        return path
    return None


def app_plain_path(stem: str) -> Path | None:
    """Where an app image's plain readme goes, or None when there is no image.

    The readme sits beside the image's changelog directory — the app layer's
    component (megatron / vllm / sglang) is read off the changelog file's own
    location rather than re-derived from the app key, so the two can never
    disagree. No changelog means the image was never built (an app image cannot
    be pushed without one), so there is nothing to describe for Harbor.
    """
    cl = find_changelog(stem, "app")
    return cl.parent.parent / f"{stem}.md" if cl else None


def _write_app_plain(root: Path, backends: dict) -> int:
    """Write the app layer's Harbor-bound readmes, one per app image.

    English only, no marker — same as the base and runtime plain readmes: this
    text is the Harbor repository description, which renders plain markdown.
    """
    n = 0
    for entry in backends.values():
        for app in entry.get("app", {}).get("images", {}):
            stem = f"{app}-{_app_page_name(entry)}"
            path = app_plain_path(stem)
            if path is None:
                continue
            path.write_text(render_app(entry, app, "en", "plain"))
            n += 1
    print(f"Wrote {n} app plain readmes to app/<component>/")
    return n


_changelog_cache: dict = {}


def load_changelog(path: Path) -> dict | None:
    """Parsed changelog, or None when the file is absent or unreadable.

    A missing or malformed changelog must not break the page it belongs to: the
    image is still described, it just has no published reasons.
    """
    key = str(path)
    if key not in _changelog_cache:
        try:
            _changelog_cache[key] = yaml.safe_load(path.read_text()) or {}
        except (OSError, yaml.YAMLError):
            _changelog_cache[key] = None
    return _changelog_cache[key]


def _entry_date(entry: dict) -> str:
    """The entry's date in display form, or "" while the entry is pending.

    YAML hands back either a string (quoted or a plain scalar that does not
    parse as a timestamp) or a ``datetime`` — 54 of the recorded entries are
    the latter — so normalize before formatting.
    """
    date = entry.get("date")
    if not date:
        return ""
    return human_date(date.isoformat() if hasattr(date, "isoformat") else str(date))


def changelog_section(path: Path | None, s: dict, lang: str) -> list[str]:
    """The Changelog section: every published tag, newest first.

    Only dated entries are published — an empty ``date`` means the push the
    entry describes has not happened yet, so it is not a change a reader can
    have. Tags the registry no longer carries are kept: the changelog is their
    only trace (docs/changelog.md), which is what "the full history" means.
    ``upstream_prs`` is maintainer bookkeeping and is not published.
    """
    if path is None:
        return []
    data = load_changelog(path)
    if not data:
        return []

    # The language selects which of the two reasons to print; the config keys
    # use the short code ("reason_zh") while LANGS carries Hugo's ("zh-cn").
    suffix = lang.split("-", 1)[0]
    reason_key = "reason_zh" if suffix == "zh" else "reason"

    blocks: list[list[str]] = []
    for block in data.get("tags") or []:
        entries: list[str] = []
        for entry in block.get("entries") or []:
            date = _entry_date(entry)
            if not date:
                continue
            reason = (entry.get(reason_key) or entry.get("reason") or "").strip()
            if not reason:
                continue
            entries += [f"*{date}*", "", reason, ""]
        if entries:
            blocks += [f"### {block.get('tag')}", ""] + entries

    if not blocks:
        return []
    return [f"## {s['changelog']}", ""] + blocks


# The section header is the anchor: the section is replaced, not appended to a
# second time. A page carries the header in its own language, so both spellings
# are recognized.
def _changelog_anchor(md: str) -> int:
    """Offset of the page's Changelog section header, or -1 when absent."""
    for lang in LANGS:
        header = f"## {STRINGS[lang]['changelog']}\n"
        at = md.find("\n" + header)
        if at != -1:
            return at + 1
    if md.startswith(f"## {STRINGS['en']['changelog']}\n"):
        return 0
    return -1


def rebuild_section(md: str, section: list[str]) -> str:
    """`md` with its Changelog section replaced by `section` (no section: dropped).

    Idempotent: the section is cut at its header and rebuilt from the changelog
    file, so running twice with the same file yields the same page.
    """
    at = _changelog_anchor(md)
    head = md[:at].rstrip("\n") + "\n\n" if at != -1 else md.rstrip("\n") + "\n\n"
    new = head + "\n".join(section) if section else head
    return new.rstrip("\n") + "\n"


def with_changelog(body: str, stem: str, layer: str, lang: str) -> str:
    """`body` as the page on disk: the body plus its recomputed section.

    The section is appended by --changelog-only instead of being rendered into
    the body, so comparing a committed page against a bare body render would
    report drift on every page that has one.
    """
    section = changelog_section(find_changelog(stem, layer), STRINGS[lang], lang)
    return rebuild_section(body, section)


def write_changelog_section(path: Path, section: list[str], guarded: bool) -> bool:
    """Rebuild the page's Changelog section in place. True when it changed.

    ``guarded`` is set for the web pages: they carry GENERATED_MARK, and a page
    without it is hand-written or foreign, so it must not be touched. The plain
    readmes carry no marker (Harbor can't parse HTML comments) and are only
    extended when they already exist.
    """
    if not path.is_file():
        return False
    md = path.read_text()
    if guarded and GENERATED_MARK not in md:
        sys.exit(
            f"Error: {path} carries no {GENERATED_MARK!r} — it is not this "
            f"generator's page. Refusing to touch it."
        )
    new = rebuild_section(md, section)
    if new == md:
        return False
    path.write_text(new)
    return True


def _page_dirs(root: Path) -> list[tuple[Path, str, bool]]:
    """Every page a Changelog section belongs on: (dir, layer, guarded).

    The web page directories are guarded (generated, marker-carrying); the
    in-repo plain readmes are the Harbor description source and unguarded.
    """
    dirs = [
        (root / "docs" / "content" / lang / sub, layer, True)
        for lang in LANGS
        for sub, layer in (("base", "base"), ("runtime", "runtime"), ("application", "app"))
        # The app layer's plain readmes live under app/<component>/, handled below.
    ]
    dirs += [(root / "base", "base", False), (root / "runtime", "runtime", False)]
    dirs += [(d, "app", False) for d in sorted((root / "app").glob("*")) if d.is_dir()]
    return dirs



def render(entry: dict, versions: dict, lang: str = "en", flavor: str = "web", meta: dict | None = None) -> str:
    """Compose the description markdown for one backend in `lang`.

    Only prose/headers are localized (from STRINGS); every technical value —
    chip models, SDK strings, package names, env, launch/verify commands —
    renders verbatim, so the two languages stay structurally identical.

    Two flavors, because the same content feeds three consumers with different
    needs:
      - "web"   — the Hugo site. Keeps the Hugo front matter and renders the
                  container-toolkit caveat as an info marker that shows a
                  Bootstrap tooltip on hover, so the page stays uncluttered but
                  the explanation is one hover away.
      - "plain" — the in-repo base/<name>.md readme and the Harbor repository
                  description. No front matter, no tooltip: the toolkit line is
                  just "*(optional)*" with the caveat dropped (these surfaces
                  render plain markdown and have no hover affordance).
    """
    s = STRINGS[lang]
    web = flavor == "web"
    base = entry["base"]
    name = entry["name"]
    lines: list[str] = []

    # Hugo front matter — web flavor only.
    if web:
        lines += ["---", f'title: "{name}"', "---", ""]
        # Apache 2.0 copyright header (only for web — Harbor can't parse HTML comments).
        lines += COPYRIGHT
        _ = lines.append("")
        # Provenance marker, web flavor only — the Harbor-bound plain text
        # carries no HTML comment (see COPYRIGHT above).
        lines += [GENERATED_MARK, ""]

    # ── Prerequisites (shared with runtime) ──
    lines += _prerequisites(entry, s, web)

    # ── Image contents (base OS + system packages + SDK components) ──
    pkgs = base.get("system_packages") or []
    sdk = base.get("sdk") or []
    if base.get("os") or pkgs or sdk:
        lines += [f"## {s['image_contents']}", ""]
        if base.get("os"):
            lines += [f"### {s['base_image']}", "", f"`{base['os']}`", ""]
        if pkgs:
            lines += [f"### {s['system_packages']}", ""]
            lines += [s["system_packages_note"], ""]
            for p in sorted(pkgs):
                ver = versions.get(p)
                lines.append(f"- `{p}` — {ver}" if ver else f"- `{p}`")
            lines.append("")
        if sdk:
            lines += [f"### {s['sdk_components']}", ""]
            for item in sdk:
                lines.append(f"- {item}")
            lines.append("")

    # ── Environment (base image env vars) ──
    env = base.get("env") or {}
    if env:
        lines += [f"## {s['environment']}", ""]
        for k, v in env.items():
            lines.append(f"- `{k}={v}`")
        lines.append("")

    # ── Launch (shared with runtime) ──
    lines += _launch(entry, s, base["image"])

    # ── Verify (shared with runtime) ──
    lines += _verify(entry, s)

    # ── Last updated (from the image's OCI labels at build time) — footer ──
    meta = meta or {}
    if meta.get("last_updated") or meta.get("revision"):
        parts = []
        if meta.get("last_updated"):
            parts.append(human_date(meta["last_updated"]))
        if meta.get("revision"):
            parts.append(f"`{meta['revision'][:12]}`")
        lines.append(f"*{s['last_updated']}: {' · '.join(parts)}*")

    return "\n".join(lines).rstrip() + "\n"


def render_runtime(entry: dict, lang: str = "en", flavor: str = "web") -> str:
    """Compose the runtime-image description markdown for one backend.

    Same two-flavor model as render(): ``"web"`` for the Hugo site (with
    front matter and tooltip) and ``"plain"`` for the in-repo readme +
    Harbor repository description.
    """
    s = STRINGS[lang]
    web = flavor == "web"
    name = entry["name"]
    base = entry["base"]
    runtime = entry["runtime"]
    lines: list[str] = []

    # Hugo front matter — web flavor only.
    if web:
        lines += ["---", f'title: "{name}"', "---", ""]
        # Apache 2.0 copyright header (only for web — Harbor can't parse HTML comments).
        lines += COPYRIGHT
        _ = lines.append("")
        # Provenance marker, web flavor only — the Harbor-bound plain text
        # carries no HTML comment (see COPYRIGHT above).
        lines += [GENERATED_MARK, ""]

    # ── Prerequisites (same as base page — inherited from base image) ──
    lines += _prerequisites(entry, s, web)

    # ── Image contents (base image ref + Python + major packages) ──
    lines += [f"## {s['image_contents']}", ""]

    if base.get("image"):
        if web:
            lines += [f"### {s['base_image_ref']}", "",
                      f'<div class="ms-3"><code class="plain">{base["image"]}</code> '
                      f'<a href="../../base/{name}/" title="{s["base_image_link_title"]}" '
                      f'aria-label="{s["base_image_link_title"]}">'
                      f'<i class="material-icons align-middle size-20">open_in_new</i></a></div>', ""]
        else:
            lines += [f"### {s['base_image_ref']}", "", f"`{base['image']}`", ""]

    python_ver = runtime.get("python", "")
    if python_ver:
        lines += [f"### {s['python_version']}", "", python_ver, ""]

    packages = runtime.get("packages") or []
    if packages:
        lines += [f"### {s['major_packages']}", ""]
        has_muted = any(p.get("muted") for p in packages)
        for p in packages:
            pkg = p["pkg"]
            if p.get("muted"):
                if web:
                    lines.append(f'- <span class="muted"><code class="plain">{pkg}</code></span>')
                else:
                    lines.append(f"- `{pkg}` *(alternative)*")
            else:
                lines.append(f"- `{pkg}`")
        if has_muted:
            lines += ["", f"### {s['switch_compiler']}", ""]
            lines.append(s["switch_compiler_note"])
        flagtree_pin = next(
            (p["pkg"] for p in packages if p["pkg"].startswith("flagtree==")), ""
        )
        if flagtree_pin:
            lines += ["", f"### {s['flagtree_version']}", ""]
            # What follows `flagtree==` is exactly what `FLAGTREE_VERSION=` takes.
            lines.append(
                s["flagtree_version_note"].format(version=flagtree_pin.split("==", 1)[1])
            )
        # Unconditional: FlagGems is installed in every runtime image, so the
        # ability to override it belongs on every runtime page.
        lines += ["", f"### {s['flaggems_version']}", ""]
        lines.append(s["flaggems_version_note"])
        lines.append("")

    # ── Environment (runtime env vars) ──
    env = runtime.get("env") or {}
    if env:
        lines += [f"## {s['environment']}", ""]
        for k, v in env.items():
            lines.append(f"- `{k}={v}`")
        lines.append("")

    # ── Launch (runtime image name for launch commands) ──
    lines += _launch(entry, s, runtime["image"])

    # ── Verify ──
    lines += _verify(entry, s)

    return "\n".join(lines).rstrip() + "\n"


def _app_launch(entry: dict, s: dict, data: dict, image: str) -> list[str]:
    """App launch section: `IMG` variable + one `###` block per launch tier.

    The image ref is long, so every command below uses `$IMG`, set once at the
    top of the section. Tiers are the same source as the base/runtime pages
    (build-config.yml run.vendors). A backend with both a toolkit and a plain
    docker/podman path renders them as two clearly separated sections with a
    "pick one" note — not six consecutive commands. Each section shows the
    interactive-shell form plus the two service forms (default CMD / launcher
    with explicit args). Service args always go through the launcher — never a
    raw `bash -c "…"`. An image without a launcher (megatron_rl today) renders
    only the shell form plus a placeholder note."""
    tiers = entry.get("launch") or []
    both = any(t["kind"] == "toolkit" for t in tiers) and any(t["kind"] == "raw" for t in tiers)
    launcher = data["launcher"]
    example = data["example"] or []
    lines = [f"## {s['launch']}", ""]
    if data["published"]:
        lines += [f"**{s['published']}:** `{image}`", ""]
    else:
        lines += [f"**{s['not_published']}**", "", f"`{image}`", ""]
    lines += [s["launch_img_var"], "", "```bash", f"IMG={image}", "```", ""]
    extra = data.get("launch_flags") or ""
    if extra:
        lines += [s["launch_extra_flags"], ""]
    if both:
        lines += [s["launch_choose"], ""]
    for t in tiers:
        if t["kind"] == "toolkit":
            hdr = s["launch_toolkit_heading"]
        elif t["kind"] == "raw":
            hdr = s["launch_raw_heading"]
        else:  # generic
            hdr = s["launch_generic_heading"]
        lines += [f"### {hdr}", ""]
        runner, flags, tail = _tier_parts(t["template"])
        merged_flags = " ".join(x for x in (flags, extra) if x)
        lines += [s["launch_shell"], "", "```bash",
                  _app_run(runner, merged_flags, tail), "```", ""]
        if launcher and example:
            lines += [s["launch_default"], "", "```bash",
                      _app_run(runner, merged_flags, ""), "```", ""]
            lines += [s["launch_custom"], "", "```bash",
                      _app_run(runner, merged_flags, " ".join(example)), "```", ""]
        else:
            lines += [s["launch_none"], "", ""]
    return lines


def _app_runtime_image(entry: dict, data: dict) -> str:
    """Runtime image ref an app page's "Built on" line points at.

    A published app image was built on the runtime of *its own* stack — the
    stack prefix of the tag the status matrix recorded for it — not on whatever
    configs.yaml pins today. Rendering the current stack version instead
    rewrote the page of every already-shipped app the moment the stack was
    bumped, putting a runtime version on the page that contradicts the
    published tag printed a few lines below it.

    An unpublished combo was never built, so there is no runtime under it to
    name: it gets the same TBD as its tag (see gen_data.app_image_data). Naming
    the current stack version there would be the same unfounded claim and would
    churn on every bump just the same.
    """
    image = entry["runtime"].get("image") or ""
    if not image:
        return image
    if not data.get("published"):
        return f"{image.rsplit(':', 1)[0]}:TBD"
    stack = data["image"].rsplit(":", 1)[-1].split("-", 1)[0]
    return f"{image.rsplit(':', 1)[0]}:{stack}"


def _app_release_notes(stem: str, image: str, lang: str) -> str | None:
    """An externally built app can have a different launcher and package set.
    Use its bilingual body only for the exact published tag, never a later one.
    """
    path = find_changelog(stem, "app")
    log = load_changelog(path) if path else None
    if not log:
        return None
    tag = image.rsplit(":", 1)[-1]
    matches = [block for block in log.get("tags") or [] if str(block.get("tag")) == tag]
    if not any("release_notes" in block for block in matches):
        return None
    if len(matches) != 1 or log.get("image") != stem or image.rsplit("/", 1)[-1] != f"{stem}:{tag}":
        sys.exit(f"Error: ambiguous app release notes for {image} in {path}")
    block = matches[0]
    if not any(entry.get("date") for entry in block.get("entries") or []):
        sys.exit(f"Error: app release notes for {image} have no dated entry in {path}")

    bodies = block["release_notes"]
    if not isinstance(bodies, dict) or set(bodies) != set(LANGS):
        sys.exit(f"Error: expected both release note languages for {image} in {path}")
    commands = []
    for locale in LANGS:
        body = bodies[locale]
        # Web metadata and the Changelog are generated separately. Harbor
        # consumes the same English body without front matter or HTML comments.
        if (not isinstance(body, str) or not body.startswith("## ")
                or "<!--" in body or _changelog_anchor(body + "\n") != -1):
            sys.exit(f"Error: invalid {locale} app release note body for {image} in {path}")
        blocks = re.findall(r"^```bash\n(.*?)\n```$", body, re.M | re.S)
        if not blocks or re.findall(r"^IMG=(.*)$", "\n".join(blocks), re.M) != [image]:
            sys.exit(f"Error: expected IMG={image} in {locale} app release notes in {path}")
        commands.append(blocks)
    if commands[0] != commands[1]:
        sys.exit(f"Error: different launch commands across languages for {image} in {path}")
    return bodies[lang].rstrip()


def render_app(entry: dict, app: str, lang: str = "en", flavor: str = "web") -> str:
    """Compose the app-image description markdown for one backend and one app.

    An app image is the runtime image plus one app package installed on top, so
    the page inherits the runtime prerequisites/contents and documents only the
    app layer: the runtime image it is built on, the app package, the per-app
    environment, and the launch commands (which differ from the runtime page —
    the image carries a launcher and a default CMD).
    """
    s = STRINGS[lang]
    web = flavor == "web"
    name = entry["name"]
    data = entry["app"]["images"][app]
    lines: list[str] = []

    # Hugo front matter — web flavor only.
    if web:
        lines += ["---", f'title: "{app}-{_app_page_name(entry)}"', "---", ""]
        # Apache 2.0 copyright header (only for web — Harbor can't parse HTML comments).
        lines += COPYRIGHT
        _ = lines.append("")
        # Provenance marker, web flavor only — the Harbor-bound plain text
        # carries no HTML comment (see COPYRIGHT above).
        lines += [GENERATED_MARK, ""]

    if data["published"]:
        body = _app_release_notes(f"{app}-{_app_page_name(entry)}", data["image"], lang)
        if body is not None:
            return "\n".join(lines + [body]) + "\n"

    # ── Prerequisites (inherited from the runtime image) ──
    # A vendor-neutral vendor prints a generic model in place of its SKU; the
    # rest of the prerequisite lines (toolkit name, driver) stay verbatim —
    # they are what the launch commands below need.
    model = _app_model(entry, lang)
    lines += _prerequisites(entry, s, web, [model] if model else None)

    # ── Image contents (runtime image ref + Python + the app package) ──
    lines += [f"## {s['image_contents']}", ""]

    runtime_image = _app_runtime_image(entry, data)
    if runtime_image:
        if web:
            lines += [f"### {s['base_image_ref']}", "",
                      f'<div class="ms-3"><code class="plain">{runtime_image}</code> '
                      f'<a href="../../runtime/{name}/" title="{s["base_image_link_title"]}" '
                      f'aria-label="{s["base_image_link_title"]}">'
                      f'<i class="material-icons align-middle size-20">open_in_new</i></a></div>', ""]
        else:
            lines += [f"### {s['base_image_ref']}", "", f"`{runtime_image}`", ""]

    python_ver = entry["runtime"].get("python", "")
    if python_ver:
        lines += [f"### {s['python_version']}", "", python_ver, ""]

    lines += [f"### {s['app_package']}", "", f"`{data['package']}`", ""]
    if data.get("plugin_package"):
        # vllm ships its plugin in the same image as vllm itself — list it as a
        # second application package when a published combo pins one.
        lines += ["", f"`{data['plugin_package']}`", ""]

    # ── Environment (per-app env vars) ──
    # Resolved by gen_data.py per app key (bare app entry plus any
    # version-qualified overlay); fall back for an older images.yaml.
    env = data.get("env")
    if env is None:
        env = resolve_app_env(entry["app"].get("env"), app)
    if env:
        lines += [f"## {s['environment']}", ""]
        for k, v in env.items():
            lines.append(f"- `{k}={v}`")
        lines.append("")

    # ── Launch (per-tier: shell / default CMD / launcher args) ──
    lines += _app_launch(entry, s, data, data["image"])

    return "\n".join(lines).rstrip() + "\n"


def _parse_args(argv: list[str]) -> tuple[bool, bool, bool, list[str], set[str]]:
    """Split CLI flags from positional backend names.

    ``--app-only`` regenerates only the app-image pages (no VERSIONS_DIR needed);
    ``--changelog-only`` rebuilds only the Changelog section of the pages that
    already exist (no VERSIONS_DIR and no images.yaml needed — it is what the
    record steps, the site build and the Harbor upload run);
    ``--check`` compares against existing files and exits 1 on drift (hook / CI);
    ``--layer`` scopes the requested-backend write to one layer (base/runtime/app,
    default all). The gendoc finalize passes it so a base refresh never rewrites
    runtime pages and vice versa — cross-layer writes are discarded by the caller,
    and an unmarked page in the other layer would abort the run for nothing.
    """
    app_only = changelog_only = check = False
    layers: set[str] = {"base", "runtime", "app"}
    names: list[str] = []
    it = iter(argv)
    for a in it:
        if a == "--app-only":
            app_only = True
        elif a == "--changelog-only":
            changelog_only = True
        elif a == "--check":
            check = True
        elif a == "--layer":
            try:
                layer = next(it)
            except StopIteration:
                sys.exit("Error: --layer needs a value (base|runtime|app|all)")
            if layer == "all":
                layers = {"base", "runtime", "app"}
            elif layer in ("base", "runtime", "app"):
                layers = {layer}
            else:
                sys.exit(f"Error: unknown layer '{layer}' (base|runtime|app|all)")
        elif a.startswith("-"):
            sys.exit(f"Error: unknown flag '{a}'")
        else:
            names.append(a)
    return app_only, changelog_only, check, names, layers


def run_changelog_only(root: Path, layers: set[str], check: bool, names: list[str]) -> int:
    """Rebuild the Changelog section of every existing page, or report drift.

    Walks the page directories rather than images.yaml: a page exists or it does
    not, and its stem is what the changelog file is named after. A page with no
    changelog behind it (an unpublished backend, a retired app version, a
    hand-written page) is left alone.

    Positional names restrict the walk to those page stems — a record step
    rebuilds its own backend's pages and nothing else, so an unrelated page is
    never rewritten (and never left dirty) underneath a concurrent run.
    """
    drift: list[str] = []
    changed = 0
    for directory, layer, guarded in _page_dirs(root):
        if layer not in layers or not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if path.stem == "_index":
                continue
            if names and path.stem not in names:
                continue
            cl = find_changelog(path.stem, layer)
            if cl is None:
                continue  # no changelog for this page — not ours to touch
            lang = _lang_of(path)
            section = changelog_section(cl, STRINGS[lang], lang)
            if check:
                if not path.is_file() or rebuild_section(path.read_text(), section) != path.read_text():
                    drift.append(str(path))
                continue
            if write_changelog_section(path, section, guarded):
                changed += 1

    if check:
        if drift:
            print(f"Changelog sections drift: {len(drift)} files differ or are missing:")
            print("\n".join(f"  {p}" for p in drift))
            return 1
        print("Changelog sections up to date.")
        return 0
    print(f"Rebuilt the Changelog section of {changed} page(s).")
    return 0


def _lang_of(path: Path) -> str:
    """Language of a page: its ``content/<lang>/`` directory, else English.

    Only the web pages are per-language; the plain readmes are English and the
    Harbor description carries the English text.
    """
    for parent in path.resolve().parents:
        if parent.parent.name == "content" and parent.name in LANGS:
            return parent.name
    return "en"


def main():
    # Args first: --changelog-only reads neither images.yaml nor the version
    # TSVs, and on a self-hosted runner (the record steps) images.yaml does not
    # exist at all — it is git-ignored and only gen_data.py writes it.
    app_only, changelog_only, check, requested, layers = _parse_args(sys.argv[1:])

    root = repo_root()

    if changelog_only:
        # Positional names scope the rebuild to those page stems — a record
        # step touches its own backend's pages, not the whole tree.
        sys.exit(run_changelog_only(root, layers, check, set(requested)))

    images = yaml.safe_load((root / "docs" / "data" / "images.yaml").read_text())
    backends = {b["name"]: b for b in images.get("backends", [])}

    if app_only:
        # Regenerate only the app-image pages (docs/content/{en,zh-cn}/application/).
        # render_app reads no version TSVs, so VERSIONS_DIR is not required. Run
        # gen_data.py first so images.yaml reflects the current status matrix.
        if check:
            drift = []
            for lang in LANGS:
                out_dir = root / "docs" / "content" / lang / "application"
                for name, entry in backends.items():
                    for app in entry.get("app", {}).get("images", {}):
                        stem = f"{app}-{_app_page_name(entry)}"
                        expected = with_changelog(
                            render_app(entry, app, lang, "web"), stem, "app", lang
                        )
                        path = out_dir / f"{stem}.md"
                        if not path.is_file() or path.read_text() != expected:
                            drift.append(str(path))
            # The Harbor-bound readmes are written by the same non-check run, so
            # they are compared here too — a page that is current while its
            # readme is stale is exactly the drift this check exists to catch.
            for name, entry in backends.items():
                for app in entry.get("app", {}).get("images", {}):
                    stem = f"{app}-{_app_page_name(entry)}"
                    path = app_plain_path(stem)
                    if path is None:
                        continue
                    expected = with_changelog(
                        render_app(entry, app, "en", "plain"), stem, "app", "en"
                    )
                    if not path.is_file() or path.read_text() != expected:
                        drift.append(str(path))
            if drift:
                print(f"App pages drift: {len(drift)} files differ or are missing:")
                print("\n".join(f"  {p}" for p in drift))
                sys.exit(1)
            print("App pages up to date.")
            return

        total = 0
        for lang in LANGS:
            out_dir = root / "docs" / "content" / lang / "application"
            out_dir.mkdir(parents=True, exist_ok=True)
            n = 0
            for name, entry in backends.items():
                for app in entry.get("app", {}).get("images", {}):
                    write_generated(out_dir / f"{app}-{_app_page_name(entry)}.md", render_app(entry, app, lang, "web"))
                    n += 1
                    total += 1
            print(f"Wrote {n} {lang} app web pages to {out_dir}")
        n = _write_app_plain(root, backends)
        print(f"Total: {total} app descriptions, {n} plain readmes")
        return

    vdir = os.environ.get("VERSIONS_DIR")
    versions_dir = Path(vdir).resolve() if vdir else None

    if requested:
        if not versions_dir:
            # Spot-check to stdout: every requested backend, every language, every
            # layer — so a single-backend check never silently covers just one layer.
            for name in requested:
                if name not in backends:
                    sys.exit(f"Error: '{name}' not in images.yaml")
                versions = load_versions(None, name)
                for lang in LANGS:
                    print(render(backends[name], versions, lang, "web"))
                for lang in LANGS:
                    print(render_runtime(backends[name], lang, "web"))
                for lang in LANGS:
                    for app in backends[name].get("app", {}).get("images", {}):
                        print(render_app(backends[name], app, lang, "web"))
            return

        # VERSIONS_DIR set: write only the requested backends to files.
        total = 0
        if "base" in layers:
            for lang in LANGS:
                out_dir = root / "docs" / "content" / lang / "base"
                out_dir.mkdir(parents=True, exist_ok=True)
                for name in requested:
                    if name not in backends:
                        print(f"Warning: '{name}' not in images.yaml — skipping", file=sys.stderr)
                        continue
                    versions = load_versions(versions_dir, name)
                    md = render(backends[name], versions, lang, "web", load_meta(versions_dir, name))
                    write_generated(out_dir / f"{name}.md", md)
                    total += 1
                print(f"Wrote {len(requested)} {lang} base web pages to {out_dir}")

            base_dir = root / "base"
            for name in requested:
                if name not in backends:
                    continue
                versions = load_versions(versions_dir, name)
                md = render(backends[name], versions, "en", "plain", load_meta(versions_dir, name))
                # Not guarded: the plain readme is Harbor-bound, so it carries no
                # marker, and it is written in the same run as the guarded web twin
                # above — a collision aborts the run before this line.
                (base_dir / f"{name}.md").write_text(md)
            print(f"Wrote {len(requested)} base plain readmes to {base_dir}")

        # Runtime web flavor.
        if "runtime" in layers:
            for lang in LANGS:
                out_dir = root / "docs" / "content" / lang / "runtime"
                out_dir.mkdir(parents=True, exist_ok=True)
                for name in requested:
                    if name not in backends:
                        continue
                    md = render_runtime(backends[name], lang, "web")
                    write_generated(out_dir / f"{name}.md", md)
                print(f"Wrote {len(requested)} {lang} runtime web pages to {out_dir}")

            # Runtime plain flavor.
            rt_dir = root / "runtime"
            for name in requested:
                if name not in backends:
                    continue
                md = render_runtime(backends[name], "en", "plain")
                # Not guarded, same reason as the base plain readme above.
                (rt_dir / f"{name}.md").write_text(md)
            print(f"Wrote {len(requested)} runtime plain readmes to {rt_dir}")

        # App, both flavors. Plain goes beside the image's changelog
        # (app/<component>/<stem>.md) — the app layer's component is read off
        # the changelog's own location, never re-derived from the app key.
        if "app" in layers:
            for lang in LANGS:
                out_dir = root / "docs" / "content" / lang / "application"
                out_dir.mkdir(parents=True, exist_ok=True)
                n = 0
                for name in requested:
                    if name not in backends:
                        continue
                    for app in backends[name].get("app", {}).get("images", {}):
                        md = render_app(backends[name], app, lang, "web")
                        write_generated(out_dir / f"{app}-{_app_page_name(backends[name])}.md", md)
                        n += 1
                print(f"Wrote {n} {lang} app web pages to {out_dir}")
            _write_app_plain(root, {name: backends[name] for name in requested if name in backends})
        return

    # File output requires VERSIONS_DIR — without it, only package names
    # (not versions) are emitted, which would silently overwrite versioned
    # pages previously committed via the descriptions CI (see #151).
    # Pass a backend name on the command line for a local stdout preview.
    if not versions_dir:
        print(
            "No VERSIONS_DIR set — skipping file output.\n"
            "Pass a backend name for a stdout preview, e.g.:\n"
            "  python3 scripts/docs/gen_descriptions.py nvidia-cuda13.3",
            file=sys.stderr,
        )
        return

    # ── Base images ──────────────────────────────────────────────
    total = 0

    # Base web flavor: docs/content/{en,zh-cn}/base/
    if "base" in layers:
        for lang in LANGS:
            out_dir = root / "docs" / "content" / lang / "base"
            out_dir.mkdir(parents=True, exist_ok=True)
            for name, entry in backends.items():
                md = render(entry, load_versions(versions_dir, name), lang, "web", load_meta(versions_dir, name))
                write_generated(out_dir / f"{name}.md", md)
                total += 1
            print(f"Wrote {len(backends)} {lang} base web pages to {out_dir}")

        # Base plain flavor: base/<name>.md (Harbor-bound)
        base_dir = root / "base"
        for name, entry in backends.items():
            md = render(entry, load_versions(versions_dir, name), "en", "plain", load_meta(versions_dir, name))
            # Not guarded, same reason as the requested-backend base plain readme.
            (base_dir / f"{name}.md").write_text(md)
        print(f"Wrote {len(backends)} base plain readmes to {base_dir}")

    # ── Runtime images ───────────────────────────────────────────
    if "runtime" in layers:
        # Runtime web flavor: docs/content/{en,zh-cn}/runtime/
        for lang in LANGS:
            out_dir = root / "docs" / "content" / lang / "runtime"
            out_dir.mkdir(parents=True, exist_ok=True)
            for name, entry in backends.items():
                md = render_runtime(entry, lang, "web")
                write_generated(out_dir / f"{name}.md", md)
                total += 1
            print(f"Wrote {len(backends)} {lang} runtime web pages to {out_dir}")

        # Runtime plain flavor: runtime/<name>.md (Harbor-bound)
        runtime_dir = root / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        for name, entry in backends.items():
            md = render_runtime(entry, "en", "plain")
            # Not guarded, same reason as the base plain readme above.
            (runtime_dir / f"{name}.md").write_text(md)
        print(f"Wrote {len(backends)} runtime plain readmes to {runtime_dir}")

    # ── App images ──────────────────────────────────────────────
    # App web flavor: docs/content/{en,zh-cn}/application/{app}-{name}.md, where
    # {name} is the backend's app-layer public identity when it has one.
    total_app = 0
    if "app" in layers:
        for lang in LANGS:
            out_dir = root / "docs" / "content" / lang / "application"
            out_dir.mkdir(parents=True, exist_ok=True)
            n = 0
            for name, entry in backends.items():
                for app in entry.get("app", {}).get("images", {}):
                    md = render_app(entry, app, lang, "web")
                    write_generated(out_dir / f"{app}-{_app_page_name(entry)}.md", md)
                    n += 1
                    total_app += 1
            print(f"Wrote {n} {lang} app web pages to {out_dir}")
        _write_app_plain(root, backends)
    print(f"Total: {total + len(backends) + total_app} descriptions")


if __name__ == "__main__":
    main()
