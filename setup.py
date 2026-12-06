"""Unbuilt py2app configuration. Run via build.sh from the project root."""
from pathlib import Path
import importlib.util
import os
import platform

if __name__ == '__main__':
    if platform.system() != 'Darwin':
        raise SystemExit('py2app packaging requires macOS.')
    from setuptools import setup
    root = Path(__file__).resolve().parent.parent
    os.chdir(root)
    packages = ['localshift_py', 'PySide6', 'shiboken6', 'PIL', 'pymupdf', 'objc',
                'AppKit', 'Foundation', 'Quartz', 'UserNotifications', 'Vision']
    for name in ('pillow_heif', 'pillow_avif'):
        if importlib.util.find_spec(name) is not None:
            packages.append(name)
    setup(name='LocalShift', version='0.5.0',
          app=['localshift_py/launcher.py'],
          options={'py2app': {'packages': packages,
                              'plist': {'CFBundleName': 'LocalShift',
                                        'CFBundleIdentifier': 'local.localshift.python',
                                        'LSUIElement': True,
                                        'LSMinimumSystemVersion': '13.0',
                                        'NSHighResolutionCapable': True},
                              'argv_emulation': False,
                              'dist_dir': 'localshift_py/dist',
                              'bdist_base': 'localshift_py/build'}},
          setup_requires=['py2app'])
