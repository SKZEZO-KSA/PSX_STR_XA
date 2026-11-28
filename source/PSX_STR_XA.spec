# -*- mode: python ; coding: utf-8 -*-

import os
from pathlib import Path
import struct
import sysconfig
import tkinter

from PyInstaller.utils.hooks import collect_data_files

platform = sysconfig.get_platform()
machines = {"win32": (0x014C, "win-x86"), "win-amd64": (0x8664, "win-x64"),
            "win-arm64": (0xAA64, "win-arm64")}
if platform not in machines:
    raise SystemExit(f"Unsupported Python build platform: {platform}")
machine, tk_folder = machines[platform]
if str(tkinter.TclVersion).startswith("9"):
    tk_folder += "-tcl9"
tkdnd = collect_data_files("tkinterdnd2", includes=[f"tkdnd/{tk_folder}/**"])
if not tkdnd:
    raise SystemExit(f"tkinterdnd2 does not provide {tk_folder}")
native = Path(os.environ.get("STR_STUDIO_MDEC_DLL", Path(SPECPATH) / "mdec_native.dll"))
with native.open("rb") as codec:
    if codec.read(2) != b"MZ":
        raise SystemExit(f"Invalid Windows codec: {native}")
    codec.seek(0x3C)
    pe_offset, = struct.unpack("<I", codec.read(4))
    codec.seek(pe_offset)
    signature, actual = struct.unpack("<4sH", codec.read(6))
if signature != b"PE\0\0" or actual != machine:
    raise SystemExit(f"Codec architecture 0x{actual:04X} does not match {platform}")

a = Analysis(
    ["PSX_STR_Studio_SKZEZO.py"],
    pathex=[],
    binaries=[(str(native), ".")],
    datas=tkdnd + [(str(Path(SPECPATH) / "studio.ico"), ".")],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "scipy", "pygame"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name=os.environ.get("STR_STUDIO_BUILD_NAME", "PSX_STR_XA"),
    console=False,
    upx=False,
    icon=str(Path(SPECPATH) / "studio.ico"),
)
