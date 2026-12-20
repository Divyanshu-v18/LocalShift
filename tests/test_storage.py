"""Windows storage policy and logging failures exercised without a Windows host."""
import io
import logging
from pathlib import Path
import stat
import sys
from unittest.mock import Mock

import pytest

from localshift_py import main, preferences, storage_paths
from localshift_py.preferences import Preferences


@pytest.fixture
def windows_profile(monkeypatch, tmp_path):
    monkeypatch.setattr(storage_paths.platform, 'system', lambda: 'Windows')
    profile = tmp_path / 'Profile'
    monkeypatch.setattr(Path, 'home', lambda: profile)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'Local App Data'))
    return profile


@pytest.fixture
def logging_root():
    root = logging.getLogger()
    level = root.level
    yield root
    for handler in root.handlers[:]:
        if handler.name in main._LOG_HANDLER_NAMES:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


def test_windows_settings_and_log_paths(windows_profile, tmp_path):
    directory = tmp_path / 'Local App Data' / 'LocalShift'
    assert preferences.settings_path() == directory / 'settings.json'
    assert main.log_path() == directory / 'Logs' / 'localshift.log'
    prefs = Preferences(image_quality=81, wheel_enabled=False)
    prefs.save()
    assert Preferences.load() == prefs
    assert (directory / 'settings.json').is_file()
    assert not windows_profile.exists()


@pytest.mark.parametrize('value', [None, '', 'relative/LocalAppData'])
def test_windows_profile_fallback(windows_profile, monkeypatch, value):
    if value is None:
        monkeypatch.delenv('LOCALAPPDATA')
    else:
        monkeypatch.setenv('LOCALAPPDATA', value)
    directory = windows_profile / 'AppData' / 'Local' / 'LocalShift'
    assert preferences.settings_path() == directory / 'settings.json'
    assert main.log_path() == directory / 'Logs' / 'localshift.log'


def test_macos_storage_paths_and_log_permissions(tmp_path, monkeypatch, logging_root):
    monkeypatch.setattr(storage_paths.platform, 'system', lambda: 'Darwin')
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'unused'))
    assert preferences.settings_path() == tmp_path / 'Library/Application Support/LocalShift/settings.json'
    assert main.log_path() == tmp_path / 'Library/Logs/LocalShift/localshift.log'
    if sys.platform != 'win32':
        main.configure_logging()
        assert stat.S_IMODE(main.log_path().stat().st_mode) == 0o600
        assert stat.S_IMODE(main.log_path().parent.stat().st_mode) == 0o700


def test_settings_directory_error_does_not_switch_locations(windows_profile, tmp_path, caplog):
    directory = tmp_path / 'Local App Data'
    directory.write_text('keep this file', encoding='utf-8')
    assert Preferences.load() == Preferences()
    # Windows can report a path below a regular file as FileNotFoundError,
    # which the loader intentionally treats like absent settings.
    if sys.platform != 'win32':
        assert 'Settings could not be loaded' in caplog.text
    with pytest.raises(OSError):
        Preferences(image_quality=80).save()
    assert directory.read_text(encoding='utf-8') == 'keep this file'
    assert not windows_profile.exists()


@pytest.mark.parametrize('home', [None, Path('relative/profile')])
def test_unavailable_windows_profile_keeps_defaults(windows_profile, monkeypatch, caplog, home):
    monkeypatch.delenv('LOCALAPPDATA')
    if home is None:
        monkeypatch.setattr(Path, 'home', Mock(side_effect=RuntimeError('profile unavailable')))
    else:
        monkeypatch.setattr(Path, 'home', lambda: home)
    assert Preferences.load() == Preferences()
    assert 'Cannot locate the Windows user profile' in caplog.text
    with pytest.raises(OSError, match='Cannot locate the Windows user profile'):
        Preferences(image_quality=80).save()


@pytest.mark.parametrize('locked', [False, True])
def test_rotation_and_log_append_without_standard_streams(windows_profile, monkeypatch, logging_root, locked):
    path = main.log_path()
    path.parent.mkdir(parents=True)
    path.write_bytes(b'x' * 2_000_001)
    backup = path.with_suffix('.log.1')
    backup.write_bytes(b'old log')
    if locked:
        monkeypatch.setattr(Path, 'replace', Mock(side_effect=PermissionError('sharing violation')))
    monkeypatch.setattr(sys, 'stderr', None)
    monkeypatch.setattr(sys, 'stdout', None)
    main.configure_logging()
    logging.getLogger(__name__).info('Workspace ouvert — café')
    current = path.read_text(encoding='utf-8')
    assert current.count('Workspace ouvert — café') == 1
    assert ('Cannot rotate LocalShift log file' in current) == locked
    assert backup.read_bytes() == (b'old log' if locked else b'x' * 2_000_001)
    assert current.startswith('x') == locked


def test_logging_reconfiguration_preserves_external_handlers(windows_profile, monkeypatch, logging_root):
    output = io.StringIO()
    monkeypatch.setattr(sys, 'stderr', output)
    external = logging.NullHandler()
    logging_root.addHandler(external)
    try:
        main.configure_logging()
        main.configure_logging()
        assert external in logging_root.handlers
        logging.getLogger(__name__).warning('one diagnostic')
        assert output.getvalue().count('one diagnostic') == 1
        assert main.log_path().read_text(encoding='utf-8').count('one diagnostic') == 1
    finally:
        logging_root.removeHandler(external)


def test_logging_directory_failure_uses_available_console(windows_profile, tmp_path, monkeypatch, logging_root):
    (tmp_path / 'Local App Data').write_text('keep this file', encoding='utf-8')
    output = io.StringIO()
    monkeypatch.setattr(sys, 'stderr', None)
    monkeypatch.setattr(sys, 'stdout', output)
    main.configure_logging()
    logging.getLogger(__name__).warning('continuing startup')
    assert 'Cannot open LocalShift log file' in output.getvalue()
    assert 'continuing startup' in output.getvalue()


def test_logging_survives_missing_file_and_console(windows_profile, tmp_path, monkeypatch, logging_root, caplog):
    (tmp_path / 'Local App Data').write_text('keep this file', encoding='utf-8')
    monkeypatch.setattr(sys, 'stderr', None)
    monkeypatch.setattr(sys, 'stdout', None)
    main.configure_logging()
    assert 'Cannot open LocalShift log file' in caplog.text
    assert all(handler.name not in main._LOG_HANDLER_NAMES for handler in logging_root.handlers)
