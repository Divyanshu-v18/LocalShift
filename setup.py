"""Standalone macOS packaging configuration."""

from pathlib import Path
import importlib.util
import os
import platform

if __name__ == "__main__":
    if platform.system() != "Darwin":
        raise SystemExit("py2app packaging requires macOS.")

    from setuptools import setup

    root = Path(__file__).resolve().parent.parent
    os.chdir(root)

    packages = [
        "localshift_py",
        "shiboken6",
        "PIL",
        "pymupdf",
        "objc",
        "AppKit",
        "Foundation",
        "Quartz",
        "UserNotifications",
        "Vision",
    ]

    for name in ("pillow_heif", "pillow_avif"):
        if importlib.util.find_spec(name) is not None:
            packages.append(name)

    setup(
        name="LocalShift",
        version="0.5.0",
        app=[{
            "script": "localshift_py/launcher.py",
            "dest_base": "LocalShift",
        }],
        options={
            "py2app": {
                "packages": packages,
                "includes": [
                    "PySide6.QtCore",
                    "PySide6.QtGui",
                    "PySide6.QtWidgets",
                ],
                "excludes": [
                    "pytest",
                    "_pytest",
                    "localshift_py.tests",
                    "localshift_py.ui.demo",
                    "PySide6.QtWebEngineCore",
                    "PySide6.QtWebEngineWidgets",
                    "PySide6.QtWebEngineQuick",
                ],
                "arch": "arm64",
                "plist": {
                    "CFBundleName": "LocalShift",
                    "CFBundleDisplayName": "LocalShift",
                    "CFBundleIdentifier": "local.localshift.python",
                    "CFBundleShortVersionString": "0.5.0",
                    "CFBundleVersion": "0.5.0",
                    "LSUIElement": True,
                    "LSMinimumSystemVersion": "14.0",
                    "NSHighResolutionCapable": True,
                },
                "argv_emulation": False,
                "dist_dir": "localshift_py/dist",
                "bdist_base": "localshift_py/build",
            }
        },
    )
