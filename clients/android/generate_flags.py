"""Rebuild the TV sprite from the web client's installed flag-icons (PyGObject, librsvg, pycairo)."""
from pathlib import Path
from shutil import copyfile

import cairo
import gi

gi.require_version("Rsvg", "2.0")
from gi.repository import Rsvg

root = Path(__file__).resolve().parent
icons = root.parent / "web/node_modules/flag-icons"
main = root / "app/src/main"
copyfile(icons / "LICENSE", main / "assets/flag-icons-LICENSE.txt")
flags = sorted((icons / "flags/4x3").glob("??.svg"))
width, height, columns = 64, 48, 16
sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, columns * width, ((len(flags) + columns - 1) // columns) * height)
for i, path in enumerate(flags):
    handle = Rsvg.Handle.new_from_file(str(path))
    viewport = Rsvg.Rectangle()
    viewport.width, viewport.height = width, height
    ctx = cairo.Context(sheet)
    ctx.translate(i % columns * width, i // columns * height)
    ctx.rectangle(0, 0, width, height)
    ctx.clip()
    handle.render_document(ctx, viewport)
sheet.write_to_png(str(main / "res/drawable-nodpi/track_flags.png"))
regions = " ".join(path.stem.upper() for path in flags)
(main / "res/values/flag_regions.xml").write_text(
    f'<resources>\n    <string name="flag_regions" translatable="false">{regions}</string>\n</resources>\n'
)
