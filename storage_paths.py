"""Per-user application storage conventions shared by settings and logging."""
import os
from pathlib import Path
import platform


def is_windows():
    return platform.system() == 'Windows'


def windows_data_dir():
    """Use LocalAppData or the standard AppData/Local path under the user profile."""
    value = os.environ.get('LOCALAPPDATA')
    if value and '\0' not in value:
        path = Path(value)
        if path.is_absolute():
            return path / 'LocalShift'
    try:
        home = Path.home()
    except RuntimeError as exc:
        raise OSError('Cannot locate the Windows user profile') from exc
    if not home.is_absolute() or '\0' in str(home):
        raise OSError('Cannot locate the Windows user profile')
    return home / 'AppData' / 'Local' / 'LocalShift'


def create_user_directory(path):
    if is_windows():
        path.mkdir(parents=True, exist_ok=True)
    else:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
