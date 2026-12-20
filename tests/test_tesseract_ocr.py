"""Windows OCR resource and CLI coverage. Native recognition is opt-in via an installed engine."""
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

from PIL import Image, ImageDraw, ImageFont
import pymupdf
import pytest

from localshift_py.core.errors import FileAccessError, OutputError, UnsupportedFormatError
from localshift_py.core.settings import Settings
from localshift_py.core.workspace_jobs import run_jobs
from localshift_py.platform import tesseract


@pytest.fixture
def isolated_environment(monkeypatch):
    for name in (tesseract._EXE_ENV, tesseract._DATA_ENV, 'ProgramFiles', 'ProgramW6432', 'TESSDATA_PREFIX'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('PATH', '')


def _local_install(folder):
    executable = folder / 'tesseract.exe'
    data = folder / 'tessdata'
    data.mkdir(parents=True)
    executable.write_bytes(b'test executable')
    return executable, data


def test_tesseract_cli_uses_local_english_model_and_png_pipes(isolated_environment, tmp_path, monkeypatch):
    executable, _ = _local_install(tmp_path / 'OCR tools')
    data = tmp_path / 'Données OCR'
    data.mkdir()
    (data / 'eng.traineddata').write_bytes(b'test model')
    monkeypatch.setenv(tesseract._EXE_ENV, str(executable))
    monkeypatch.setenv(tesseract._DATA_ENV, str(data))
    monkeypatch.setenv('TESSDATA_PREFIX', 'ignored')
    run = Mock(return_value=subprocess.CompletedProcess([], 0, b'First line\r\nSecond line\n'))
    monkeypatch.setattr(tesseract.subprocess, 'run', run)

    assert tesseract.recognize_text(b'png bytes') == 'First line\nSecond line\n'
    args, = run.call_args.args
    assert args == [str(executable), 'stdin', 'stdout', '--tessdata-dir', str(data), '-l', 'eng']
    options = run.call_args.kwargs
    assert options['input'] == b'png bytes' and options['shell'] is False
    assert options['stdout'] == subprocess.PIPE and options['timeout'] > 0
    assert options['cwd'] == executable.parent
    assert options['env']['PATH'] == str(executable.parent) and 'TESSDATA_PREFIX' not in options['env']


@pytest.mark.parametrize('bundled', [False, True])
def test_engines_resolve_from_local_install_or_future_bundle(isolated_environment, tmp_path, monkeypatch, bundled):
    if bundled:
        monkeypatch.setattr(sys, 'frozen', True, raising=False)
        monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
        folder = tmp_path / 'ocr'
    else:
        monkeypatch.setenv('ProgramFiles', str(tmp_path))
        folder = tmp_path / 'Tesseract-OCR'
    executable, data = _local_install(folder)
    (data / 'eng.traineddata').write_bytes(b'test model')
    assert tesseract._resources() == (executable, data)


def test_frozen_one_folder_uses_adjacent_ocr_and_honors_explicit_override(
    isolated_environment, tmp_path, monkeypatch,
):
    install = tmp_path / 'Install LocalShift 日本語'
    internal = install / '_internal'
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(install / 'LocalShift.exe'))
    monkeypatch.setattr(sys, '_MEIPASS', str(internal), raising=False)
    adjacent = _local_install(install / 'ocr')
    legacy = _local_install(internal / 'ocr')
    custom = _local_install(tmp_path / 'Explicit OCR')
    for _, data in (adjacent, legacy, custom):
        (data / 'eng.traineddata').write_bytes(b'test model')
    assert tesseract._resources() == adjacent
    monkeypatch.setenv(tesseract._EXE_ENV, str(custom[0]))
    assert tesseract._resources() == custom


def test_missing_resources_do_not_launch_process(isolated_environment, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path('tesseract.exe').write_bytes(b'ignored current directory executable')
    monkeypatch.setenv('PATH', '.')
    run = Mock()
    monkeypatch.setattr(tesseract.subprocess, 'run', run)
    with pytest.raises(UnsupportedFormatError, match='Tesseract OCR is missing'):
        tesseract.recognize_text(b'png')

    executable, _ = _local_install(tmp_path / 'Local OCR')
    monkeypatch.setenv(tesseract._EXE_ENV, str(executable))
    with pytest.raises(UnsupportedFormatError, match='eng.traineddata'):
        tesseract.recognize_text(b'png')
    run.assert_not_called()


@pytest.mark.parametrize('failure,error,message', [
    (OSError('DLL unavailable'), FileAccessError, 'Could not launch'),
    (subprocess.TimeoutExpired([], 60), OutputError, 'timed out'),
    (subprocess.CompletedProcess([], 1, b''), OutputError, 'English model'),
])
def test_engine_errors_are_actionable(monkeypatch, tmp_path, failure, error, message):
    executable, data = tmp_path / 'tesseract.exe', tmp_path / 'tessdata'
    monkeypatch.setattr(tesseract, '_resources', lambda: (executable, data))
    run = Mock(side_effect=failure) if isinstance(failure, Exception) else Mock(return_value=failure)
    monkeypatch.setattr(tesseract.subprocess, 'run', run)
    with pytest.raises(error, match=message):
        tesseract.recognize_text(b'png')


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires native Windows and an installed English Tesseract engine')
def test_native_windows_ocr_image_and_scan(tmp_path):
    try:
        tesseract._resources()
    except UnsupportedFormatError as exc:
        pytest.skip(str(exc))
    png = tmp_path / 'English image.png'
    scanned = tmp_path / 'English scan.pdf'
    with Image.new('RGB', (940, 240), 'white') as image, BytesIO() as buffer:
        ImageDraw.Draw(image).text((35, 65), 'LOCAL SHIFT 123', font=ImageFont.load_default(size=75), fill='black')
        image.save(buffer, format='PNG')
        png.write_bytes(buffer.getvalue())
    with pymupdf.open() as document:
        page = document.new_page(width=470, height=120)
        page.insert_image(page.rect, filename=str(png))
        assert not page.get_text().strip()
        document.save(scanned)

    results = run_jobs((png, scanned), 'ocr', Settings(), recognize=tesseract.recognize_text)
    for result in results:
        assert result.success, result.text
        assert 'LOCAL SHIFT 123' in result.outputs[0].read_text(encoding='utf-8').upper()
    assert results[1].outputs[0].read_text(encoding='utf-8').startswith('Page 1\n')
