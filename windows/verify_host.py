"""Run with the isolated embedded interpreter on a Windows runner."""

import hashlib
import json
import os
import sys
from pathlib import Path

dlls = os.add_dll_directory(
    str(Path(sys.executable).parent / "packages/pywin32_system32")
)
if len(sys.argv) == 1:
    sys.path.insert(0, str(Path(__file__).parent))
    from ferelix_host import service, tray, updates
    from ferelix_host.authenticode import verify_authenticode

    assert (
        service.Service._svc_name_ == "Ferelix"
        and tray.NOTIFY
        and callable(updates.check)
    )
    try:
        verify_authenticode(__file__)
    except ValueError as error:
        print(f"Unsigned input rejected: {error}")
    else:
        raise AssertionError("Windows accepted unsigned input")

    # Exercise the actual Job and local control channel without starting an installer.
    job = service.bind_job()
    pipe = service.status_pipe()
    pipe.Close()
    print("Windows host imports passed")
else:
    from cryptography.exceptions import InvalidSignature
    from ferelix_host.release import InstallerParts, valid, verify

    if len(sys.argv) == 3:
        bundle, output = map(Path, sys.argv[1:])
        build = json.loads((bundle / "build.json").read_bytes())
        arch = build["arch"]
        name = f"windows-{arch}.json"
        data = (output / name).read_bytes()
        signature = (output / (name + ".sig")).read_bytes()
        pem = (bundle / "updates.pem").read_bytes()
        info = verify(pem, data, signature, build["version"], arch)
        assert info["authenticode"] == build["authenticode"]
        if info["authenticode"]:
            from ferelix_host.authenticode import verify_authenticode

            verify_authenticode(output / info["file"])
        assert valid(output / info["file"], info)
        for body, sig in [
            (data, b""),
            (data + b" ", signature),
            (data, signature[::-1]),
        ]:
            try:
                verify(pem, body, sig, build["version"], arch)
            except InvalidSignature:
                continue
            raise AssertionError("Invalid manifest accepted")
    else:
        cache, installer, recipe, target = map(Path, sys.argv[1:])
        arch = installer.stem.split("-win-")[-1]
        parts = json.loads(recipe.read_bytes())
        with installer.open("rb") as stream:
            info = {
                "parts": parts,
                "file": installer.name,
                "size": installer.stat().st_size,
                "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
            }
        plan = InstallerParts(cache, info, arch)
        print(f"Incremental download: {plan.transfer_size} of {info['size']} bytes")
        assert set(plan.local) == {1, 2, 3}, plan.local
        assert plan.transfer_size == parts[0]["size"] + parts[4]["size"]
        plan.assemble(target, lambda name, source: (installer.parent / name).open("rb"))
        assert valid(target, info)
