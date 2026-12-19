"""Preflight runs only from Inno's protected staging directory, before copying files."""

import os
import stat
import sys
import winreg
from pathlib import Path

_dlls = os.add_dll_directory(
    str(Path(sys.executable).parent / "packages/pywin32_system32")
)

import pywintypes
import win32file
import win32security as security

TRUSTED_INSTALLER = (
    "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"  # TrustedInstaller
)
TRUSTED = {"S-1-5-18", "S-1-5-32-544", TRUSTED_INSTALLER}
FERELIX = "S-1-5-80-3188422098-73991056-1832637192-1442366597-289676231"


def check(path, *, leaf=False, data=False):
    if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise PermissionError(path)
    descriptor = security.GetFileSecurity(
        str(path),
        security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION,
    )
    acl = descriptor.GetSecurityDescriptorDacl()
    if (
        acl is None
        or security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
        not in TRUSTED
    ):
        raise PermissionError(path)
    # Delete, delete children, change DACL or owner. Also forbid writes to the target.
    forbidden = 0x10000 | 0x40 | 0x40000 | 0x80000 | 0x10000000
    if leaf:
        forbidden |= 0x116 | 0x40000000
    for i in range(acl.GetAceCount()):
        (kind, flags), mask, *fields = acl.GetAce(i)
        if kind == security.ACCESS_DENIED_ACE_TYPE or flags & 8 or not mask & forbidden:
            continue
        sid = security.ConvertSidToStringSid(fields[-1])
        if sid not in TRUSTED and not (leaf and data and sid == FERELIX):
            raise PermissionError(f"{path}: {sid}")


def protect(target, *, data=False):
    if (
        not target.is_absolute()
        or target.drive.startswith("\\\\")
        or target == target.parent
        or ".." in target.parts
    ):
        raise ValueError(target)
    for parent in reversed(target.parents):
        check(parent)
    if not os.path.lexists(target):
        attributes = pywintypes.SECURITY_ATTRIBUTES()
        rules = "O:BAD:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)"
        if not data:
            rules += "(A;OICI;GRGX;;;AU)"
        attributes.SECURITY_DESCRIPTOR = (
            security.ConvertStringSecurityDescriptorToSecurityDescriptor(rules, 1)
        )
        win32file.CreateDirectory(str(target), attributes)
    check(target, leaf=True, data=data)
    if not data and any(target.iterdir()):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Ferelix") as key:
            active = Path(winreg.QueryValueEx(key, "Active")[0])
        if not active.is_relative_to(target / "versions"):
            raise ValueError("Choose an empty directory")


if __name__ == "__main__":
    protect(Path(sys.argv[1]))
    protect(Path(sys.argv[2]), data=True)
