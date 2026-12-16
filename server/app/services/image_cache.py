"""Synchronize cache reuse with the daily sweep in the single API process."""

import os
import threading
from pathlib import Path

image_lock = threading.Lock()


def reuse_image(path: Path) -> bool:
    """An old orphan may be reused just before a new database link is committed."""
    with image_lock:
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            return False
        os.utime(path, follow_symlinks=False)
        return True
