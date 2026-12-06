"""Persistent application preferences, separate from the immutable converter settings."""
from dataclasses import asdict, dataclass, replace
import json
import logging
import os
from pathlib import Path
import tempfile
from .core.settings import Settings

log = logging.getLogger(__name__)


def settings_path():
    return Path.home() / 'Library/Application Support/LocalShift/settings.json'


def validate_output_folder(folder):
    """Prove the selected directory can create and remove a private file."""
    path = Path(folder).expanduser().absolute()
    try:
        if path.is_symlink() or not path.is_dir():
            raise ValueError('Choose an existing folder, not a link.')
        with tempfile.NamedTemporaryFile(dir=path, prefix='.localshift-folder-check-') as probe:
            probe.write(b'check'); probe.flush()
    except OSError as exc:
        log.exception('Output folder write check failed')
        raise ValueError('This folder is not writable. Choose another folder or check its permissions.') from exc
    return str(path)


def validate_input_folder(folder):
    """Validate a file-picker starting directory without writing to it."""
    path = Path(folder).expanduser().absolute()
    if not path.is_dir() or not os.access(path, os.R_OK | os.X_OK):
        raise ValueError('Choose an existing folder that you can read.')
    return str(path)


@dataclass(frozen=True, slots=True)
class Preferences:
    output_folder: str | None = None
    image_quality: int = 90
    wheel_enabled: bool = True
    reveal_in_finder: bool = False
    notifications: bool = True
    reduce_motion_override: bool | None = None
    polling_fallback: bool = False
    wheel_trigger: str = 'shift'
    input_folder: str | None = None

    def __post_init__(self):
        if self.wheel_trigger not in ('shift', 'option', 'always'):
            raise ValueError('Drag wheel trigger must be shift, option or always.')
        if self.output_folder is not None and (not isinstance(self.output_folder, str)
                or not Path(self.output_folder).expanduser().is_absolute()):
            raise ValueError('Output folder must be an absolute path or null.')
        if self.input_folder is not None and (not isinstance(self.input_folder, str)
                or not Path(self.input_folder).expanduser().is_absolute()):
            raise ValueError('Input folder must be an absolute path or null.')
        if type(self.image_quality) is not int or not 1 <= self.image_quality <= 100:
            raise ValueError('Image quality must be an integer from 1 to 100.')
        for key in ('wheel_enabled', 'reveal_in_finder', 'notifications', 'polling_fallback'):
            if type(getattr(self, key)) is not bool:
                raise ValueError(f'{key} must be a boolean.')
        if self.reduce_motion_override is not None and type(self.reduce_motion_override) is not bool:
            raise ValueError('Reduce Motion override must be true, false or null.')

    def initial_input_folder(self):
        if self.input_folder:
            try:
                return validate_input_folder(self.input_folder)
            except (OSError, ValueError):
                log.warning('Saved input folder unavailable; opening the home folder instead.')
        return str(Path.home())

    def output_folder_warning(self):
        if self.output_folder:
            folder = Path(self.output_folder).expanduser()
            try:
                available = not folder.is_symlink() and folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)
            except OSError:
                available = False
            if not available:
                return 'Saved output folder is unavailable. Saving beside the original file instead.'
        return None

    def converter_settings(self):
        warning = self.output_folder_warning()
        if warning:
            log.warning(warning)
        return Settings(output_dir=Path(self.output_folder).expanduser() if self.output_folder and not warning else None,
                        image_quality=self.image_quality)

    @classmethod
    def load(cls, path=None):
        path = Path(path or settings_path())
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                raise ValueError('Settings must be a JSON object.')
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, TypeError) as exc:
            log.warning('Settings could not be loaded; using defaults: %s', exc)
            return cls()

    def save(self, path=None):
        path = Path(path or settings_path())
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                             prefix='.settings-', delete=False) as stream:
                temp = Path(stream.name)
                json.dump(asdict(self), stream, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def updated(self, **changes):
        return replace(self, **changes)
