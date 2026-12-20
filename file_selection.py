"""Shared menu validation: no conversion or decoder invocation during a drag."""
from pathlib import Path
import stat
from .core.formats import available_targets, input_format, capabilities
from .core.errors import InvalidInputError, CodecUnavailableError, UnsupportedFormatError, FileAccessError
from .core import windows_paths


def describe_files(files):
    if not files:
        raise InvalidInputError('Drag local files, not links or text.')
    kinds = set()
    for path in map(Path, files):
        if windows_paths.is_windows():
            windows_paths.validate_path(path.absolute())
        else:
            try:
                mode = path.lstat().st_mode
            except OSError as exc:
                raise FileAccessError(f'Cannot access {path.name}: {exc.strerror or str(exc)}') from exc
            if not stat.S_ISREG(mode):
                raise InvalidInputError('Choose regular files, not folders or symbolic links.')
        kind = input_format(path)
        if not capabilities()[kind].can_read:
            raise CodecUnavailableError(f'{kind} decoder is unavailable. Install the optional codec.')
        kinds.add(kind)
    formats = available_targets(files)
    if not formats:
        raise UnsupportedFormatError('No common available conversion format for these files.')
    title = Path(files[0]).name if len(files) == 1 else f'{len(files)} files'
    return formats, title, next(iter(kinds)) if len(kinds) == 1 else 'Mixed types'
