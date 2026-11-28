import os
import subprocess
import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Flow AI"


def enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, NAME)
    except FileNotFoundError:
        return False
    return True


def command():
    if getattr(sys, "frozen", False):
        return subprocess.list2cmdline([sys.executable])
    root = Path(__file__).resolve().parents[1]
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not shell.is_file():
        raise OSError("PowerShell was not found.")
    return subprocess.list2cmdline(
        [
            shell,
            "-NoProfile",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(root / "scripts" / "launch.ps1"),
        ]
    )


def set_enabled(value):
    if value:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, access=winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
    else:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_KEY, access=winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, NAME)
        except FileNotFoundError:
            pass
