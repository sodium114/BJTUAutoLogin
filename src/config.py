"""Validated config, atomic writes and Windows per-user password protection."""
import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile

DEFAULTS = {
    "username": "", "password": "", "check_interval": 60,
    "retry_interval": 10, "test_url": "https://www.baidu.com",
    "auto_reconnect": True,
}


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _protect(data, decrypt=False):
    if os.name != "nt":
        raise OSError("密码保护功能需要 Windows")
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    function.argtypes = [ctypes.POINTER(DataBlob), ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         wintypes.DWORD, ctypes.POINTER(DataBlob)]
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(source), None, None, None, None, 1,
                    ctypes.byref(output)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel32.LocalFree(output.data)


def normalize(raw):
    cfg = {**DEFAULTS, **raw}
    for key in ("username", "password"):
        if not isinstance(cfg[key], str):
            cfg[key] = ""
    cfg["username"] = cfg["username"].strip()
    for key, minimum in (("check_interval", 10), ("retry_interval", 5)):
        value = cfg[key]
        cfg[key] = (max(minimum, min(value, 3600))
                    if type(value) is int else DEFAULTS[key])
    if not isinstance(cfg["test_url"], str) or not cfg["test_url"].startswith("https://"):
        cfg["test_url"] = DEFAULTS["test_url"]
    if type(cfg["auto_reconnect"]) is not bool:
        cfg["auto_reconnect"] = True
    return cfg


def load_config(path):
    """Return (config, warning). Legacy plaintext remains readable."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("configuration must be an object")
    except FileNotFoundError:
        return dict(DEFAULTS), ""
    except (OSError, ValueError):
        return dict(DEFAULTS), "配置文件无法读取，已使用默认设置；原文件未覆盖"
    protected = raw.pop("password_protected", None)
    if protected is not None:
        try:
            raw["password"] = _protect(base64.b64decode(protected, validate=True),
                                       decrypt=True).decode("utf-8")
        except (OSError, ValueError, TypeError):
            raw["password"] = ""
            return normalize(raw), "保存的密码无法解密，请在本机重新输入并保存"
    return normalize(raw), ""


def save_config(path, cfg):
    data = normalize(cfg)
    password = data.pop("password")
    data.pop("password_protected", None)
    if password:
        data["password_protected"] = base64.b64encode(
            _protect(password.encode("utf-8"))).decode("ascii")
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".config-", suffix=".tmp", delete=False) as stream:
            temporary = stream.name
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
