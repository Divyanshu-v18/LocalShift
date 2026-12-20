"""LocalShift desktop entry point for macOS and Windows."""
from __future__ import annotations
import argparse
import logging
import platform
from pathlib import Path
import sys

from .storage_paths import create_user_directory, is_windows, windows_data_dir

_LOG_HANDLER_NAMES = ('LocalShift console', 'LocalShift file')


def log_path():
    if is_windows():
        return windows_data_dir() / 'Logs' / 'localshift.log'
    return Path.home() / 'Library/Logs/LocalShift/localshift.log'


def configure_logging():
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s')
    for handler in root.handlers[:]:
        if handler.name in _LOG_HANDLER_NAMES:
            root.removeHandler(handler)
            try:
                handler.close()
            except OSError:
                root.warning('Cannot close previous LocalShift log handler', exc_info=True)

    for stream in (getattr(sys, 'stderr', None), getattr(sys, 'stdout', None)):
        if stream is not None and not getattr(stream, 'closed', False):
            console = logging.StreamHandler(stream)
            console.set_name(_LOG_HANDLER_NAMES[0])
            console.setFormatter(fmt)
            root.addHandler(console)
            break

    rotation_error = None
    try:
        path = log_path()
        create_user_directory(path.parent)
        # Rotate at startup without importing logging.handlers (which imports socket).
        try:
            if path.stat().st_size > 2_000_000:
                path.replace(path.with_suffix('.log.1'))
        except FileNotFoundError:
            pass
        except OSError as exc:
            rotation_error = exc
        handler = logging.FileHandler(path, encoding='utf-8', errors='backslashreplace')
        handler.set_name(_LOG_HANDLER_NAMES[1])
        handler.setFormatter(fmt)
        root.addHandler(handler)
        if not is_windows():
            try:
                path.chmod(0o600)
            except OSError:
                root.warning('Cannot restrict permissions on log file %s', path, exc_info=True)
    except (OSError, ValueError, RuntimeError):
        root.exception('Cannot open LocalShift log file')
    if rotation_error is not None:
        root.warning('Cannot rotate LocalShift log file %s: %s', path, rotation_error)


log = logging.getLogger(__name__)


def platform_adapter(system):
    if system == 'Darwin':
        from .platform.macos import MacPlatform
        return MacPlatform
    if system == 'Windows':
        from .platform.windows import WindowsPlatform
        return WindowsPlatform
    raise ValueError(f'Unsupported operating system: {system}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--diagnose', action='store_true', help='Log raw mouse observations and permission preflight.')
    args = parser.parse_args(argv)
    system = platform.system()
    if system not in ('Darwin', 'Windows'):
        print(f'LocalShift supports macOS and Windows; detected {system}.', file=sys.stderr)
        print('PyObjC/event monitor/permissions: not tested on this platform.', file=sys.stderr)
        return 2
    configure_logging()
    version = platform.mac_ver()[0] if system == 'Darwin' else platform.release()
    log.info('LocalShift startup platform=%s %s Python=%s diagnose=%s', system, version, sys.version.split()[0], args.diagnose)
    try:
        from PySide6.QtWidgets import QApplication
        adapter = platform_adapter(system)
        from .application import Application
    except ImportError:
        log.exception('LocalShift dependencies could not load on %s; install the runtime requirements', system)
        return 1
    log.info('Runtime imports loaded for %s', system)
    controller = None
    try:
        app = QApplication([sys.argv[0]])
        app.setApplicationName('LocalShift')
        app.setQuitOnLastWindowClosed(False)
        controller = Application(app, adapter(), diagnose=args.diagnose)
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
