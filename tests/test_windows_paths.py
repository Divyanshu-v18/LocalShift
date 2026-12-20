"""Windows filesystem policy exercised with metadata and drive-type fixtures."""
import ctypes
from pathlib import Path, PureWindowsPath
import sys
from unittest.mock import Mock, call

import pytest

from localshift_py.core import windows_paths as win
from localshift_py.core.converter import _descriptor_identity, _publish, convert
from localshift_py.core.errors import FileAccessError, InvalidInputError, OutputError
from localshift_py.core.settings import Settings
from localshift_py.core import workspace_jobs


@pytest.fixture
def volume(monkeypatch):
    root = PureWindowsPath('C:/')
    folder = root / 'Photos'
    file = folder / 'café & portrait.png'
    metadata = {
        str(root): win._Metadata(win._DIRECTORY),
        str(folder): win._Metadata(win._DIRECTORY),
        str(file): win._Metadata(0, size=123),
    }

    def lookup(path):
        if str(path) not in metadata:
            raise FileNotFoundError(str(path))
        info = metadata[str(path)]
        if isinstance(info, OSError):
            raise info
        return info

    inspect = Mock(side_effect=lookup)
    drive = Mock(return_value=win._DRIVE_FIXED)
    monkeypatch.setattr(win, '_drive_type', drive)
    monkeypatch.setattr(win, '_metadata', inspect)
    return root, folder, file, metadata, inspect, drive


@pytest.mark.parametrize('drive_type', [win._DRIVE_FIXED, win._DRIVE_REMOVABLE, win._DRIVE_RAMDISK])
def test_regular_paths_and_drive_roots(volume, drive_type):
    root, folder, file, _, inspect, drive = volume
    drive.return_value = drive_type
    assert win.validate_path(file).size == 123
    assert inspect.call_args_list == [call(root), call(folder), call(file)]
    assert win.validate_path(root, directory=True, output=True).attributes & win._DIRECTORY
    drive.assert_called_with('C:\\')


@pytest.mark.parametrize('path', [
    r'\\server\share\picture.png', r'\\?\UNC\server\share\picture.png',
    r'\\.\C:\picture.png', r'C:picture.png', r'C:\junction\..\picture.png',
    r'C:\photos\image.png:stream',
])
def test_unsafe_spellings_are_rejected_before_any_io(volume, path):
    *_, inspect, drive = volume
    with pytest.raises(InvalidInputError):
        win.validate_path(path)
    inspect.assert_not_called()
    drive.assert_not_called()


@pytest.mark.parametrize('drive_type,match', [
    (win._DRIVE_REMOTE, 'mapped network'), (win._DRIVE_SUBSTITUTED, 'Substituted'), (1, 'unavailable'),
])
def test_unsupported_drives_are_rejected_before_file_inspection(volume, drive_type, match):
    _, _, file, _, inspect, drive = volume
    drive.return_value = drive_type
    with pytest.raises(InvalidInputError, match=match):
        win.validate_path(file)
    inspect.assert_not_called()


@pytest.mark.parametrize('target,expected', [
    (r'\Device\HarddiskVolume7', win._DRIVE_FIXED),
    ('\\??\\Volume{20dc2e8b-81fe-4c21-82b8-38f6a8043a4c}\\', win._DRIVE_FIXED),
    (r'\??\C:\Users\Name\hidden junction', win._DRIVE_SUBSTITUTED),
])
def test_windows_dos_drive_aliases_cannot_mask_ancestors(monkeypatch, target, expected):
    api = Mock()
    api.GetDriveTypeW.return_value = win._DRIVE_FIXED

    def query(drive, buffer, size):
        assert drive == 'C:'
        buffer.value = target
        return len(target)

    api.QueryDosDeviceW.side_effect = query
    monkeypatch.setattr(win, '_win32', lambda: (api, None, None))
    monkeypatch.setattr(ctypes, 'WinError', Mock(), raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', Mock(), raising=False)
    assert win._drive_type('C:\\') == expected

def test_optical_drive_can_be_read_but_not_used_for_output(volume):
    root, _, file, _, _, drive = volume
    drive.return_value = win._DRIVE_CDROM
    assert win.validate_path(file).size
    with pytest.raises(OutputError, match='optical'):
        win.validate_path(root, directory=True, output=True)


@pytest.mark.parametrize('tag', [0xA000000C, 0xA0000003, 0x8000001B])
def test_symlink_junction_and_other_reparse_ancestors_block_traversal(volume, tag):
    root, folder, file, metadata, inspect, _ = volume
    metadata[str(folder)] = win._Metadata(win._DIRECTORY | win._REPARSE_POINT, tag)
    with pytest.raises(InvalidInputError, match='junctions'):
        win.validate_path(file)
    assert inspect.call_args_list == [call(root), call(folder)]
    with pytest.raises(OutputError, match='reparse'):
        win.validate_path(folder, directory=True, output=True)


@pytest.mark.parametrize('attrs', [0x1000, 0x40000, 0x400000])
def test_cloud_recall_flags_reject_files_and_parents(volume, attrs):
    _, folder, file, metadata, inspect, _ = volume
    metadata[str(file)] = win._Metadata(win._REPARSE_POINT | attrs, win._CLOUD_TAG, 123)
    with pytest.raises(InvalidInputError, match='Download it first'):
        win.validate_path(file)
    inspect.reset_mock()
    metadata[str(folder)] = win._Metadata(win._DIRECTORY | win._REPARSE_POINT | attrs, win._CLOUD_TAG)
    with pytest.raises(InvalidInputError, match='Download it first'):
        win.validate_path(file)
    assert call(file) not in inspect.call_args_list


def test_hydrated_cloud_file_and_folder_are_eligible(volume):
    _, folder, file, metadata, _, _ = volume
    metadata[str(folder)] = win._Metadata(win._DIRECTORY | win._REPARSE_POINT, win._CLOUD_TAG)
    metadata[str(file)] = win._Metadata(win._REPARSE_POINT | 0x100000, win._CLOUD_TAG | 0xB000, 123)
    assert win.validate_path(file).size == 123
    win.validate_path(folder, directory=True, output=True)


def test_file_disappearance_and_permission_errors(volume):
    _, _, file, metadata, _, _ = volume
    metadata[str(file)] = PermissionError('denied')
    with pytest.raises(FileAccessError, match='permissions'):
        win.validate_path(file)
    metadata.pop(str(file))
    with pytest.raises(InvalidInputError, match='does not exist'):
        win.validate_path(file)


@pytest.mark.parametrize('name', [
    'CON.pdf', 'PRN .png', 'aux.txt', 'nul.heic', 'Com1.pdf', 'LPT9.jpg', 'COM¹.pdf', 'Lpt³.txt',
    'CONOUT$.txt', 'output!.png ', 'file.png.', 'file:ads.png', 'with<angles>.pdf', 'bad\x01.png',
])
def test_invalid_generated_components(name):
    with pytest.raises(OutputError):
        win.validate_output_name('C:/', name)


def test_output_unicode_component_and_full_path_limits():
    name = '📷' * 125 + '.png'
    assert win._utf16_length(name) == 254
    win.validate_output_name('C:/a', name)  # 259 UTF-16 code units, before the NUL.
    with pytest.raises(OutputError, match='output path is too long'):
        win.validate_output_name('C:/ab', name)
    with pytest.raises(OutputError, match='255 UTF-16'):
        win.validate_output_name('C:/', '📷' * 126 + '.png')
    win.validate_output_name('C:/', 'portrait-page-2 3.JPG')


@pytest.fixture
def simulated_publication(monkeypatch):
    monkeypatch.setattr(win, 'is_windows', lambda: True)
    monkeypatch.setattr(win, 'validate_path', Mock())
    if sys.platform != 'win32':
        def staging(folder, extension):
            path = folder / f'.localshift-fixture{extension}'
            with path.open('x+b') as stream:
                return path, _descriptor_identity(stream.fileno())

        monkeypatch.setattr(win, 'create_output_staging', staging)


def test_windows_exclusive_publication_preserves_suffix_extension_and_existing_file(tmp_path, simulated_publication):
    existing = tmp_path / 'café-page-2.JPG'
    existing.write_bytes(b'original')
    output = _publish(tmp_path, 'café-page-2', '.JPG', lambda p: p.write_bytes(b'new output'))
    assert output.name == 'café-page-2 2.JPG'
    assert existing.read_bytes() == b'original'
    assert output.read_bytes() == b'new output'


def test_too_long_collision_name_aborts_without_overwriting(tmp_path, monkeypatch, simulated_publication):
    original_validator = win.validate_output_name
    windows_folder = 'C:/' + 'd' * 100
    monkeypatch.setattr(win, 'validate_output_name', lambda folder, name: original_validator(windows_folder, name))
    stem = 'x' * (259 - 104 - len('.png'))
    existing = tmp_path / (stem + '.png')
    existing.write_bytes(b'keep')
    with pytest.raises(OutputError, match='output path is too long'):
        _publish(tmp_path, stem, '.png', lambda p: p.write_bytes(b'new output'))
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b'keep'


def test_direct_converter_rejects_windows_path_before_decoding(tmp_path, monkeypatch):
    monkeypatch.setattr(win, 'is_windows', lambda: True)
    check = Mock(side_effect=InvalidInputError('Download it first'))
    monkeypatch.setattr(win, 'validate_path', check)
    source = tmp_path / 'placeholder.png'
    with pytest.raises(InvalidInputError, match='Download it first'):
        convert(source, 'JPG')
    check.assert_called_once_with(source)


def test_windows_saved_destination_checks_policy_before_probe(tmp_path, monkeypatch):
    from localshift_py import preferences

    monkeypatch.setattr(preferences, 'is_windows', lambda: True)
    check = Mock(side_effect=OutputError('Windows mapped network drives are unsupported.'))
    monkeypatch.setattr(win, 'validate_path', check)
    probe = Mock()
    monkeypatch.setattr(preferences.tempfile, 'NamedTemporaryFile', probe)
    with pytest.raises(ValueError, match='mapped network'):
        preferences.validate_output_folder(tmp_path)
    check.assert_called_once_with(tmp_path, directory=True, output=True)
    probe.assert_not_called()
    prefs = preferences.Preferences(output_folder=str(tmp_path))
    assert 'mapped network' in prefs.output_folder_warning()
    assert prefs.converter_settings().output_dir is None


def test_windows_identity_and_result_attribution(monkeypatch):
    class TestPath(PureWindowsPath):
        def absolute(self):
            return self

        def expanduser(self):
            return self

    monkeypatch.setattr(win, 'is_windows', lambda: True)
    monkeypatch.setattr(workspace_jobs, 'Path', TestPath)
    monkeypatch.setattr(win, 'validate_path', Mock())
    first, distinct, alias, missing = map(TestPath, (
        'C:/photos/cat.png', 'C:/photos/CAT.png', 'C:/PHOTOS/cat.png', 'C:/photos/Cat.png',
    ))
    assert first == distinct  # pathlib alone cannot distinguish these on Windows.
    identities = {str(first): (1, b'a'), str(distinct): (1, b'b'), str(alias): (1, b'a')}
    monkeypatch.setattr(win, '_file_id', lambda path: identities.get(str(path)))
    assert win.selection_key(first) == win.selection_key(alias)
    assert win.selection_key(first) != win.selection_key(distinct)
    assert win.selection_key(missing) == str(missing)
    convert_mock = Mock(side_effect=lambda path, *args: path.with_suffix('.jpg'))
    monkeypatch.setattr(workspace_jobs, 'convert_image', convert_mock)

    def validate_local(path, directory=False):
        if str(path) == str(missing):
            raise InvalidInputError('File disappeared')

    paths = (first, distinct, alias, missing)
    results = workspace_jobs.run_jobs(paths, 'JPG', Settings(), validate_local=validate_local)
    assert len(results) == 3
    assert tuple(map(str, results[0].sources)) == (str(first), str(alias))
    assert str(results[1].sources[0]) == str(distinct)
    assert convert_mock.call_count == 2
    status, errors, completed = workspace_jobs.summarize_results(paths, results)
    assert status == '3 converted, 1 failed'
    assert errors == ['Cat.png: File disappeared']
    assert completed == {str(first), str(distinct), str(alias)}


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires native Windows filesystem APIs')
def test_native_fixed_drive_and_file_id(tmp_path):
    path = tmp_path / 'Mixed case.png'
    path.write_bytes(b'content')
    assert win.validate_path(path).size == 7
    alias = path.with_name(path.name.upper())
    if alias.exists() and win._file_id(path) is not None:
        assert win.selection_key(alias) == win.selection_key(path)


@pytest.mark.skipif(sys.platform == 'win32', reason='Exercises existing POSIX naming')
def test_posix_publication_keeps_windows_reserved_spelling(tmp_path):
    output = _publish(tmp_path, 'CON', '.png', lambda p: p.write_bytes(b'content'))
    assert output.name == 'CON.png'
