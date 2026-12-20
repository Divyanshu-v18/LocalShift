"""Windows desktop integration with mocked Windows APIs."""
import ctypes
from pathlib import Path
import subprocess
from unittest.mock import Mock, call

import pytest

pytest.importorskip('PySide6')
from PySide6.QtWidgets import QSystemTrayIcon
from localshift_py.platform import windows
from localshift_py.core.errors import InvalidInputError


def test_open_file_and_explore_folder(tmp_path, monkeypatch):
    folder = tmp_path / 'Résultats & more'
    folder.mkdir()
    file = folder / 'café, image.png'
    file.touch()
    startfile = Mock()
    monkeypatch.setattr(windows.os, 'startfile', startfile, raising=False)
    adapter = windows.WindowsPlatform()

    adapter.open_file(file)
    adapter.open_file(folder)
    assert startfile.call_args_list == [call(str(file)), call(str(folder), 'explore')]

    with pytest.raises((FileNotFoundError, InvalidInputError)):
        adapter.open_file(folder / 'missing.png')
    assert startfile.call_count == 2
    startfile.side_effect = PermissionError('access denied')
    with pytest.raises(PermissionError, match='access denied'):
        adapter.open_file(file)


def test_reveal_groups_available_outputs_and_reports_missing_file(tmp_path, monkeypatch):
    first = tmp_path / 'café, image.png'
    second = tmp_path / 'second output.png'
    other = tmp_path / 'Another folder' / 'résultat.pdf'
    other.parent.mkdir()
    for file in (first, second, other):
        file.touch()
    select = Mock()
    monkeypatch.setattr(windows, '_select_in_explorer', select)

    missing = tmp_path / 'missing.png'
    with pytest.raises((FileNotFoundError, InvalidInputError)):
        windows.WindowsPlatform().reveal_files((first, missing, second, first, other))
    assert select.call_args_list == [call(tmp_path, [first, second]), call(other.parent, [other])]


@pytest.fixture
def shell_apis(monkeypatch):
    ole, shell = Mock(), Mock()
    dll = Mock(side_effect={'ole32.dll': ole, 'shell32.dll': shell}.__getitem__)
    monkeypatch.setattr(ctypes, 'OleDLL', lambda name, **kwargs: dll(name), raising=False)
    return ole, shell


def test_shell_selection_passes_literal_unicode_paths_without_subprocess(shell_apis, monkeypatch):
    ole, shell = shell_apis
    folder = Path('Résultats & photos')
    files = (folder / 'café, image.png', folder / 'l’été 2026.png')
    shell.ILCreateFromPathW.side_effect = [100, 200, 300]
    shell.ILFindLastID.side_effect = [201, 302]
    popen = Mock()
    monkeypatch.setattr(subprocess, 'Popen', popen)

    windows._select_in_explorer(folder, files)

    assert shell.ILCreateFromPathW.call_args_list == [call(str(path)) for path in (folder, *files)]
    folder_id, count, selection, flags = shell.SHOpenFolderAndSelectItems.call_args.args
    assert (folder_id, count, list(selection), flags) == (100, 2, [201, 302], 0)
    assert shell.ILFree.call_args_list == [call(300), call(200), call(100)]
    ole.CoInitializeEx.assert_called_once_with(None, 2)
    ole.CoUninitialize.assert_called_once_with()
    popen.assert_not_called()


def test_shell_selection_releases_handles_on_failure(shell_apis):
    ole, shell = shell_apis
    shell.ILCreateFromPathW.side_effect = [100, 200]
    shell.ILFindLastID.return_value = 201
    shell.SHOpenFolderAndSelectItems.side_effect = PermissionError('access denied')

    with pytest.raises(PermissionError, match='access denied'):
        windows._select_in_explorer(Path('Results'), (Path('Results') / 'image.png',))

    assert shell.ILFree.call_args_list == [call(200), call(100)]
    ole.CoUninitialize.assert_called_once_with()


def test_shell_selection_checks_utf16_path_length(shell_apis):
    ole, shell = shell_apis
    folder = Path('Results')
    shell.ILCreateFromPathW.return_value = 100

    with pytest.raises(OSError, match='too long'):
        windows._select_in_explorer(folder, (folder / ('🙂' * 130 + '.png'),))

    shell.ILCreateFromPathW.assert_called_once_with(str(folder))
    shell.SHOpenFolderAndSelectItems.assert_not_called()
    shell.ILFree.assert_called_once_with(100)
    ole.CoUninitialize.assert_called_once_with()


@pytest.mark.parametrize('tray,visible,available,supported', [
    (True, True, True, True),
    (False, False, True, True),
    (True, False, True, True),
    (True, True, False, True),
    (True, True, True, False),
])
def test_windows_notification_checks_tray_support(monkeypatch, tray, visible, available, supported):
    icon = Mock()
    icon.isVisible.return_value = visible
    adapter = windows.WindowsPlatform()
    adapter._tray = icon if tray else None
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: available)
    monkeypatch.setattr(QSystemTrayIcon, 'supportsMessages', lambda: supported)

    adapter.notify('Finished', 'Result ready')

    if tray and visible and available and supported:
        icon.showMessage.assert_called_once_with('Finished', 'Result ready')
    else:
        icon.showMessage.assert_not_called()
