"""Standalone dark Swift-style workspace with persistent navigation."""
from pathlib import Path
import logging
from PySide6.QtCore import Qt, QThreadPool, QSettings
from ...preferences import settings_path
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QScrollArea,QStackedWidget,QFrame
from .cards import GROUPS, ToolCard
from .tool_page import ToolPage, label, button
from .theme import WIDTH,HEIGHT,MIN_WIDTH,MIN_HEIGHT,STYLE,TEAL


class WorkspaceWindow(QWidget):
    def __init__(self,controller):
        super().__init__(None,Qt.WindowType.Window)
        self.controller=controller; self.pool=QThreadPool(self); self.pool.setMaxThreadCount(1)
        self.setObjectName('workspace'); self.setWindowTitle('LocalShift'); self.resize(WIDTH,HEIGHT); self.setMinimumSize(MIN_WIDTH,MIN_HEIGHT)
        self.setStyleSheet(STYLE); self.pages={}; self.current=None
        ini=Path(controller.preference_path or settings_path()).with_name('workspace-window.ini')
        ini.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        try: ini.parent.chmod(0o700)
        except OSError: pass
        self._ini_path=ini
        self.geometry_settings=QSettings(str(ini),QSettings.Format.IniFormat)
        saved=self.geometry_settings.value('geometry')
        if saved is not None:
            try: self.restoreGeometry(saved)
            except (TypeError, ValueError): logging.getLogger(__name__).warning('Ignoring invalid saved workspace geometry')
        layout=QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(0)
        header=QHBoxLayout(); header.setContentsMargins(20,12,20,12); header.setSpacing(12)
        logo=label('⟳  LocalShift'); logo.setStyleSheet(f'color: {TEAL}; font-size: 25px; font-weight: 700;'); header.addWidget(logo); header.addStretch()
        self.back=button('‹  Back',self.home); self.back.hide(); header.addWidget(self.back)
        self.settings=button('⚙  Settings',self.open_settings); header.addWidget(self.settings); layout.addLayout(header)
        rule=QFrame(); rule.setFixedHeight(1); rule.setStyleSheet('background: #414349;'); layout.addWidget(rule)
        self.stack=QStackedWidget(); layout.addWidget(self.stack,1)
        home=QScrollArea(); home.setWidgetResizable(True); content=QWidget(); content.setObjectName('workspaceBody'); home.setWidget(content)
        body=QVBoxLayout(content); body.setContentsMargins(28,24,28,24); body.setSpacing(14)
        body.addWidget(label('What would you like to do?','heading')); body.addWidget(label('Choose a tool to get started.','muted'))
        grid=QGridLayout(); grid.setSpacing(14); body.addLayout(grid)
        for i,group in enumerate(GROUPS):
            card=ToolCard(group); card.clicked.connect(self.open_group); grid.addWidget(card,i//2,i%2)
        grid.setColumnStretch(0,1); grid.setColumnStretch(1,1); body.addStretch()
        self.stack.addWidget(home)
        self.quit_shortcut=QShortcut(QKeySequence.StandardKey.Quit,self); self.quit_shortcut.activated.connect(controller.quit)

    def open_group(self,key):
        if self.current and self.current.busy: return
        if key not in self.pages:
            group=next(g for g in GROUPS if g[0]==key)
            page=ToolPage(group,self.controller,self.pool); page.busy_changed.connect(self.set_busy)
            self.pages[key]=page; self.stack.addWidget(page)
        self.current=self.pages[key]; self.current.refresh_settings(); self.stack.setCurrentWidget(self.current); self.back.show()

    def home(self):
        if self.current and self.current.busy: return
        self.current=None; self.stack.setCurrentIndex(0); self.back.hide()

    def set_busy(self,busy):
        self.back.setDisabled(busy); self.settings.setDisabled(busy)

    def open_settings(self):
        self.controller.edit_settings()
        if self.current: self.current.refresh_settings()

    def closeEvent(self,event):
        # Keep the job and its results alive if the workspace is closed during conversion.
        self.persist_geometry(); event.accept()

    def persist_geometry(self):
        self.geometry_settings.setValue('geometry', self.saveGeometry())
        self.geometry_settings.sync()
        try:
            self._ini_path.parent.chmod(0o700)
            if self._ini_path.exists(): self._ini_path.chmod(0o600)
        except OSError: pass

    def shutdown(self):
        self.persist_geometry(); self.pool.waitForDone(); self.hide()
