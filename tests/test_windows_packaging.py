"""Portable checks of Windows packaging inputs and configuration."""
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import ModuleType
from unittest.mock import Mock

from PIL import Image
import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / 'packaging' / 'windows'


@pytest.fixture
def preflight(monkeypatch):
    spec = importlib.util.spec_from_file_location('preflight', PACKAGING / 'preflight.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, 'preflight', module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def staged(tmp_path):
    stage = tmp_path / 'staging'
    names = (
        'ocr/tesseract.exe', 'ocr/engine-runtime.dll', 'ocr/tessdata/eng.traineddata',
        'WINDOWS_THIRD_PARTY_NOTICES.md', 'licenses/ocr/LICENSE.txt', 'licenses/runtime/LICENSE.txt',
    )
    files = {}
    for name in names:
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Text fixtures only. Native PE and OCR checks are stubbed in these tests.
        payload = f'test fixture {name}'.encode()
        path.write_bytes(payload)
        files[name] = sha256(payload).hexdigest()
    (stage / 'manifest.json').write_text(json.dumps(files), encoding='utf-8')
    return stage, names


def test_windows_icon_contains_small_and_large_sizes():
    with Image.open(ROOT / 'assets' / 'LocalShift.ico') as icon:
        assert icon.format == 'ICO'
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.ico.sizes()


def test_preflight_validates_manifest_and_native_inputs(preflight, staged, monkeypatch):
    stage, names = staged
    pe = Mock()
    monkeypatch.setattr(preflight, 'check_x64_pe', pe)
    assert set(preflight.check_staging(stage)) == {*names, 'manifest.json'}
    assert pe.call_args_list[0].args == (stage / preflight.ENGINE,)
    assert pe.call_args_list[1].kwargs == {'dll': True}


@pytest.mark.parametrize('name', [
    'ocr/tesseract.exe', 'ocr/engine-runtime.dll', 'ocr/tessdata/eng.traineddata',
    'WINDOWS_THIRD_PARTY_NOTICES.md', 'licenses/runtime/LICENSE.txt',
])
def test_preflight_names_missing_files(preflight, staged, name):
    stage, _ = staged
    (stage / name).unlink()
    with pytest.raises(preflight.PreflightError, match='Missing or empty') as error:
        preflight.check_staging(stage)
    assert name.split('/')[-1] in str(error.value)


def test_preflight_rejects_changed_extra_and_unreviewed_paths(preflight, staged):
    stage, _ = staged
    extra = stage / 'ocr/extra.dll'
    extra.write_text('unreviewed', encoding='utf-8')
    with pytest.raises(preflight.PreflightError, match='unreviewed files'):
        preflight.check_staging(stage)
    extra.unlink()
    (stage / 'ocr/engine-runtime.dll').write_text('changed', encoding='utf-8')
    with pytest.raises(preflight.PreflightError, match='SHA-256 mismatch'):
        preflight.check_staging(stage)
    manifest = stage / 'manifest.json'
    files = json.loads(manifest.read_text(encoding='utf-8'))
    files['licenses/ocr/../../../external'] = '0' * 64
    manifest.write_text(json.dumps(files), encoding='utf-8')
    with pytest.raises(preflight.PreflightError, match='approved relative paths'):
        preflight.check_staging(stage)


def test_preflight_rejects_non_pe_files(preflight, staged):
    stage, _ = staged
    with pytest.raises(preflight.PreflightError, match='Windows x64 executable'):
        preflight.check_staging(stage)


def test_ocr_preflight_invokes_staged_engine_with_english_data(preflight, staged, monkeypatch):
    stage, _ = staged
    run = Mock(return_value=subprocess.CompletedProcess([], 0, b'LOCAL SHIFT 123\n', b''))
    monkeypatch.setattr(preflight.subprocess, 'run', run)
    monkeypatch.setenv('TESSDATA_PREFIX', 'ignored')
    preflight.check_ocr(stage)
    args = run.call_args.args[0]
    kwargs = run.call_args.kwargs
    assert args == [str(stage / preflight.ENGINE), 'stdin', 'stdout', '--tessdata-dir',
                    str((stage / preflight.MODEL).parent), '-l', 'eng']
    assert kwargs['env']['PATH'] == str(stage / 'ocr')
    assert 'TESSDATA_PREFIX' not in kwargs['env']
    with Image.open(BytesIO(kwargs['input'])) as image:
        assert image.format == 'PNG'


@pytest.mark.skipif(sys.platform == 'win32', reason='Non-Windows build refusal')
@pytest.mark.parametrize('script', ['preflight.py', 'build.py'])
def test_windows_commands_refuse_to_build_on_other_hosts(tmp_path, script):
    args = ['--output', str(tmp_path / 'out')] if script == 'build.py' else []
    result = subprocess.run([sys.executable, str(PACKAGING / script), *args],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 1 and 'native Windows' in result.stderr
    assert not list(tmp_path.iterdir())


def test_spec_wires_onedir_and_preserves_reviewed_ocr_layout(preflight, staged, tmp_path, monkeypatch):
    stage, names = staged
    monkeypatch.setattr(preflight, 'STAGING', stage)
    monkeypatch.setattr(preflight, 'check_host', Mock())
    monkeypatch.setattr(preflight, 'check_staging', lambda: (*names, 'manifest.json'))
    hooks = ModuleType('PyInstaller.utils.hooks')
    hooks.collect_dynamic_libs = Mock(return_value=[])
    hooks.collect_delvewheel_libs_directory = lambda package, **kwargs: (kwargs['datas'], kwargs['binaries'])
    monkeypatch.setitem(sys.modules, 'PyInstaller.utils.hooks', hooks)
    monkeypatch.syspath_prepend(str(PACKAGING))
    analysis = Mock(return_value=Mock())
    exe, collect = Mock(), Mock()
    destination = tmp_path / 'dist' / 'LocalShift'
    (destination / '_internal/localshift_py').mkdir(parents=True)
    runpy.run_path(str(PACKAGING / 'LocalShift.spec'), init_globals={
        'SPECPATH': str(PACKAGING), 'DISTPATH': str(destination.parent),
        'Analysis': analysis, 'EXE': exe, 'PYZ': Mock(), 'COLLECT': collect,
    })
    assert analysis.call_args.args[0] == [str(ROOT / 'launcher.py')]
    assert 'localshift_py.platform.macos' in analysis.call_args.kwargs['excludes']
    assert 'PySide6.QtWidgets' in analysis.call_args.kwargs['hiddenimports']
    assert exe.call_args.kwargs['console'] is False
    assert exe.call_args.kwargs['exclude_binaries'] is True
    assert exe.call_args.kwargs['name'] == collect.call_args.kwargs['name'] == 'LocalShift'
    for name in (*names, 'manifest.json'):
        assert (destination / name).read_bytes() == (stage / name).read_bytes()
    assert (destination / '_internal/localshift_py/THIRD_PARTY_NOTICES.md').is_file()


def test_installer_uses_the_one_folder_tree_and_per_user_shortcuts():
    config = (PACKAGING / 'LocalShift.iss').read_text(encoding='utf-8')
    assert 'PrivilegesRequired=lowest' in config and 'ArchitecturesAllowed=x64os' in config
    assert 'DefaultDirName={localappdata}\\Programs\\LocalShift' in config
    assert 'Source: "{#BundleDir}\\*"' in config and 'recursesubdirs' in config
    assert '{group}\\LocalShift' in config and '{userdesktop}\\LocalShift' in config
    assert 'Flags: unchecked' in config
