"""Permissions for temporary local authorization-test credentials."""

import os
import subprocess
from pathlib import Path


def protect_private_file(path):
    """Restrict a local secret file to its creator and Windows administrators."""
    path = Path(path)
    if os.name == "nt":
        identity = subprocess.run(
            ["whoami"], check=True, capture_output=True, text=True
        ).stdout.strip()
        subprocess.run(
            [
                "icacls",
                str(path),
                "/inheritance:r",
                "/grant:r",
                f"{identity}:(F)",
                "*S-1-5-18:(F)",
                "*S-1-5-32-544:(F)",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    else:
        os.chmod(path, 0o600)
