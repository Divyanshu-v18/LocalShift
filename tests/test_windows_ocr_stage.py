"""Generated staging fixtures exercise the Windows OCR manifest contract."""
import json
from pathlib import Path
import subprocess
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


def test_windows_system_dll_requires_os_file_and_microsoft_signature(tmp_path, monkeypatch, stage_module):
    prepare, _ = stage_module
    monkeypatch.setattr(prepare, 'known_dll_names', lambda: frozenset())
    monkeypatch.setattr(prepare, 'check_x64_pe', lambda *args, **kwargs: None)
    monkeypatch.setattr(prepare, 'windows_resource_protected', lambda path: False)
    for name in ('msimg32.dll', 'kernel32.dll', 'user32.dll', 'msvcrt.dll',
                 'vcruntime140.dll', 'thirdparty.dll'):
        (tmp_path / name).write_bytes(b'fixture')
    signed = lambda path: path.name not in ('thirdparty.dll',)
    for name in ('msimg32.dll', 'kernel32.dll', 'user32.dll', 'msvcrt.dll'):
        assert prepare.is_windows_system_dll(name, system_dir=tmp_path, signature_verifier=signed)
    assert prepare.is_windows_system_dll('api-ms-win-core-file-l1-1-0.dll', system_dir=tmp_path,
                                          api_set_resolver=lambda name: True)
    assert not prepare.is_windows_system_dll('api-ms-win-invented.dll', system_dir=tmp_path,
                                              api_set_resolver=lambda name: False)
    assert not prepare.is_windows_system_dll('thirdparty.dll', system_dir=tmp_path, signature_verifier=signed)
    assert not prepare.is_windows_system_dll('missing.dll', system_dir=tmp_path, signature_verifier=signed)
    assert not prepare.is_windows_system_dll('vcruntime140.dll', system_dir=tmp_path,
                                             signature_verifier=signed)
    assert not prepare.is_windows_system_dll('../msimg32.dll', system_dir=tmp_path,
                                             signature_verifier=signed)


def test_kernel32_known_dll_uses_loader_registry_when_signature_check_fails(tmp_path, monkeypatch, stage_module):
    prepare, _ = stage_module
    monkeypatch.setattr(prepare, 'check_x64_pe', lambda *args, **kwargs: None)
    (tmp_path / 'kernel32.dll').write_bytes(b'OS fixture')
    accepted, reason = prepare.classify_windows_system_dll(
        'kernel32.dll', system_dir=tmp_path, known_dlls={'kernel32.dll'},
        signature_verifier=lambda path: (False, 'Authenticode status=NotSigned'))
    assert accepted and 'KnownDLL' in reason
    assert not prepare.is_windows_system_dll(
        'invented.dll', system_dir=tmp_path, known_dlls={'invented.dll'},
        signature_verifier=lambda path: True)


def test_protected_system_files_do_not_depend_on_authenticode(tmp_path, monkeypatch, stage_module):
    prepare, _ = stage_module
    monkeypatch.setattr(prepare, 'check_x64_pe', lambda *args, **kwargs: None)
    for name in ('bcrypt.dll', 'msimg32.dll', 'user32.dll', 'gdi32.dll', 'advapi32.dll'):
        (tmp_path / name).write_bytes(b'OS fixture')
        accepted, reason = prepare.classify_windows_system_dll(
            name, system_dir=tmp_path, known_dlls=(), protected_verifier=lambda path: True,
            signature_verifier=lambda path: (False, 'Authenticode status=NoResult'))
        assert accepted and 'Windows Resource Protection' in reason
    (tmp_path / 'thirdparty.dll').write_bytes(b'vendor fixture')
    accepted, reason = prepare.classify_windows_system_dll(
        'thirdparty.dll', system_dir=tmp_path, known_dlls=(), protected_verifier=lambda path: False,
        signature_verifier=lambda path: (False, 'Authenticode status=NoResult'))
    assert not accepted and 'NoResult' in reason


def test_empty_authenticode_result_is_reported_not_trusted(tmp_path, monkeypatch, stage_module):
    prepare, _ = stage_module
    monkeypatch.setattr(prepare.subprocess, 'run',
                        lambda *args, **kwargs: subprocess.CompletedProcess(
                            args[0], 0, '{"status":"NoResult","subject":""}', ''))
    accepted, detail = prepare.microsoft_signed(tmp_path / 'bcrypt.dll')
    assert not accepted and 'status=NoResult' in detail and 'signer=none' in detail


def test_recursive_dll_imports_accept_msimg32_but_reject_missing_vendor(tmp_path, monkeypatch,
                                                                        capsys, stage_module):
    prepare, _ = stage_module
    ocr = tmp_path / 'ocr'; ocr.mkdir()
    system = tmp_path / 'system'; system.mkdir()
    for name in ('tesseract.exe', 'libcairo-2.dll'):
        (ocr / name).write_bytes(b'fixture')
    (system / 'msimg32.dll').write_bytes(b'Microsoft fixture')
    imports = {'tesseract.exe': {'libcairo-2.dll'},
               'libcairo-2.dll': {'msimg32.dll', 'missing-vendor.dll'}}
    monkeypatch.setattr(prepare, 'check_x64_pe', lambda *args, **kwargs: None)
    monkeypatch.setattr(prepare, 'imported_dlls', lambda path: imports[path.name])
    monkeypatch.setattr(prepare, 'windows_system_directory', lambda: system)
    monkeypatch.setattr(prepare, 'known_dll_names', lambda: frozenset())
    monkeypatch.setattr(prepare, 'windows_resource_protected', lambda path: False)
    monkeypatch.setattr(prepare, 'microsoft_signed', lambda path: path.name == 'msimg32.dll')
    with pytest.raises(ValueError, match='libcairo-2.dll: missing-vendor.dll'):
        prepare.check_dependency_closure(ocr)
    output = capsys.readouterr().out
    assert 'OCR dependency missing-vendor.dll: absent from native Windows system directory' in output
    imports['libcairo-2.dll'].remove('missing-vendor.dll')
    assert prepare.check_dependency_closure(ocr)['libcairo-2.dll'] == ['msimg32.dll']
    assert 'OCR dependency msimg32.dll: signature verifier accepted file' in capsys.readouterr().out


def test_native_diagnostic_checks_system_and_negative_controls(monkeypatch, capsys, stage_module):
    prepare, _ = stage_module
    seen = []
    def classify(name):
        seen.append(name)
        return (not name.startswith(('localshift-missing-', 'api-ms-win-localshift-')),
                'fixture classification')
    monkeypatch.setattr(prepare, 'classify_windows_system_dll', classify)
    prepare.diagnose_system_dlls()
    assert {'kernel32.dll', 'bcrypt.dll', 'msimg32.dll', 'user32.dll', 'gdi32.dll',
            'advapi32.dll', 'localshift-missing-vendor.dll',
            'api-ms-win-localshift-fabricated.dll'} <= set(seen)
    assert 'bcrypt.dll: Windows system' in capsys.readouterr().out
    monkeypatch.setattr(prepare, 'classify_windows_system_dll', lambda name: (True, 'bad classifier'))
    with pytest.raises(ValueError, match='classifier diagnostic failed'):
        prepare.diagnose_system_dlls()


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
