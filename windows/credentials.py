import ctypes as ct
from ctypes import wintypes as w

TARGET = "Flow AI/OpenAI"
GENERIC = 1
NOT_FOUND = 1168


class Credential(ct.Structure):
    _fields_ = [
        ("flags", w.DWORD),
        ("kind", w.DWORD),
        ("target", w.LPWSTR),
        ("comment", w.LPWSTR),
        ("last_written", w.FILETIME),
        ("blob_size", w.DWORD),
        ("blob", ct.POINTER(ct.c_ubyte)),
        ("persist", w.DWORD),
        ("attribute_count", w.DWORD),
        ("attributes", ct.c_void_p),
        ("alias", w.LPWSTR),
        ("username", w.LPWSTR),
    ]


dll = ct.WinDLL("advapi32", use_last_error=True)
read = dll.CredReadW
read.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ct.POINTER(ct.POINTER(Credential)))
read.restype = w.BOOL
write = dll.CredWriteW
write.argtypes = (ct.POINTER(Credential), w.DWORD)
write.restype = w.BOOL
delete = dll.CredDeleteW
delete.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD)
delete.restype = w.BOOL
free = dll.CredFree
free.argtypes = (ct.c_void_p,)
free.restype = None


def get_key():
    value = ct.POINTER(Credential)()
    if not read(TARGET, GENERIC, 0, ct.byref(value)):
        error = ct.get_last_error()
        if error == NOT_FOUND:
            return ""
        raise ct.WinError(error)
    try:
        return ct.string_at(value.contents.blob, value.contents.blob_size).decode("ascii")
    finally:
        free(value)


def save_key(key):
    key = key.strip()
    if (
        not key.startswith("sk-")
        or not key.isascii()
        or not key.isprintable()
        or any(char.isspace() for char in key)
    ):
        raise ValueError("Enter an OpenAI API key beginning with sk-.")
    data = key.encode("ascii")
    blob = (ct.c_ubyte * len(data)).from_buffer_copy(data)
    credential = Credential(
        kind=GENERIC,
        target=TARGET,
        blob_size=len(blob),
        blob=blob,
        persist=2,
        username="OpenAI",
    )
    try:
        if not write(ct.byref(credential), 0):
            raise ct.WinError(ct.get_last_error())
    finally:
        ct.memset(blob, 0, len(blob))


def remove_key():
    if not delete(TARGET, GENERIC, 0):
        error = ct.get_last_error()
        if error != NOT_FOUND:
            raise ct.WinError(error)
