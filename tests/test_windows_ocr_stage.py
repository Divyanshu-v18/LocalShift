"""Generated staging fixtures exercise the Windows OCR manifest contract."""
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def stage_module(monkeypatch):
    directory = Path(__file__).resolve().parents[1] / 'packaging' / 'windows'
    monkeypatch.syspath_prepend(str(directory))
    import prepare_ocr
    import preflight
    return prepare_ocr, preflight


def test_dependency_closure_rejects_unbundled_runtime(tmp_path, monkeypatch, stage_module):
    prepare, _ = stage_module
    (tmp_path / 'tesseract.exe').write_bytes(b'fixture')
    (tmp_path / 'liblept.dll').write_bytes(b'fixture')
    monkeypatch.setattr(prepare, 'check_x64_pe', lambda *args, **kwargs: None)
    monkeypatch.setattr(prepare, 'imported_dlls', lambda path: {'liblept.dll', 'libwinpthread-1.dll'}
                        if path.suffix == '.exe' else set())
    with pytest.raises(ValueError, match='libwinpthread-1.dll'):
        prepare.check_dependency_closure(tmp_path)
    (tmp_path / 'libwinpthread-1.dll').write_bytes(b'fixture')
    assert 'tesseract.exe' in prepare.check_dependency_closure(tmp_path)


def test_changed_model_is_rejected_before_staging(tmp_path, stage_module):
    prepare, _ = stage_module
    model = tmp_path / 'eng.traineddata'
    model.write_bytes(b'unreviewed model')
    with pytest.raises(ValueError, match='changed reviewed input'):
        prepare.prepare(tmp_path, model, model, model, model, tmp_path / 'staging')
    assert not (tmp_path / 'staging').exists()


def test_stage_manifest_covers_every_generated_file(tmp_path, monkeypatch, stage_module):
    prepare, preflight = stage_module
    extracted = tmp_path / 'extracted'
    (extracted / 'doc').mkdir(parents=True)
    (extracted / 'tesseract.exe').write_bytes(b'exe fixture')
    (extracted / 'liblept.dll').write_bytes(b'dll fixture')
    (extracted / 'doc' / 'LICENSE').write_text('installer license')
    model = tmp_path / 'eng.traineddata'; model.write_bytes(b'model fixture')
    apache = tmp_path / 'apache.txt'; apache.write_text('apache fixture')
    leptonica = tmp_path / 'leptonica.txt'; leptonica.write_text('leptonica fixture')
    runtime = tmp_path / 'runtime'; runtime.mkdir()
    (runtime / 'LICENSE.txt').write_text('CPython fixture license')
    monkeypatch.setattr(sys, 'base_prefix', str(runtime))
    monkeypatch.setattr(prepare, 'MODEL_SHA256', prepare.digest(model))
    monkeypatch.setattr(prepare, 'APACHE_SHA256', prepare.digest(apache))
    monkeypatch.setattr(prepare, 'LEPTONICA_SHA256', prepare.digest(leptonica))
    monkeypatch.setattr(prepare, 'check_x64_pe', lambda *args, **kwargs: None)
    monkeypatch.setattr(preflight, 'check_x64_pe', lambda *args, **kwargs: None)
    monkeypatch.setattr(prepare, 'imported_dlls', lambda path: set())
    monkeypatch.setattr(prepare, 'copy_runtime_licenses', lambda destination: [])
    stage = tmp_path / 'staging'
    manifest_path = prepare.prepare(extracted, model, apache, apache, leptonica, stage)
    manifest = json.loads(manifest_path.read_text())
    actual = {path.relative_to(stage).as_posix() for path in stage.rglob('*') if path.is_file()}
    assert set(manifest) == actual - {'manifest.json'}
    assert all(manifest[name] == prepare.digest(stage / name) for name in manifest)
    (stage / 'unreviewed.txt').write_text('extra')
    with pytest.raises(preflight.PreflightError, match='unreviewed'):
        preflight.check_staging(stage)
