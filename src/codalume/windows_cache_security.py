"""Validate Windows cache permissions using local Windows security APIs."""

import ctypes
from ctypes import wintypes
from pathlib import Path

from codalume.managed_cache import ManagedCacheError

_OWNER_AND_DACL = 0x5
_TOKEN_QUERY = 0x8
_TOKEN_USER = 1
_ACL_SIZE_INFORMATION = 2
_INHERIT_ONLY = 0x08
_TRUSTED_SYSTEM_SIDS = (22, 26)  # LocalSystem and Administrators.
_MUTATION_RIGHTS = 0x500D0156  # Generic write/all and file write, delete and ACL rights.


def _bind(library, name: str, result_type, *argument_types):
    procedure = getattr(library, name)
    procedure.argtypes = argument_types
    procedure.restype = result_type
    return procedure


def _read_security_buffer(procedure, *args) -> ctypes.Array:
    size = wintypes.DWORD()
    procedure(*args, None, 0, ctypes.byref(size))
    if not 0 < size.value <= 65536:
        raise ManagedCacheError("Cannot read Windows cache security information.")
    buffer = ctypes.create_string_buffer(size.value)
    if not procedure(*args, buffer, size.value, ctypes.byref(size)):
        raise ManagedCacheError("Cannot read Windows cache security information.")
    return buffer


def _current_user(advapi, kernel) -> ctypes.Array:
    pointer = ctypes.c_void_p
    open_token = _bind(
        advapi,
        "OpenProcessToken",
        wintypes.BOOL,
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    )
    token_info = _bind(
        advapi,
        "GetTokenInformation",
        wintypes.BOOL,
        wintypes.HANDLE,
        ctypes.c_int,
        pointer,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )
    current_process = _bind(kernel, "GetCurrentProcess", wintypes.HANDLE)
    close_handle = _bind(kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    token = wintypes.HANDLE()
    if not open_token(current_process(), _TOKEN_QUERY, ctypes.byref(token)):
        raise ManagedCacheError("Cannot identify the Windows cache user.")
    try:
        return _read_security_buffer(token_info, token, _TOKEN_USER)
    finally:
        close_handle(token)


def verify_windows_cache_directory(path: Path) -> None:
    """Reject object owners and effective ACL entries that can grant untrusted writes."""
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    pointer_out = ctypes.POINTER(pointer)
    flag_out = ctypes.POINTER(wintypes.BOOL)
    equal_sid = _bind(advapi, "EqualSid", wintypes.BOOL, pointer, pointer)
    known_sid = _bind(advapi, "IsWellKnownSid", wintypes.BOOL, pointer, ctypes.c_int)
    get_security = _bind(
        advapi,
        "GetFileSecurityW",
        wintypes.BOOL,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        pointer,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )
    get_owner = _bind(
        advapi, "GetSecurityDescriptorOwner", wintypes.BOOL, pointer, pointer_out, flag_out
    )
    get_dacl = _bind(
        advapi, "GetSecurityDescriptorDacl", wintypes.BOOL, pointer, flag_out, pointer_out, flag_out
    )
    get_acl_info = _bind(
        advapi, "GetAclInformation", wintypes.BOOL, pointer, pointer, wintypes.DWORD, ctypes.c_int
    )
    get_ace = _bind(advapi, "GetAce", wintypes.BOOL, pointer, wintypes.DWORD, pointer_out)

    token_user = _current_user(advapi, kernel)
    user_sid = ctypes.cast(token_user, pointer_out)[0]

    def trusted(sid: int) -> bool:
        return bool(equal_sid(user_sid, sid)) or any(
            known_sid(sid, kind) for kind in _TRUSTED_SYSTEM_SIDS
        )

    descriptor = _read_security_buffer(get_security, str(path), _OWNER_AND_DACL)
    owner, dacl = pointer(), pointer()
    defaulted, present = wintypes.BOOL(), wintypes.BOOL()
    if not get_owner(descriptor, ctypes.byref(owner), ctypes.byref(defaulted)) or (
        owner.value is None or not trusted(owner.value)
    ):
        raise ManagedCacheError("The Windows cache directory has an untrusted owner.")
    if (
        not get_dacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted))
        or not present.value
        or not dacl.value
    ):
        raise ManagedCacheError("The Windows cache directory has no restricted access list.")
    acl_info = (wintypes.DWORD * 3)()
    if not get_acl_info(dacl, acl_info, ctypes.sizeof(acl_info), _ACL_SIZE_INFORMATION):
        raise ManagedCacheError("Cannot inspect the Windows cache access list.")
    for index in range(acl_info[0]):
        ace = pointer()
        if not get_ace(dacl, index, ctypes.byref(ace)) or ace.value is None:
            raise ManagedCacheError("Cannot inspect the Windows cache access list entry.")
        ace_type, flags = (ctypes.c_ubyte * 2).from_address(ace.value)
        if flags & _INHERIT_ONLY or ace_type == 1:  # Access denied entries cannot grant access.
            continue
        if ace_type != 0:
            raise ManagedCacheError("The Windows cache has an unsupported access list entry.")
        rights = wintypes.DWORD.from_address(ace.value + 4).value
        if rights & _MUTATION_RIGHTS and not trusted(ace.value + 8):
            raise ManagedCacheError("The Windows cache directory allows shared write access.")
