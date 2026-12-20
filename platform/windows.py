"""Windows desktop adapter using Qt's system tray."""
from contextlib import ExitStack
import logging
import os
from pathlib import Path
import stat

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from .base import Accessibility, Platform
from ..core import windows_paths
from ..core.errors import ConversionError
from ..ui.theme import NOTIFICATION_TEXT_LIMIT

log = logging.getLogger(__name__)


def _select_in_explorer(folder, paths):
    # Load Win32 APIs only when an Explorer selection is requested.
    from ctypes import OleDLL, c_uint, c_void_p, c_wchar_p, POINTER

    system32 = 0x00000800  # LOAD_LIBRARY_SEARCH_SYSTEM32
    ole = OleDLL('ole32.dll', winmode=system32)
    shell = OleDLL('shell32.dll', winmode=system32)
    ole.CoInitializeEx.argtypes = (c_void_p, c_uint)
    ole.CoUninitialize.argtypes = ()
    ole.CoUninitialize.restype = None
    shell.ILCreateFromPathW.argtypes = (c_wchar_p,)
    shell.ILCreateFromPathW.restype = c_void_p
    shell.ILFree.argtypes = (c_void_p,)
    shell.ILFree.restype = None
    shell.ILFindLastID.argtypes = (c_void_p,)
    shell.ILFindLastID.restype = c_void_p
    shell.SHOpenFolderAndSelectItems.argtypes = (c_void_p, c_uint, POINTER(c_void_p), c_uint)

    with ExitStack() as cleanup:
        ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
        cleanup.callback(ole.CoUninitialize)

        def item_id(path):
            name = str(path)
            # ILCreateFromPathW accepts MAX_PATH UTF-16 code units including the terminator.
            if len(name.encode('utf-16-le', errors='surrogatepass')) >= 520:
                raise OSError(f'Path is too long for File Explorer selection: {path}')
            pidl = shell.ILCreateFromPathW(name)
            if not pidl:
                raise OSError(f'File Explorer cannot access {path}')
            cleanup.callback(shell.ILFree, pidl)
            return pidl

        folder_id = item_id(folder)
        children = [shell.ILFindLastID(item_id(path)) for path in paths]
        # Child pointers refer into the absolute item IDs. Keep those IDs alive through the call.
        selection = (c_void_p * len(children))(*children)
        shell.SHOpenFolderAndSelectItems(folder_id, len(selection), selection, 0)


class WindowsPlatform(Platform):
    supports_drag_wheel = False
    ocr_engine = 'Tesseract on-device for English text'
    workspace_quit_action = True
    workspace_error_notifications = True
    tray_log_action = True
    file_manager_name = 'File Explorer'
    file_picker_hint = 'or choose files from your PC'
    folder_privacy_note = 'LocalShift does not upload files itself.'

    def __init__(self):
        self._tray = None
        self._menu = None

    def start_drag_watcher(self, on_candidate, on_release, *, polling=False, diagnose=False):
        return False

    def stop_watcher(self):
        pass

    def apply_blur(self, window):
        return False

    def recognize_text(self, image_bytes: bytes) -> str:
        from .tesseract import recognize_text

        return recognize_text(image_bytes)

    def accessibility(self):
        get_accessibility = getattr(QApplication.styleHints(), 'accessibility', None)
        if get_accessibility is not None:
            hints = get_accessibility()
            if hints is not None:
                return Accessibility(increase_contrast=hints.contrastPreference() == Qt.ContrastPreference.HighContrast)
        return super().accessibility()

    def validate_workspace_path(self, path, directory=False):
        if windows_paths.is_windows():
            windows_paths.validate_path(path, directory=directory, output=directory)

    def open_file(self, path):
        path = Path(path).absolute()
        if windows_paths.is_windows():
            is_directory = bool(windows_paths.validate_path(path, directory=None).attributes & stat.FILE_ATTRIBUTE_DIRECTORY)
        else:
            mode = path.stat().st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise OSError(f'Choose an existing file or folder: {path}')
            is_directory = stat.S_ISDIR(mode)
        if is_directory:
            os.startfile(str(path), 'explore')
        else:
            os.startfile(str(path))

    def reveal_files(self, paths):
        folders = {}
        failure = None
        distinct = {str(path): path for path in (Path(path).absolute() for path in paths)}
        for path in distinct.values():
            try:
                if windows_paths.is_windows():
                    windows_paths.validate_path(path)
                elif not stat.S_ISREG(path.stat().st_mode):
                    raise OSError(f'Expected an output file: {path}')
            except (ConversionError, OSError) as exc:
                failure = failure or exc
                continue
            folders.setdefault(str(path.parent), []).append(path)
        for files in folders.values():
            try:
                _select_in_explorer(files[0].parent, files)
            except OSError as exc:
                failure = failure or exc
        if failure is not None:
            raise failure

    def notify(self, title, message):
        tray = self._tray
        if (tray is not None and tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable()
                and QSystemTrayIcon.supportsMessages()):
            tray.showMessage(title, message[:NOTIFICATION_TEXT_LIMIT])

    def add_tray(self, actions):
        starting = self._tray is None
        try:
            return self._configure_tray(actions)
        except RuntimeError:
            if not starting:
                raise
            log.warning('Could not initialize the Windows system tray', exc_info=True)
            self._remove_tray()
            return False

    def _configure_tray(self, actions):
        if self._tray is None:
            app = QApplication.instance()
            asset = Path(__file__).resolve().parents[1] / 'assets' / 'LocalShift.ico'
            icon = QIcon(str(asset)) if asset.is_file() else QIcon()
            if not icon.isNull():
                app.setWindowIcon(icon)
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return False
            if icon.isNull():
                icon = app.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
            if icon.isNull():
                log.warning('Qt could not provide a Windows tray icon')
                return False
            self._menu = QMenu()
            self._tray = QSystemTrayIcon(icon, app)
            self._tray.setToolTip('LocalShift')
            self._tray.setContextMenu(self._menu)

        self._menu.clear()
        for action in actions:
            item = QAction(action.title, self._menu)
            item.setEnabled(action.enabled)
            if action.checked is not None:
                item.setCheckable(True)
                item.setChecked(action.checked)
            # A callback can rebuild the menu or open a modal dialog.
            item.triggered.connect(lambda checked=False, callback=action.callback: QTimer.singleShot(0, callback))
            self._menu.addAction(item)
        self._tray.show()
        return True

    def stop(self):
        self.stop_watcher()
        self._remove_tray()

    def _remove_tray(self):
        tray, menu = self._tray, self._menu
        self._tray = self._menu = None
        if tray is not None:
            try:
                tray.hide()
                tray.setContextMenu(None)
            except RuntimeError:
                log.debug('Windows tray already unavailable during cleanup', exc_info=True)
            else:
                log.debug('Windows tray removed')
            tray.deleteLater()
        if menu is not None:
            menu.deleteLater()
