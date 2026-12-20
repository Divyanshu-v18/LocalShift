"""Run the suite from the package parent so imports resolve consistently."""
import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    package_dir = Path(__file__).resolve().parent
    env = os.environ.copy()
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['QT_QPA_PLATFORM'] = 'offscreen'
    # Python's empty import-path entry will now be the package parent, so the
    # local ``platform`` package cannot shadow the standard-library module.
    env.pop('PYTHONPATH', None)
    return subprocess.call(
        [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
         'localshift_py/tests', *sys.argv[1:]],
        cwd=package_dir.parent,
        env=env,
    )


if __name__ == '__main__':
    raise SystemExit(main())
