"""Menu-bar application entry point. Native modules load only on Darwin."""
from __future__ import annotations
import argparse
import logging
import platform
from pathlib import Path
import sys


def log_path():
    return Path.home() / 'Library/Logs/LocalShift/localshift.log'


def configure_logging():
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s')
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    root.addHandler(stream)
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Rotate at startup without importing logging.handlers (which imports socket).
        if path.exists() and path.stat().st_size > 2_000_000:
            path.replace(path.with_suffix('.log.1'))
        handler = logging.FileHandler(path, encoding='utf-8')
        handler.setFormatter(fmt)
        root.addHandler(handler)
        path.chmod(0o600)
    except OSError:
        root.exception('Cannot create file log; terminal logging remains active')


log = logging.getLogger(__name__)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--diagnose', action='store_true', help='Log raw mouse observations and permission preflight.')
    args = parser.parse_args(argv)
    if platform.system() != 'Darwin':
        print(f'LocalShift native application requires macOS; detected {platform.system()}.', file=sys.stderr)
        print('PyObjC/event monitor/permissions: not tested on this platform.', file=sys.stderr)
        return 2
    configure_logging()
    log.info('LocalShift startup platform=%s Python=%s diagnose=%s', platform.mac_ver()[0], sys.version.split()[0], args.diagnose)
    try:
        from PySide6.QtWidgets import QApplication
        from .platform.macos import MacPlatform
        from .application import Application
    except ImportError:
        log.exception('PySide6 or PyObjC could not load; install macOS runtime dependencies')
        return 1
    log.info('PySide6 and PyObjC loaded')
    app = QApplication([sys.argv[0]])
    app.setApplicationName('LocalShift')
    app.setQuitOnLastWindowClosed(False)
    controller = None
    try:
        controller = Application(app, MacPlatform(), diagnose=args.diagnose)
        controller.start()
        return app.exec()
    except Exception:
        log.exception('Application startup/runtime failure')
        return 1
    finally:
        if controller is not None:
            controller.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
