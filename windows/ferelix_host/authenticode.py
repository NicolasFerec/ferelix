"""Use Windows' Authenticode policy directly for certificate-signed updates."""

import ctypes as ct
from ctypes.wintypes import DWORD, HANDLE, LPCWSTR
from uuid import UUID


class FileInfo(ct.Structure):
    _fields_ = [
        ("cbStruct", DWORD),
        ("pcwszFilePath", LPCWSTR),
        ("hFile", HANDLE),
        ("pgKnownSubject", ct.c_void_p),
    ]


class TrustData(ct.Structure):
    _fields_ = [
        ("cbStruct", DWORD),
        ("pPolicyCallbackData", ct.c_void_p),
        ("pSIPClientData", ct.c_void_p),
        ("dwUIChoice", DWORD),
        ("fdwRevocationChecks", DWORD),
        ("dwUnionChoice", DWORD),
        ("pFile", ct.POINTER(FileInfo)),
        ("dwStateAction", DWORD),
        ("hWVTStateData", HANDLE),
        ("pwszURLReference", LPCWSTR),
        ("dwProvFlags", DWORD),
        ("dwUIContext", DWORD),
        ("pSignatureSettings", ct.c_void_p),
    ]


def verify_authenticode(path):
    # WINTRUST_ACTION_GENERIC_VERIFY_V2, file subject, no UI, check the chain.
    policy = (ct.c_ubyte * 16).from_buffer_copy(
        UUID("00aac56b-cd44-11d0-8cc2-00c04fc295ee").bytes_le
    )
    file = FileInfo(ct.sizeof(FileInfo), str(path))
    data = TrustData(
        cbStruct=ct.sizeof(TrustData),
        dwUIChoice=2,
        fdwRevocationChecks=1,
        dwUnionChoice=1,
        pFile=ct.pointer(file),
    )
    verify = ct.WinDLL("wintrust", winmode=0x800).WinVerifyTrust
    verify.argtypes = [HANDLE, ct.c_void_p, ct.POINTER(TrustData)]
    verify.restype = ct.c_long
    status = verify(-1, policy, ct.byref(data))
    if status != 0:
        raise ValueError(f"Untrusted Windows signature: {status:#x}")
