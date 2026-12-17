"""Identify the running API independently of the web client."""

import os
import re
import subprocess
from pathlib import Path

from pydantic import BaseModel


class ServerBuild(BaseModel):
    revision: str
    ref: str
    repository: str


def server_build() -> ServerBuild | None:
    revision = os.getenv("FERELIX_REVISION", "")
    if not revision:
        root = Path(__file__).resolve().parents[3]
        if not (root / ".git").exists():
            return None
        try:
            revision = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=root, text=True, timeout=2, stderr=subprocess.DEVNULL
            ).strip()
        except OSError, subprocess.SubprocessError:
            return None
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        return None
    return ServerBuild(
        revision=revision,
        ref=os.getenv("FERELIX_REF", ""),
        repository=os.getenv("FERELIX_REPOSITORY") or "NicolasFerec/ferelix-server",
    )


# A later checkout does not update the running process.
SERVER_BUILD = server_build()
