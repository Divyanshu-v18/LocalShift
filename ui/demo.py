"""Run from the project root: python -m localshift_py.ui.demo."""
import argparse
import logging
import sys
from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtGui import QColor, QFont, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from ..core.formats import capabilities
from ..core.settings import Settings
from . import theme as t
from .radial_menu import RadialMenu
from .worker import ConversionWorker

log = logging.getLogger(__name__)
PREVIEW_FORMATS = ("PDF", "WEBP", "HEIC", "TIFF", "AVIF", "BMP", "JPG", "PNG", "GIF", "JPEG", "HEIF", "SVG")
LONG_FILENAME = "A-very-long-filename-for-testing-center-hub-text-elision-and-readability.png"

class DemoWindow(QWidget):
    def __init__(self, *, reduce_motion=False):
        super().__init__()
        self.setWindowTitle("LocalShift — Stage 3 radial demo")
        self.setMinimumSize(*t.DEMO_SIZE)
        self.resize(*t.DEMO_SIZE)
        self._dark = False
        self._count = 5
        self._long = False
        self._job = None
        self._settings = Settings()
        self._pool = QThreadPool.globalInstance()
        self._shortcuts = []
        self._set_palette()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*([t.DEMO_MARGIN]*4))
        layout.setSpacing(t.DEMO_SPACING)
        help_text = QLabel("Drag real files onto the wheel; drop on a petal to convert.\n"
                           "1 / 2 / 5 / 9: preview count · L: long filename · B: light/dark background\n"
                           "R: Reduce Motion · A: replay appear · D: dismiss/reappear", self)
        help_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        help_text.setWordWrap(True)
        font = QFont()
        font.setPixelSize(t.DEMO_HELP_FONT_PX)
        help_text.setFont(font)
        layout.addWidget(help_text)
        layout.addStretch()
        self.wheel = RadialMenu(self, theme=t.Theme(reduce_motion=reduce_motion))
        layout.addWidget(self.wheel, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        self.status = QLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setFont(font)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(t.DEMO_STATUS_HEIGHT)
        layout.addWidget(self.status)
        self.wheel.status_changed.connect(self._status)
        self.wheel.conversion_requested.connect(self._convert)
        self.wheel.dismissed.connect(self._restore_preview)
        for count in (1, 2, 5, 9):
            self._shortcut(str(count), lambda count=count: self._select(count))
        self._shortcut("L", self._toggle_long)
        self._shortcut("B", self._toggle_background)
        self._shortcut("R", self._toggle_motion)
        self._shortcut("A", self._replay)
        self._shortcut("D", self.wheel.dismiss)
        self._restore_preview()
        self._status("Ready. Preview labels are illustrative; real drags use available codecs.")

    def _shortcut(self, key, callback):
        shortcut = QShortcut(QKeySequence(key), self)
        shortcut.activated.connect(callback)
        self._shortcuts.append(shortcut)

    def _set_palette(self):
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(*(t.DEMO_DARK_BG if self._dark else t.DEMO_BG)))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(*(t.DEMO_DARK_TEXT if self._dark else t.DEMO_LIGHT_TEXT)))
        self.setPalette(palette)
        self.setAutoFillBackground(True)

    def _status(self, text):
        self.status.setText(text)
        self.status.setToolTip(text)

    def _restore_preview(self):
        self.wheel.preview(PREVIEW_FORMATS[:self._count], LONG_FILENAME if self._long else "photo.png", "PNG image")

    def _select(self, count):
        self._count = count
        self._restore_preview()
        log.debug("preview petals=%d", count)

    def _toggle_long(self):
        self._long = not self._long
        self._restore_preview()

    def _toggle_background(self):
        self._dark = not self._dark
        self._set_palette()

    def _toggle_motion(self):
        self.wheel.set_reduce_motion(not self.wheel.theme.reduce_motion)
        self._status(f"Reduce Motion: {'on' if self.wheel.theme.reduce_motion else 'off'}")

    def _replay(self):
        self.wheel.replay_appearance()

    @Slot(object, str)
    def _convert(self, files, target):
        if self._job is not None:
            log.error("duplicate conversion request rejected")
            return
        self._status(f"Converting {len(files)} file(s) to {target}…")
        self._job = ConversionWorker(files, target, self._settings)
        self._job.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        self._pool.start(self._job)

    @Slot(object)
    def _finished(self, result):
        self._job = None
        self.wheel.set_busy(False)
        names = ", ".join(p.name for p in result.outputs)
        summary = f"Done: {len(result.outputs)} output(s). {names}" if result.outputs else "No outputs created."
        if result.errors:
            summary += "\nErrors: " + "; ".join(result.errors)
        self._status(summary)

    def closeEvent(self, event):
        if self._job is not None:
            self._status("Conversion is still running. Close after it finishes.")
            event.ignore()
        else:
            event.accept()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reduce-motion", action="store_true", help="Disable wheel animations.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app = QApplication([sys.argv[0]])
    app.setApplicationName("LocalShift Stage 3")
    # Run codec probes once before accepting any drag, rather than on hover.
    caps = capabilities()
    log.info("available encoders=%s", ",".join(k for k, v in caps.items() if v.can_write))
    window = DemoWindow(reduce_motion=args.reduce_motion)
    window.show()
    log.info("idle; demo ready")
    return app.exec()

if __name__ == "__main__":
    raise SystemExit(main())
