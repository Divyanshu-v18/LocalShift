# PyInstaller one-folder build. Use build.py for native preflight and release artifacts.
from pathlib import Path
from shutil import copy2
import sys

sys.path.insert(0, SPECPATH)
from preflight import ICON, NOTICE, ROOT, STAGING, check_host, check_staging

check_host()
staged_files = check_staging()

from PyInstaller.utils.hooks import collect_delvewheel_libs_directory, collect_dynamic_libs

datas = [
    (str(ICON), 'localshift_py/assets'),
    (str(ROOT / 'legal' / 'AGPL-3.0.txt'), 'localshift_py/legal'),
]
binaries = []
for package in ('PIL', 'pillow_heif', 'pillow_avif', 'pymupdf'):
    binaries.extend(collect_dynamic_libs(package))
    libdir = 'pillow.libs' if package == 'PIL' else None
    datas, binaries = collect_delvewheel_libs_directory(package, libdir_name=libdir, datas=datas, binaries=binaries)

analysis = Analysis(
    [str(ROOT / 'launcher.py')],
    pathex=[str(ROOT.parent)],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        'PySide6.QtCore', 'PySide6.QtGui', 'PySide6.QtWidgets',
        'localshift_py.platform.windows', 'localshift_py.platform.tesseract',
        'PIL._imaging', 'pillow_heif', '_pillow_heif', 'pillow_avif', 'pymupdf', 'pymupdf._mupdf', 'pymupdf._extra',
    ],
    excludes=[
        'localshift_py.platform.macos', 'objc', 'AppKit', 'Foundation', 'Quartz',
        'Vision', 'UserNotifications', 'CoreML', 'CoreFoundation',
        'pytest', '_pytest', 'localshift_py.tests', 'localshift_py.ui.demo',
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
    ],
)
archive = PYZ(analysis.pure)
program = EXE(
    archive, analysis.scripts, [],
    exclude_binaries=True, name='LocalShift', console=False,
    icon=str(ICON), contents_directory='_internal', upx=False,
)
bundle = COLLECT(program, analysis.binaries, analysis.datas, name='LocalShift', upx=False)

# Keep the separately launched OCR distribution byte-for-byte intact.
# Adjacent DLLs stay next to tesseract.exe and out of PyInstaller's DLL collection.
destination = Path(DISTPATH) / 'LocalShift'
for name in staged_files:
    target = destination / name
    target.parent.mkdir(parents=True, exist_ok=True)
    copy2(STAGING / name, target)
for name in ('LICENSE', 'COPYRIGHT.md'):
    copy2(ROOT / name, destination / name)
copy2(STAGING / NOTICE, destination / '_internal/localshift_py/THIRD_PARTY_NOTICES.md')
