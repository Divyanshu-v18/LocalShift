"""Stage a hash-pinned Windows Tesseract installer for the existing preflight."""
import argparse
import ctypes
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from preflight import STAGING, check_staging, check_x64_pe

MODEL_SHA256 = 'daa0c97d651c19fba3b25e81317cd697e9908c8208090c94c3905381c23fc047'
APACHE_SHA256 = 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30'
LEPTONICA_SHA256 = '87829abb5bbb00b55a107365da89e9a33f86c4250169e5a1e5588505be7d5806'

# These redistributable runtimes must remain adjacent to Tesseract even if the
# build runner happens to have copies installed in its system directory.
REDISTRIBUTABLE_PREFIXES = ('vcruntime', 'msvcp', 'msvcr', 'vcomp', 'concrt',
                            'mfc', 'libgcc', 'libstdc++', 'libwinpthread')


def digest(path):
    h = sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def require_digest(path, expected):
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f'Missing or changed reviewed input: {path}')


def imported_dlls(path):
    import pefile

    image = pefile.PE(str(path), fast_load=False)
    try:
        imports = set()
        for table in ('DIRECTORY_ENTRY_IMPORT', 'DIRECTORY_ENTRY_DELAY_IMPORT'):
            for entry in getattr(image, table, ()):
                imports.add(entry.dll.decode('ascii').lower())
        return imports
    finally:
        image.close()


def windows_system_directory():
    """Get the native 64-bit Windows system directory from the OS."""
    if os.name != 'nt':
        raise RuntimeError('Windows system DLL classification requires native Windows.')
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
    if not size or size >= len(buffer):
        raise RuntimeError('Could not locate the Windows system directory.')
    return Path(buffer.value)


def microsoft_signed(path):
    """Accept only a valid Microsoft signature, including catalog signatures."""
    literal = str(path).replace("'", "''")
    command = (
        f"$s = Get-AuthenticodeSignature -LiteralPath '{literal}'; "
        "if ($s.Status -eq 'Valid' -and $s.SignerCertificate -and "
        "$s.SignerCertificate.Subject -like '*O=Microsoft Corporation*') { exit 0 }; exit 1"
    )
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, timeout=30, check=False)
    return result.returncode == 0


def api_set_available(name):
    """Ask the Windows loader to resolve an API-set contract from System32."""
    if os.name != 'nt':
        raise RuntimeError('API-set resolution requires native Windows.')
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    load = kernel32.LoadLibraryExW
    load.argtypes = (ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint)
    load.restype = ctypes.c_void_p
    module = load(name, None, 0x00000800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    if not module:
        return False
    kernel32.FreeLibrary.argtypes = (ctypes.c_void_p,)
    kernel32.FreeLibrary(module)
    return True


def is_windows_system_dll(name, *, system_dir=None, signature_verifier=None,
                          api_set_resolver=None):
    """Recognize OS DLLs by their native location and verified publisher."""
    name = name.lower()
    if name.startswith(('api-ms-win-', 'ext-ms-win-')) and re.fullmatch(r'[a-z0-9_.-]+\.dll', name):
        resolve = api_set_resolver or api_set_available
        return resolve(name)
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*\.dll', name):
        return False
    if name != 'msvcrt.dll' and name.startswith(REDISTRIBUTABLE_PREFIXES):
        return False
    directory = system_dir if system_dir is not None else windows_system_directory()
    path = directory / name
    if not path.is_file():
        return False
    verify = signature_verifier or microsoft_signed
    return verify(path)


def check_dependency_closure(ocr_dir):
    binaries = [ocr_dir / 'tesseract.exe', *sorted(ocr_dir.glob('*.dll'))]
    available = {path.name.lower() for path in binaries}
    imports = {}
    system_cache = {}
    for path in binaries:
        check_x64_pe(path, dll=path.suffix.lower() == '.dll')
        imports[path.name] = sorted(imported_dlls(path))
        for name in imports[path.name]:
            if name in available:
                continue
            if name not in system_cache:
                system_cache[name] = is_windows_system_dll(name)
            if system_cache[name]:
                continue
            raise ValueError(f'Unbundled non-system DLL imported by {path.name}: {name}')
    return imports


def copy_runtime_licenses(destination):
    """Copy licence files supplied by the wheels used in the frozen bundle."""
    packages = ('Pillow', 'PyMuPDF', 'PySide6-Essentials', 'shiboken6',
                'pillow-heif', 'pillow-avif-plugin', 'PyInstaller')
    copied = []
    for package in packages:
        distribution = metadata.distribution(package)
        for item in distribution.files or ():
            parts = Path(str(item)).parts
            if not any('license' in part.lower() or 'copying' in part.lower() for part in parts):
                continue
            source = Path(distribution.locate_file(item))
            if not source.is_file() or source.suffix.lower() not in ('', '.txt', '.md', '.html'):
                continue
            target = destination / package.replace('-', '_') / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            copied.append(target.relative_to(destination).as_posix())
    return sorted(copied)


def prepare(extracted, model, engine_license, model_license, leptonica_license, stage=STAGING):
    for path, expected in ((model, MODEL_SHA256), (engine_license, APACHE_SHA256),
                           (model_license, APACHE_SHA256), (leptonica_license, LEPTONICA_SHA256)):
        require_digest(path, expected)
    matches = [path for path in extracted.rglob('tesseract.exe') if path.is_file()]
    if len(matches) != 1:
        raise ValueError(f'Expected one extracted tesseract.exe, found {len(matches)}')
    source = matches[0].parent
    dlls = sorted(source.glob('*.dll'))
    if not dlls:
        raise ValueError('The reviewed installer contains no adjacent OCR DLLs.')
    if stage.exists():
        raise ValueError(f'Remove the old staging directory before preparation: {stage}')
    ocr_dir = stage / 'ocr'
    ocr_dir.mkdir(parents=True)
    for path in (source / 'tesseract.exe', *dlls):
        shutil.copyfile(path, ocr_dir / path.name)
    (ocr_dir / 'tessdata').mkdir()
    shutil.copyfile(model, ocr_dir / 'tessdata' / 'eng.traineddata')
    imports = check_dependency_closure(ocr_dir)

    licenses = stage / 'licenses' / 'ocr'
    licenses.mkdir(parents=True)
    shutil.copyfile(engine_license, licenses / 'Tesseract-Apache-2.0.txt')
    shutil.copyfile(model_license, licenses / 'tessdata-Apache-2.0.txt')
    shutil.copyfile(leptonica_license, licenses / 'Leptonica-BSD.txt')
    (licenses / 'dependency-inventory.json').write_text(
        json.dumps(dict(sorted(imports.items())), indent=2) + '\n', encoding='utf-8')
    installed_license = source / 'doc' / 'LICENSE'
    if not installed_license.is_file() or not installed_license.stat().st_size:
        raise ValueError('The installer did not provide its expected doc/LICENSE.')
    shutil.copyfile(installed_license, licenses / 'installer-LICENSE.txt')

    runtime_licenses = stage / 'licenses' / 'runtime'
    runtime_licenses.mkdir(parents=True)
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    if not python_license.is_file():
        python_license = Path(sys.base_prefix) / 'LICENSE'
    if not python_license.is_file():
        raise ValueError('The CPython runtime licence was not found.')
    shutil.copyfile(python_license, runtime_licenses / 'CPython-LICENSE.txt')
    wheel_licenses = copy_runtime_licenses(runtime_licenses)

    notices = [
        '# Windows third-party inventory', '',
        'OCR engine: Tesseract 5.5.3 Windows x64 installer from tesseract-ocr/tesseract;',
        'installer SHA-256: bee9e3434bd94fd65387d9be28cd467a41f61b1275383b55b0f59a1331270ae4.',
        'English model: tesseract-ocr/tessdata commit ced78752cc61322fb554c280d13360b35b8684e4;',
        f'model SHA-256: {MODEL_SHA256}.', '',
        'Tesseract and tessdata: Apache-2.0. Leptonica: BSD-style licence.',
        'Bundled OCR DLLs and their direct/delay imports:', '',
    ]
    notices.extend(f'- `{name}`: {", ".join(names) or "none"}' for name, names in sorted(imports.items()))
    notices.extend(['', 'The original licence texts are in `licenses/ocr` and `licenses/runtime`.',
                    'Copied wheel licence texts: ' + (', '.join(wheel_licenses) or 'none found.'),
                    'Review the individual image-codec and runtime DLL licences before redistribution.', ''])
    (stage / 'WINDOWS_THIRD_PARTY_NOTICES.md').write_text('\n'.join(notices), encoding='utf-8')
    files = {path.relative_to(stage).as_posix(): digest(path) for path in stage.rglob('*') if path.is_file()}
    (stage / 'manifest.json').write_text(json.dumps(dict(sorted(files.items())), indent=2) + '\n', encoding='utf-8')
    check_staging(stage)
    return stage / 'manifest.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extracted', type=Path, required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--engine-license', type=Path, required=True)
    parser.add_argument('--model-license', type=Path, required=True)
    parser.add_argument('--leptonica-license', type=Path, required=True)
    args = parser.parse_args()
    print(prepare(args.extracted, args.model, args.engine_license,
                  args.model_license, args.leptonica_license))


if __name__ == '__main__':
    main()
