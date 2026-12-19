"""Check the installed desktop files without opening the test runner's browser."""

import os
import runpy
import sys
import xml.etree.ElementTree as ET
from configparser import ConfigParser
from pathlib import Path

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/")
component = "io.github.nicolasferec.FerelixServer"
share = root / "usr/share"
desktop = share / f"applications/{component}.desktop"
entry = ConfigParser(interpolation=None)
entry.read(desktop)
app = entry["Desktop Entry"]
assert "AudioVideo" in app["Categories"].split(";")
assert app["Icon"] == component
assert (share / f"icons/hicolor/scalable/apps/{component}.svg").is_file()
metadata = ET.parse(share / f"metainfo/{component}.metainfo.xml")
assert metadata.findtext("id") == component
assert metadata.findtext("pkgname") == "ferelix-server"
assert metadata.findtext("launchable[@type='desktop-id']") == desktop.name

launcher = root / app["Exec"].lstrip("/")
assert os.access(launcher, os.X_OK)
url = runpy.run_path(str(launcher))["server_url"]
assert url("") == "http://127.0.0.1:8659/"
assert url('FERELIX_HOST=localhost\nFERELIX_PORT="9000"') == "http://127.0.0.1:9000/"
assert url("FERELIX_HOST=::") == "http://[::1]:8659/"
assert url("FERELIX_HOST=192.168.1.3") == "http://192.168.1.3:8659/"
