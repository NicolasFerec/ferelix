"""Small catalogue posters derived from immutable, content-addressed artwork."""

import asyncio
import io
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from app.services.image_cache import image_lock
from app.services.metadata.files import artwork_path, atomic_write

# Bound CPU and decoded image memory independently of streaming and the scan pool.
_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="poster-card")


def _card(source: Path) -> Path:
    if not re.fullmatch(r"[a-f0-9]{64}\.webp", source.name):
        return source
    target = source.with_suffix(".w300.webp")
    try:
        if target.is_symlink():
            return source
        if target.is_file() and target.stat().st_size:
            return target
        with Image.open(source) as picture:
            if picture.width <= 300 or picture.width * picture.height > 40_000_000:
                return source
            picture.thumbnail((300, 600), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            picture.save(output, "WEBP", quality=88)
        with image_lock:
            if not source.is_file() or target.is_symlink():
                return source
            if not target.is_file() or not target.stat().st_size:
                atomic_write(target, output.getvalue())
        return target
    except OSError, ValueError, Image.DecompressionBombError:
        # Existing read-only libraries and older artwork can still serve the original.
        return source


def _resolve(relative: str, card: bool) -> tuple[Path, bool] | None:
    source = artwork_path(relative)
    if not source.is_file():
        return None
    path = _card(source) if card else source
    return path, path != source


async def resolve_artwork(relative: str, card: bool) -> tuple[Path, bool] | None:
    if card:
        return await asyncio.get_running_loop().run_in_executor(_workers, _resolve, relative, True)
    return await asyncio.to_thread(_resolve, relative, False)
