"""Local Tesseract command-line integration for the Windows adapter."""
import logging
import os
from pathlib import Path
import subprocess
import sys

from ..core.errors import ConversionError, FileAccessError, OutputError, UnsupportedFormatError
from ..core.windows_paths import validate_path

log = logging.getLogger(__name__)
_EXE_ENV = 'LOCALSHIFT_TESSERACT_EXE'
_DATA_ENV = 'LOCALSHIFT_TESSDATA_DIR'
_TIMEOUT_SECONDS = 60


def _local_file(path):
    if not path.is_absolute():
        return False
    try:
        if sys.platform == 'win32':
            validate_path(path)
            return True
        return path.is_file()
    except (ConversionError, OSError):
        return False


def _engine_candidates():
    configured = os.environ.get(_EXE_ENV)
    if configured:
        path = Path(configured)
        if path.suffix.lower() == '.exe':
            yield path
        return

    if getattr(sys, 'frozen', False):
        # The Windows one-folder release keeps the engine and its DLLs beside LocalShift.exe.
        yield Path(sys.executable).parent / 'ocr' / 'tesseract.exe'
        bundle = getattr(sys, '_MEIPASS', None)
        if bundle:
            yield Path(bundle) / 'ocr' / 'tesseract.exe'

    for name in ('ProgramFiles', 'ProgramW6432'):
        directory = os.environ.get(name)
        if directory:
            yield Path(directory) / 'Tesseract-OCR' / 'tesseract.exe'
    for directory in os.get_exec_path():
        # Python's default Windows executable search can include the working directory.
        # Use only explicit absolute PATH entries and an exact executable name.
        path = Path(directory.strip('"'))
        if path.is_absolute():
            yield path / 'tesseract.exe'


def _resources():
    data_override = os.environ.get(_DATA_ENV)
    found_engine = False
    for executable in dict.fromkeys(_engine_candidates()):
        if not _local_file(executable):
            continue
        found_engine = True
        tessdata = Path(data_override) if data_override else executable.parent / 'tessdata'
        if _local_file(tessdata / 'eng.traineddata'):
            return executable, tessdata
    if found_engine:
        raise UnsupportedFormatError(
            f'Tesseract English data is missing or unavailable. Install eng.traineddata in tessdata or set {_DATA_ENV}.')
    raise UnsupportedFormatError(
        f'Tesseract OCR is missing or unavailable. Install it locally or set {_EXE_ENV} to its absolute executable path.')


def recognize_text(image_bytes: bytes) -> str:
    """Recognize one PNG image in English. Called on a Workspace worker thread."""
    executable, tessdata = _resources()
    # A local engine uses its adjacent DLLs and the Windows system libraries.
    env = dict(os.environ, PATH=str(executable.parent))
    env.pop('TESSDATA_PREFIX', None)
    try:
        result = subprocess.run(
            [str(executable), 'stdin', 'stdout', '--tessdata-dir', str(tessdata), '-l', 'eng'],
            input=image_bytes, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False,
            cwd=executable.parent, env=env, timeout=_TIMEOUT_SECONDS,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise OutputError('Tesseract OCR timed out on an image or PDF page. Try a smaller image or scan.') from exc
    except OSError as exc:
        raise FileAccessError('Could not launch Tesseract OCR. Check the installation, its DLLs, and permissions.') from exc
    if result.returncode:
        log.warning('Tesseract OCR exited with status %d', result.returncode)
        raise OutputError('Tesseract OCR could not read this image or page. Check the English model and Tesseract installation.')
    return result.stdout.decode('utf-8', errors='replace').replace('\r\n', '\n')
