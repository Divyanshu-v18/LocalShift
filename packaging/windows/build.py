"""Build the LocalShift Windows one-folder release and portable ZIP."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from preflight import (APP_VERSION, HERE, INVENTORY, NOTICE, ROOT, STAGING, PreflightError,
                       check_ocr, check_x64_pe, preflight, require_files, sha256_stream)

RELEASE = f'LocalShift-{APP_VERSION}-windows-x64'


def check_bundle(bundle):
    require_files([bundle / 'LocalShift.exe', bundle / 'LICENSE', bundle / 'COPYRIGHT.md',
                   bundle / '_internal/localshift_py/assets/LocalShift.ico',
                   bundle / '_internal/localshift_py/legal/AGPL-3.0.txt',
                   bundle / '_internal/localshift_py/THIRD_PARTY_NOTICES.md'])
    check_x64_pe(bundle / 'LocalShift.exe')
    files = json.loads((STAGING / INVENTORY).read_text(encoding='utf-8'))
    require_files(bundle / name for name in (INVENTORY, NOTICE, *files))
    for name, digest in files.items():
        with (bundle / name).open('rb') as stream:
            if sha256_stream(stream) != digest.lower():
                raise PreflightError(f'The packaged copy does not match the manifest: {name}')
    internal = bundle / '_internal'
    for pattern in ('python312.dll', 'Qt6Core.dll', 'Qt6Gui.dll', 'Qt6Widgets.dll',
                    'qwindows.dll', 'qico.dll', '_imaging*.pyd', '_pillow_heif*.pyd', '_avif*.pyd', '_mupdf*.pyd'):
        if not any(path.is_file() and path.stat().st_size for path in internal.rglob(pattern)):
            raise PreflightError(f'Missing frozen runtime component: {pattern}. Inspect the PyInstaller build log.')
    check_ocr(bundle)


def build(output, *, installer=False, iscc=None):
    compiler = preflight(installer=installer, iscc=iscc)
    output.mkdir(parents=True, exist_ok=True)
    final = output / RELEASE
    if final.exists():
        raise PreflightError(f'Release destination already exists: {final}. Choose a fresh --output directory.')

    with TemporaryDirectory(prefix='.localshift-build-', dir=output) as directory:
        scratch = Path(directory)
        artifacts = scratch / 'release'
        artifacts.mkdir()
        work = ROOT / 'build' / 'windows'
        subprocess.run(
            [sys.executable, '-m', 'PyInstaller', '--clean', '--noconfirm',
             '--distpath', str(artifacts), '--workpath', str(work), str(HERE / 'LocalShift.spec')],
            cwd=ROOT.parent, check=True,
        )
        bundle = artifacts / 'LocalShift'
        check_bundle(bundle)
        shutil.make_archive(str(artifacts / f'{RELEASE}-portable'), 'zip',
                            root_dir=artifacts, base_dir='LocalShift')
        if compiler is not None:
            subprocess.run(
                [str(compiler), f'/DAppVersion={APP_VERSION}', f'/DBundleDir={bundle}',
                 f'/O{artifacts}', str(HERE / 'LocalShift.iss')],
                cwd=HERE, check=True,
            )
            require_files([artifacts / f'{RELEASE}-setup.exe'])

        with (artifacts / 'build-requirements-lock.txt').open('wb') as lock:
            subprocess.run([sys.executable, '-m', 'pip', 'freeze', '--all'], stdout=lock, check=True)
        artifacts.rename(final)
    return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'windows')
    parser.add_argument('--installer', action='store_true')
    parser.add_argument('--iscc', type=Path)
    args = parser.parse_args()
    try:
        final = build(args.output.resolve(), installer=args.installer, iscc=args.iscc)
    except (PreflightError, OSError, subprocess.SubprocessError) as exc:
        print(f'Windows build failed: {exc}', file=sys.stderr)
        return 1
    print(f'Windows release artifacts: {final}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
