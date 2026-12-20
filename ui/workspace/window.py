"""Standalone dark Swift-style workspace with persistent navigation."""
from pathlib import Path
import logging
from PySide6.QtCore import QPoint, Qt, QThreadPool, QSettings, QTimer
from ...preferences import settings_path
from ...storage_paths import create_user_directory, is_windows
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QScrollArea,QStackedWidget,QFrame
from .cards import GROUPS, ToolCard
from .tool_page import ToolPage, label, button
from .theme import WIDTH,HEIGHT,MIN_WIDTH,MIN_HEIGHT,STYLE,TEAL,SYSTEM_CONTRAST_STYLE

log = logging.getLogger(__name__)


class WorkspaceWindow(QWidget):
    def __init__(self,controller):
        super().__init__(None,Qt.WindowType.Window)
        self.controller=controller; self.pool=QThreadPool(self); self.pool.setMaxThreadCount(1)
        self.setObjectName('workspace'); self.setWindowTitle('LocalShift'); self.resize(WIDTH,HEIGHT); self.setMinimumSize(MIN_WIDTH,MIN_HEIGHT)
        self._system_contrast = False
        if is_windows():
            try:
                self._system_contrast = controller.adapter.accessibility().increase_contrast is True
            except Exception:
                log.warning('Windows accessibility preferences are unavailable', exc_info=True)
        self.setStyleSheet(SYSTEM_CONTRAST_STYLE if self._system_contrast else STYLE)
        self.pages={}; self.current=None
        self._tracking_screen = False
        self._ini_path = None
        self.geometry_settings = None
        self._restore_geometry()
        layout=QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(0)
        header=QHBoxLayout(); header.setContentsMargins(20,12,20,12); header.setSpacing(12)
        logo=label('⟳  LocalShift')
        accent = '' if self._system_contrast else f'color: {TEAL};'
        logo.setStyleSheet(f'{accent} font-size: 25px; font-weight: 700;'); header.addWidget(logo); header.addStretch()
        self.back=button('‹  Back',self.home); self.back.hide(); header.addWidget(self.back)
        self.settings=button('⚙  Settings',self.open_settings); header.addWidget(self.settings)
        show_quit = controller.adapter.workspace_quit_action is True
        quit_key = QKeySequence.StandardKey.Quit
        if show_quit:
            quit_key = QKeySequence('Ctrl+Q')
            quit_button = button('Quit LocalShift', controller.quit)
            quit_button.setToolTip(f'Quit LocalShift ({quit_key.toString(QKeySequence.SequenceFormat.NativeText)})')
            header.addWidget(quit_button)
        layout.addLayout(header)
        rule=QFrame(); rule.setFixedHeight(1)
        rule.setStyleSheet('background: palette(window-text);' if self._system_contrast else 'background: #414349;')
        layout.addWidget(rule)
        self.stack=QStackedWidget(); layout.addWidget(self.stack,1)
        home=QScrollArea(); home.setWidgetResizable(True); content=QWidget(); content.setObjectName('workspaceBody'); home.setWidget(content)
        body=QVBoxLayout(content); body.setContentsMargins(28,24,28,24); body.setSpacing(14)
        body.addWidget(label('What would you like to do?','heading')); body.addWidget(label('Choose a tool to get started.','muted'))
        grid=QGridLayout(); grid.setSpacing(14); body.addLayout(grid)
        for i,group in enumerate(GROUPS):
            card=ToolCard(group, system_contrast=self._system_contrast); card.clicked.connect(self.open_group); grid.addWidget(card,i//2,i%2)
        grid.setColumnStretch(0,1); grid.setColumnStretch(1,1); body.addStretch()
        self.stack.addWidget(home)
        self.quit_shortcut = QShortcut(quit_key, self)
        self.quit_shortcut.activated.connect(controller.quit)
        if show_quit:
            self.quit_shortcut.setAutoRepeat(False)

    def open_group(self,key):
        if self.current and self.current.busy: return
        if key not in self.pages:
            group=next(g for g in GROUPS if g[0]==key)
            page=ToolPage(group,self.controller,self.pool,system_contrast=self._system_contrast); page.busy_changed.connect(self.set_busy)
            self.pages[key]=page; self.stack.addWidget(page)
        self.current=self.pages[key]; self.current.refresh_settings(); self.stack.setCurrentWidget(self.current); self.back.show()

    def home(self):
        if self.current and self.current.busy: return
        self.current=None; self.stack.setCurrentIndex(0); self.back.hide()

    def set_busy(self,busy):
        self.back.setDisabled(busy); self.settings.setDisabled(busy)
        if not busy and self.controller.adapter.workspace_quit_action is True and self.controller._quitting:
            # Let the page finish presenting the result before resuming Quit.
            QTimer.singleShot(0, self.controller.quit)

    def open_settings(self):
        self.controller.edit_settings()
        if self.current: self.current.refresh_settings()

    def closeEvent(self,event):
        # Keep the job and its results alive if the workspace is closed during conversion.
        self.persist_geometry()
        if self.controller.workspace_only and not self.controller._quitting:
            event.ignore()
            self.showMinimized()
        else:
            event.accept()

    def showEvent(self, event):
        super().showEvent(event)
        if not is_windows():
            return
        window = self.windowHandle()
        if window is not None and not self._tracking_screen:
            window.screenChanged.connect(self._fit_to_display, Qt.ConnectionType.QueuedConnection)
            self._tracking_screen = True
        # The native frame margins may be unavailable until the window is shown.
        QTimer.singleShot(0, self._fit_to_display)

    def _fit_to_display(self):
        if not self.isVisible() or self.isMinimized() or self.isMaximized() or self.isFullScreen():
            return
        window = self.windowHandle()
        screen = window.screen() if window is not None else None
        if screen is None:
            return
        bounds = screen.availableGeometry()
        if bounds.isEmpty():
            return
        margins = window.frameMargins()
        # Qt reports both screen geometry and widget sizes in logical pixels.
        width = max(1, bounds.width() - margins.left() - margins.right())
        height = max(1, bounds.height() - margins.top() - margins.bottom())
        self.setMinimumSize(min(MIN_WIDTH, width), min(MIN_HEIGHT, height))
        self.resize(min(self.width(), width), min(self.height(), height))
        frame_width = self.width() + margins.left() + margins.right()
        frame_height = self.height() + margins.top() + margins.bottom()
        position = window.framePosition()
        x = max(bounds.left(), min(position.x(), bounds.right() - frame_width + 1))
        y = max(bounds.top(), min(position.y(), bounds.bottom() - frame_height + 1))
        if (x, y) != (position.x(), position.y()):
            window.setFramePosition(QPoint(x, y))

    def _restore_geometry(self):
        try:
            ini = Path(self.controller.preference_path or settings_path()).with_name('workspace-window.ini')
            self._ini_path = ini
            create_user_directory(ini.parent)
        except (OSError, RuntimeError):
            log.warning('Cannot prepare Workspace geometry storage', exc_info=True)
            return

        if not is_windows():
            try:
                ini.parent.chmod(0o700)
            except OSError:
                log.warning('Cannot restrict permissions on Workspace settings directory %s', ini.parent, exc_info=True)

        self.geometry_settings = QSettings(str(ini), QSettings.Format.IniFormat)
        saved = self.geometry_settings.value('geometry')
        status = self.geometry_settings.status()
        if status != QSettings.Status.NoError:
            log.warning('Cannot read Workspace geometry from %s: %s', ini, status.name)
            return
        if saved is not None:
            try:
                if self.restoreGeometry(saved):
                    return
            except (TypeError, ValueError):
                pass
            log.warning('Ignoring invalid saved Workspace geometry in %s', ini)

    def persist_geometry(self):
        ini = self._ini_path
        if ini is None:
            return
        try:
            create_user_directory(ini.parent)
        except OSError:
            log.warning('Cannot prepare Workspace geometry directory %s', ini.parent, exc_info=True)
            return

        # QSettings retains the first error it encounters. Use a new instance for each save.
        self.geometry_settings = QSettings(str(ini), QSettings.Format.IniFormat)
        self.geometry_settings.setValue('geometry', self.saveGeometry())
        self.geometry_settings.sync()
        status = self.geometry_settings.status()
        if status != QSettings.Status.NoError:
            log.warning('Cannot save Workspace geometry to %s: %s', ini, status.name)
            return

        if not is_windows():
            try:
                ini.parent.chmod(0o700)
                ini.chmod(0o600)
            except OSError:
                log.warning('Cannot restrict permissions on Workspace geometry file %s', ini, exc_info=True)

    def shutdown(self):
        self.persist_geometry(); self.pool.waitForDone(); self.hide()
