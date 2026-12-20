"""Failure injection at the output publication and rollback boundaries."""
from concurrent.futures import ThreadPoolExecutor
import ctypes
import errno
from pathlib import Path
import sys
import tempfile
from threading import Barrier
from unittest.mock import Mock, call

import pymupdf
import pytest

from localshift_py import preferences
from localshift_py.core import converter, pdf_advanced, pdf_tools, windows_paths
from localshift_py.core.errors import FileAccessError, OutputError


@pytest.fixture
def simulated_windows(monkeypatch):
    monkeypatch.setattr(converter.windows_paths, 'is_windows', lambda: True)
    monkeypatch.setattr(converter.windows_paths, 'validate_path', lambda *args, **kwargs: None)
    if sys.platform != 'win32':
        def simulated_staging(folder, extension):
            fd, name = tempfile.mkstemp(dir=folder, prefix='.localshift-', suffix=extension)
            try:
                return Path(name), converter._descriptor_identity(fd)
            finally:
                converter.os.close(fd)

        monkeypatch.setattr(windows_paths, 'create_output_staging', simulated_staging)


@pytest.fixture
def mocked_win32_staging(monkeypatch):
    api = Mock()
    monkeypatch.setattr(windows_paths, '_win32', lambda: (api, None, None))
    monkeypatch.setattr(ctypes, 'get_last_error', Mock(return_value=80), raising=False)

    def win_error(code):
        error = PermissionError(errno.EACCES, 'Win32 access error')
        error.winerror = code
        return error

    monkeypatch.setattr(ctypes, 'WinError', win_error, raising=False)
    return api


def test_windows_staging_reserves_new_name_without_clobbering_collision(tmp_path, monkeypatch, mocked_win32_staging):
    api = mocked_win32_staging
    existing = tmp_path / '.localshift-00000001.png'
    existing.write_bytes(b'keep')
    api.CreateFileW.side_effect = [ctypes.c_void_p(-1).value, 17]
    monkeypatch.setattr(windows_paths, 'token_hex', Mock(side_effect=['00000001', '00000002']))
    identity = (42, b'id', 123)
    query = Mock(return_value=identity)
    monkeypatch.setattr(windows_paths, '_publication_id', query)

    path, token = windows_paths.create_output_staging(tmp_path, '.png')

    assert token == identity and path == tmp_path / '.localshift-00000002.png'
    assert existing.read_bytes() == b'keep'
    assert api.CreateFileW.call_args_list == [
        call(str(candidate), 0x10080, 0, None, 1, 0x80, None) for candidate in (existing, path)
    ]
    query.assert_called_once_with(17)
    api.SetFileInformationByHandle.assert_not_called()
    api.CloseHandle.assert_called_once_with(17)


@pytest.mark.parametrize('delete_error', [None, 5, 32])
def test_windows_unverified_staging_uses_only_creation_handle(
    tmp_path, monkeypatch, caplog, delete_error, mocked_win32_staging,
):
    api = mocked_win32_staging
    api.CreateFileW.return_value = 17
    api.SetFileInformationByHandle.return_value = delete_error is None
    ctypes.get_last_error.return_value = delete_error
    monkeypatch.setattr(windows_paths, '_publication_id', Mock(return_value=None))
    monkeypatch.setattr(windows_paths, 'is_windows', lambda: True)
    monkeypatch.setattr(windows_paths, 'validate_path', Mock())
    writer = Mock()
    path_delete = Mock()
    monkeypatch.setattr(windows_paths, 'remove_owned_output', path_delete)

    with pytest.raises(OutputError, match='verify ownership'):
        converter._publish(tmp_path, 'result', '.png', writer)

    writer.assert_not_called()
    path_delete.assert_not_called()
    assert [entry[0] for entry in api.mock_calls] == [
        'CreateFileW', 'SetFileInformationByHandle', 'CloseHandle',
    ]
    handle, method, flag, size = api.SetFileInformationByHandle.call_args.args
    assert (handle, method, flag._obj.value, size) == (17, 4, 1, 1)
    api.CloseHandle.assert_called_once_with(17)
    assert ('File retained' in caplog.text) == (delete_error is not None)


@pytest.mark.parametrize(('code', 'message'), [(5, 'writable folder'), (32, 'in use')])
def test_windows_staging_creation_access_error(tmp_path, monkeypatch, mocked_win32_staging, code, message):
    api = mocked_win32_staging
    api.CreateFileW.return_value = ctypes.c_void_p(-1).value
    ctypes.get_last_error.return_value = code
    monkeypatch.setattr(windows_paths, 'is_windows', lambda: True)
    monkeypatch.setattr(windows_paths, 'validate_path', Mock())
    writer = Mock()
    with pytest.raises(FileAccessError, match=message):
        converter._publish(tmp_path, 'result', '.png', writer)
    writer.assert_not_called()
    api.SetFileInformationByHandle.assert_not_called()
    api.CloseHandle.assert_not_called()


def test_windows_refuses_replaced_staging_before_encoding(simulated_windows, tmp_path, monkeypatch):
    create = windows_paths.create_output_staging
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'keep')

    def replaced_staging(folder, extension):
        path, identity = create(folder, extension)
        replacement.replace(path)
        return path, identity

    monkeypatch.setattr(windows_paths, 'create_output_staging', replaced_staging)
    writer = Mock()
    with pytest.raises(OutputError, match='temporary output changed'):
        converter._publish(tmp_path, 'result', '.png', writer)
    writer.assert_not_called()
    remaining, = tmp_path.iterdir()
    assert remaining.name.startswith('.localshift-')
    assert remaining.read_bytes() == b'keep'


def test_windows_unverified_reopen_can_clean_if_rollback_establishes_identity(
    simulated_windows, tmp_path, monkeypatch,
):
    create = windows_paths.create_output_staging

    def staged_then_unverified(folder, extension):
        staging = create(folder, extension)
        monkeypatch.setattr(converter, '_descriptor_identity', Mock(return_value=None))
        return staging

    monkeypatch.setattr(windows_paths, 'create_output_staging', staged_then_unverified)
    writer = Mock()
    with pytest.raises(OutputError, match='verify the staging file before encoding'):
        converter._publish(tmp_path, 'result', '.png', writer)
    writer.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_concurrent_publications_reserve_distinct_names(tmp_path):
    existing = tmp_path / 'photo.png'
    existing.write_bytes(b'original')
    gate = Barrier(2, timeout=5)

    def publish(payload):
        def write(path):
            path.write_bytes(payload)
            gate.wait()

        return converter._publish(tmp_path, 'photo', '.png', write)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outputs = list(pool.map(publish, (b'first', b'second')))

    assert {path.name for path in outputs} == {'photo 2.png', 'photo 3.png'}
    assert [path.read_bytes() for path in outputs] == [b'first', b'second']
    assert existing.read_bytes() == b'original'
    assert set(tmp_path.iterdir()) == {existing, *outputs}


def test_windows_temporary_sync_can_write(simulated_windows, tmp_path, monkeypatch):
    original = converter.os.fsync

    def windows_sync(fd):
        # Windows FlushFileBuffers requires the underlying handle to have write access.
        converter.os.write(fd, b'')
        return original(fd)

    monkeypatch.setattr(converter.os, 'fsync', windows_sync)
    output = converter._publish(tmp_path, 'photo', '.png', lambda path: path.write_bytes(b'image'))
    assert output.read_bytes() == b'image'


def test_windows_sharing_violation_cleans_partial_output(simulated_windows, tmp_path, monkeypatch):
    original = tmp_path / 'photo.png'
    original.write_bytes(b'keep')

    def fail_copy(source, output, **kwargs):
        output.write(b'partial')
        error = PermissionError(errno.EACCES, 'Sharing violation')
        error.winerror = 32
        raise error

    monkeypatch.setattr(converter.shutil, 'copyfileobj', fail_copy)
    with pytest.raises(FileAccessError, match='in use'):
        converter._publish(tmp_path, 'photo', '.png', lambda path: path.write_bytes(b'encoded'))
    assert original.read_bytes() == b'keep'
    assert list(tmp_path.iterdir()) == [original]


def test_windows_output_probe_reports_a_sharing_violation(tmp_path, monkeypatch):
    monkeypatch.setattr(preferences, 'is_windows', lambda: True)
    monkeypatch.setattr(windows_paths, 'validate_path', Mock())
    error = PermissionError(errno.EACCES, 'Lock violation')
    error.winerror = 33
    monkeypatch.setattr(preferences.tempfile, 'NamedTemporaryFile', Mock(side_effect=error))
    with pytest.raises(ValueError, match='in use'):
        preferences.validate_output_folder(tmp_path)


def test_interrupted_copy_removes_its_partial_output_and_temporary(tmp_path, monkeypatch):
    source = tmp_path / 'photo.png'
    source.write_bytes(b'original')

    def interrupt(source, output, **kwargs):
        output.write(b'partial')
        raise KeyboardInterrupt

    monkeypatch.setattr(converter.shutil, 'copyfileobj', interrupt)
    with pytest.raises(KeyboardInterrupt):
        converter._publish(tmp_path, 'photo', '.png', lambda path: path.write_bytes(b'encoded'))
    assert list(tmp_path.iterdir()) == [source]
    assert source.read_bytes() == b'original'


@pytest.mark.skipif(sys.platform == 'win32', reason='Windows pins staging while the encoder runs')
def test_temporary_replacement_is_neither_published_nor_deleted(tmp_path):
    replacement = tmp_path / 'elsewhere'
    replacement.write_bytes(b'another process')

    def write(path):
        path.write_bytes(b'encoded')
        replacement.replace(path)

    with pytest.raises(OutputError, match='temporary output changed'):
        converter._publish(tmp_path, 'photo', '.png', write)
    remaining, = tmp_path.iterdir()
    assert remaining.name.startswith('.localshift-')
    assert remaining.read_bytes() == b'another process'


@pytest.mark.parametrize('route', ['quick', 'workspace', 'split'])
@pytest.mark.parametrize('replace_output', [False, True])
def test_batch_rollback_after_interruption(route, replace_output, tmp_path, monkeypatch):
    source = tmp_path / 'report.pdf'
    with pymupdf.open() as doc:
        doc.new_page(width=40, height=50)
        doc.new_page(width=40, height=50)
        doc.save(source)
    source_bytes = source.read_bytes()
    replacement = tmp_path / 'replacement'
    if replace_output:
        replacement.write_bytes(b'another process')
    produced = []
    module = {'quick': converter, 'workspace': pdf_tools, 'split': pdf_advanced}[route]
    original_publish = module._publish

    def publish(*args, **kwargs):
        if produced:
            raise KeyboardInterrupt
        path = original_publish(*args, **kwargs)
        produced.append(path)
        if replace_output:
            replacement.replace(path)
        return path

    monkeypatch.setattr(module, '_publish', publish)
    with pytest.raises(KeyboardInterrupt):
        if route == 'quick':
            converter.convert(source, 'PNG')
        elif route == 'workspace':
            pdf_tools.pdf_to_pictures(source, 'PNG')
        else:
            pdf_advanced.organize_pdf(source, 'split', {'every_page': True})
    assert source.read_bytes() == source_bytes
    if replace_output:
        assert set(tmp_path.iterdir()) == {source, produced[0]}
        assert produced[0].read_bytes() == b'another process'
    else:
        assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize('observed,delete', [((42, b'id', 123), True), ((42, b'replacement', 123), False),
                                             ((42, b'id', 456), False), (None, False)])
def test_windows_rollback_compares_and_marks_the_same_handle(tmp_path, monkeypatch, observed, delete, caplog):
    api = Mock()
    api.CreateFileW.return_value = 17
    monkeypatch.setattr(windows_paths, '_win32', lambda: (api, None, None))
    monkeypatch.setattr(windows_paths, 'validate_path', Mock())
    identity = Mock(return_value=observed)
    monkeypatch.setattr(windows_paths, '_publication_id', identity)
    monkeypatch.setattr(ctypes, 'WinError', Mock(), raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', Mock(), raising=False)

    path = tmp_path / 'result.png'
    windows_paths.remove_owned_output(path, (42, b'id', 123))

    api.CreateFileW.assert_called_once_with(str(path), 0x10080, 3, None, 3, 0x00300000, None)
    identity.assert_called_once_with(17)
    api.CloseHandle.assert_called_once_with(17)
    if delete:
        handle, method, flag, size = api.SetFileInformationByHandle.call_args.args
        assert (handle, method, flag._obj.value, size) == (17, 4, 1, 1)
    else:
        api.SetFileInformationByHandle.assert_not_called()
        assert ('file identity unavailable' if observed is None else 'file identity changed') in caplog.text


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires native Windows handles')
def test_native_windows_unknown_staging_identity_cleans_creation(tmp_path, monkeypatch):
    monkeypatch.setattr(windows_paths, '_publication_id', Mock(return_value=None))
    writer = Mock()
    with pytest.raises(OutputError, match='verify ownership'):
        converter._publish(tmp_path, 'result', '.png', writer)
    writer.assert_not_called()
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires native Windows sharing semantics')
def test_native_windows_staging_is_pinned_during_encoding(tmp_path):
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'keep')

    def write(path):
        with pytest.raises(PermissionError):
            replacement.replace(path)
        path.write_bytes(b'encoded')

    output = converter._publish(tmp_path, 'result', '.png', write)
    assert output.read_bytes() == b'encoded'
    assert replacement.read_bytes() == b'keep'
    assert set(tmp_path.iterdir()) == {replacement, output}


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires native Windows handles')
def test_native_windows_cleanup_respects_sharing_locks(tmp_path):
    path = tmp_path / 'locked.png'
    with path.open('w+b') as stream:
        stream.write(b'content')
        stream.flush()
        identity = windows_paths.publication_identity(stream.fileno())
        if identity is None:
            pytest.skip('Test volume does not expose the required file identity')
        # CRT file handles omit FILE_SHARE_DELETE.
        with pytest.raises(OSError) as caught:
            windows_paths.remove_owned_output(path, identity)
        assert windows_paths.is_sharing_violation(caught.value)
    windows_paths.remove_owned_output(path, identity)
    assert not path.exists()
