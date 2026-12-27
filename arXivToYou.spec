# PyInstaller recipe. ONEFILE=1 makes a single portable file instead of a folder.
import os
import sys

sys.path.insert(0, SPECPATH)
from arxivtoyou import __version__

version = None
if sys.platform == "win32":                 # the name and version Windows shows for the program
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple(int(x) for x in __version__.split(".")) + (0,)
    text = {"FileDescription": "arXiv to you", "ProductName": "arXiv to you", "CompanyName": "Yulun Li",
            "FileVersion": __version__, "ProductVersion": __version__, "OriginalFilename": "arXiv to you.exe"}
    version = VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums), kids=[
        StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in text.items()])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])])])
onefile = os.environ.get("ONEFILE") == "1"
name = "arXiv to you" if sys.platform != "linux" else "arxiv-to-you"
icon = {"win32": "arxivtoyou/assets/icon.ico", "darwin": "icon.icns"}.get(sys.platform)
a = Analysis(["run.py"], datas=[("arxivtoyou/assets", "arxivtoyou/assets"), ("arxivtoyou/presets", "arxivtoyou/presets")],
             hiddenimports=["keyring.backends.Windows", "keyring.backends.macOS", "keyring.backends.SecretService"],
             excludes=["tkinter", "PIL", "numpy", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf", "PySide6.QtOpenGL"])
drop = ("opengl32sw", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "translations")
a.binaries = [b for b in a.binaries if not any(d in b[0] for d in drop)]
a.datas = [d for d in a.datas if "translations" not in d[0]]
pyz = PYZ(a.pure)
if onefile:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name=name, icon=icon, version=version, console=False, upx=False)
else:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name=name, icon=icon, version=version, console=False, upx=False)
    coll = COLLECT(exe, a.binaries, a.datas, name=name, upx=False)
    if sys.platform == "darwin":
        app = BUNDLE(coll, name="arXiv to you.app", icon=icon, bundle_identifier="io.github.arxivtoyou", info_plist={
            "CFBundleShortVersionString": __version__, "NSHighResolutionCapable": True,
            "NSAppleEventsUsageDescription": "arXiv to you adds reading slots to your calendar.",
            "NSCalendarsUsageDescription": "arXiv to you adds reading slots to your calendar."})
