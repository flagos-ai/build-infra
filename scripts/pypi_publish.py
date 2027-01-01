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

"""Shared wheel publication helpers for the release scripts.

The internal Nexus fan-out keeps its ``user:token`` credential convention. A
package marked ``publish.pypi: true`` in ``packaging/packages.yaml`` is uploaded
once to public PyPI with the repo-level ``PYPI_UPLOAD`` API token; the switch is
conservative, so unmarked packages stay Nexus-only.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_PYPI_URL = "https://upload.pypi.org/legacy/"


def publish_pypi(name: str) -> bool:
    """Whether a wheel package opts into public PyPI.

    Conservative default: unmarked packages stay on the internal Nexus indexes.
    """
    packages = yaml.safe_load((REPO_ROOT / "packaging" / "packages.yaml").read_text()) or {}
    wheels = packages.get("wheels") or []
    for package in wheels:
        if package.get("name") == name:
            return bool((package.get("publish") or {}).get("pypi", False))
    return False


def twine_upload(wheel: Path, repo_url: str, *, public: bool = False) -> None:
    """Upload a wheel through twine, reading the credential from the environment.

    Credentials are passed via env vars so they never appear in logs.
    ``repo_url`` is a pip index URL (ends with ``/simple``) for Nexus; twine
    needs the bare repository URL, so that suffix is stripped. Public PyPI is
    already in the bare repository form and uses the API token convention.
    """
    credential = "PYPI_UPLOAD" if public else "NEXUS_TOKEN"
    token = os.environ.get(credential, "")
    if not token:
        sys.exit(f"ERROR: {credential} env var is empty or unset")
    user = "__token__" if public else token.partition(":")[0]
    password = token if public else token.partition(":")[2]
    env = os.environ.copy()
    env["TWINE_USERNAME"] = user
    env["TWINE_PASSWORD"] = password
    upload_url = repo_url.rstrip("/")
    if not public:
        upload_url = upload_url.removesuffix("/simple")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "twine",
            "upload",
            "--repository-url",
            f"{upload_url}/",
            "--non-interactive",
            str(wheel),
        ],
        check=True,
        env=env,
    )


def publish_public(wheel: Path, name: str) -> None:
    """Upload one Nexus-only-formatted wheel to public PyPI when opted in."""
    if not publish_pypi(name):
        return
    print(">>> uploading to public PyPI")
    # Public PyPI has no per-vendor fan-out and rejects a duplicate file; upload
    # it once, only after the internal release fan-out has succeeded.
    twine_upload(wheel, PUBLIC_PYPI_URL, public=True)
    print("  OK  public")
