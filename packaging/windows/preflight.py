"""Validate the native build host and the reviewed Windows release inputs."""
import argparse
from hashlib import file_digest, sha256
from importlib import import_module
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
from struct import unpack_from
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STAGING = HERE / 'staging'
ICON = ROOT / 'assets' / 'LocalShift.ico'
ENGINE = 'ocr/tesseract.exe'
MODEL = 'ocr/tessdata/eng.traineddata'
NOTICE = 'WINDOWS_THIRD_PARTY_NOTICES.md'
INVENTORY = 'manifest.json'
APP_VERSION = '0.5.0'


class PreflightError(ValueError):
    pass


def check_host():
    if sys.platform != 'win32':
        raise PreflightError('Run the Windows release build on native Windows 10/11 x64.')
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 12):
        raise PreflightError('Use a CPython 3.12 x64 virtual environment.')
    if platform.machine().upper() != 'AMD64' or sys.maxsize <= 2**32:
        raise PreflightError('Use x64 CPython on an x64 Windows host.')
    if sys.getwindowsversion().build < 17763:
        raise PreflightError('The Windows build requires Windows 10 1809 or later.')
    if ROOT.name != 'localshift_py':
        raise PreflightError('Name the checkout localshift_py so launcher.py can import the application.')


def require_files(paths):
    missing = [str(path) for path in paths if not path.is_file() or not path.stat().st_size]
    if missing:
        raise PreflightError('Missing or empty required files:\n  ' + '\n  '.join(missing))


def check_x64_pe(path, *, dll=False):
    """Check the PE signature, AMD64 machine and executable/DLL flag."""
    with path.open('rb') as stream:
        dos = stream.read(64)
        if len(dos) == 64 and dos.startswith(b'MZ'):
            stream.seek(unpack_from('<I', dos, 60)[0])
            header = stream.read(26)
            if len(header) == 26 and header.startswith(b'PE\0\0'):
                machine, = unpack_from('<H', header, 4)
                characteristics, magic = unpack_from('<HH', header, 22)
                if (machine == 0x8664 and magic == 0x20b
                        and characteristics & 2 and bool(characteristics & 0x2000) == dll):
                    return
    raise PreflightError(f'Expected a Windows x64 {"DLL" if dll else "executable"}: {path}')


def _approved_path(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or '..' in path.parts
            or any(char in name for char in ('\\', ':', '\0'))):
        return False
    return (
        name in (ENGINE, MODEL, NOTICE)
        or (len(path.parts) == 2 and path.parts[0] == 'ocr' and path.suffix.lower() == '.dll')
        or (len(path.parts) >= 3 and path.parts[:2] in (('licenses', 'ocr'), ('licenses', 'runtime'))
            and path.suffix.lower() in ('', '.txt', '.md', '.html', '.json'))
    )


def check_staging(stage=STAGING):
    """Return the exact approved paths to copy into the release."""
    if stage.is_symlink() or (sys.platform == 'win32' and stage.is_junction()):
        raise PreflightError(f'Use a regular local staging directory: {stage}')
    require_files(stage / name for name in (ENGINE, MODEL, NOTICE, INVENTORY))
    try:
        files = json.loads((stage / INVENTORY).read_text(encoding='utf-8'))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PreflightError(f'Invalid staging manifest {stage / INVENTORY}: {exc}') from exc
    if not isinstance(files, dict) or not all(
        _approved_path(name) and isinstance(digest, str) and re.fullmatch('[0-9a-fA-F]{64}', digest)
        for name, digest in files.items()
    ):
        raise PreflightError('manifest.json must map approved relative paths to their SHA-256 digests.')
    if len({name.casefold() for name in files}) != len(files):
        raise PreflightError('The manifest contains case-insensitive duplicate paths.')
    required = {ENGINE, MODEL, NOTICE}
    if missing := required - files.keys():
        raise PreflightError('List required files in manifest.json: ' + ', '.join(sorted(missing)))
    dlls = sorted(name for name in files if name.lower().endswith('.dll') and name.startswith('ocr/'))
    if not dlls:
        raise PreflightError('Stage and list the reviewed Tesseract runtime DLLs under ocr/.')
    for directory in ('licenses/ocr/', 'licenses/runtime/'):
        if not any(name.startswith(directory) for name in files):
            raise PreflightError(f'Stage and list third-party licence texts under {directory}.')

    require_files(stage / name for name in files)
    actual = set()
    for path in stage.rglob('*'):
        if path.is_symlink() or (sys.platform == 'win32' and path.is_junction()):
            raise PreflightError(f'Use regular local files and directories in staging: {path}')
        if path.is_file():
            actual.add(path.relative_to(stage).as_posix())
    if unexpected := actual - files.keys() - {INVENTORY}:
        raise PreflightError('Remove unreviewed files or add them to the manifest: ' + ', '.join(sorted(unexpected)))
    for name, expected in files.items():
        with (stage / name).open('rb') as stream:
            actual_digest = sha256_stream(stream)
        if actual_digest != expected.lower():
            raise PreflightError(f'SHA-256 mismatch for {stage / name}. Restore the verified input.')
    check_x64_pe(stage / ENGINE)
    for name in dlls:
        check_x64_pe(stage / name, dll=True)
    return (INVENTORY, *sorted(files))


def sha256_stream(stream):
    return file_digest(stream, sha256).hexdigest()


def check_runtime():
    require_files(ROOT / name for name in ('launcher.py', 'LICENSE', 'COPYRIGHT.md', 'legal/AGPL-3.0.txt'))
    require_files([ICON])
    try:
        import PyInstaller
        from packaging.version import Version
        from PIL import Image
        from PySide6.QtCore import QLibraryInfo

        for module in ('PySide6.QtWidgets', 'shiboken6', 'pillow_heif', 'pillow_avif', 'pymupdf'):
            import_module(module)
        sys.path.insert(0, str(ROOT.parent))
        from localshift_py.core.formats import capabilities
    except (ImportError, OSError) as exc:
        raise PreflightError(f'Install packaging/windows/requirements.txt and repair any runtime DLL errors: {exc}') from exc
    if not Version('6.14') <= Version(PyInstaller.__version__) < Version('7'):
        raise PreflightError('Install the PyInstaller version range in packaging/windows/requirements.txt.')
    with Image.open(ICON) as image:
        if image.format != 'ICO' or (256, 256) not in image.ico.sizes():
            raise PreflightError(f'Restore the multi-resolution Windows application icon: {ICON}')
    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    required_plugins = (plugins / 'platforms/qwindows.dll', plugins / 'imageformats/qico.dll')
    require_files(required_plugins)
    for plugin in required_plugins:
        check_x64_pe(plugin, dll=True)
    unavailable = [f'{name} ({cap.detail or cap.backend})' for name, cap in capabilities().items()
                   if not cap.can_write or (name != 'SVG' and not cap.can_read)]
    if unavailable:
        raise PreflightError('Repair the required image/PDF codecs: ' + ', '.join(unavailable))
    subprocess.run([sys.executable, '-m', 'pip', 'check'], check=True)


def check_ocr(stage=STAGING):
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont

    with Image.new('RGB', (940, 240), 'white') as image, BytesIO() as data:
        ImageDraw.Draw(image).text((35, 65), 'LOCAL SHIFT 123', fill='black',
                                  font=ImageFont.load_default(size=75))
        image.save(data, format='PNG')
        payload = data.getvalue()

    executable = stage / ENGINE
    env = dict(os.environ, PATH=str(executable.parent))
    env.pop('TESSDATA_PREFIX', None)
    try:
        result = subprocess.run(
            [str(executable), 'stdin', 'stdout', '--tessdata-dir', str((stage / MODEL).parent), '-l', 'eng'],
            cwd=executable.parent, env=env, input=payload, capture_output=True, timeout=60, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        stderr = getattr(exc, 'stderr', None) or b''
        raise PreflightError(f'Staged Tesseract failed. Check its x64 DLLs and English data: {exc}\n'
                             + stderr.decode('utf-8', errors='replace')) from exc
    if b'LOCAL SHIFT 123' not in b' '.join(result.stdout.upper().split()):
        raise PreflightError('Staged Tesseract ran but failed the English recognition check. Verify eng.traineddata.')


def find_iscc(configured=None):
    candidate = configured or shutil.which('ISCC.exe')
    if candidate and Path(candidate).is_file():
        return Path(candidate).resolve()
    raise PreflightError('Install Inno Setup 6.3 or later and pass --iscc with the path to ISCC.exe or add it to PATH.')


def preflight(*, installer=False, iscc=None):
    check_host()
    check_staging()
    check_runtime()
    check_ocr()
    return find_iscc(iscc) if installer else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', action='store_true')
    parser.add_argument('--iscc', type=Path)
    args = parser.parse_args()
    try:
        preflight(installer=args.installer, iscc=args.iscc)
    except (PreflightError, OSError, subprocess.SubprocessError) as exc:
        print(f'Windows preflight failed: {exc}', file=sys.stderr)
        return 1
    print('Windows preflight passed, including offline English OCR.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
