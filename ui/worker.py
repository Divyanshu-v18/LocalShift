"""Sequential per-file conversions inside a Qt thread-pool job."""
from dataclasses import dataclass
import logging
from pathlib import Path
from PySide6.QtCore import QObject, QRunnable, Signal, Slot
from ..core.converter import convert
from ..core.settings import Settings
from ..core.errors import ConversionError

log = logging.getLogger(__name__)

@dataclass(frozen=True, slots=True)
class BatchResult:
    outputs: tuple[Path, ...]
    errors: tuple[str, ...]
    session_id: str | None = None

class WorkerSignals(QObject):
    finished = Signal(object)

class ConversionWorker(QRunnable):
    def __init__(self, paths: tuple[Path, ...], target: str, settings: Settings, *, session_id=None):
        super().__init__()
        self.paths, self.target, self.settings = paths, target, settings
        self.signals = WorkerSignals()
        self.session_id = session_id

    @Slot()
    def run(self):
        outputs, errors = [], []
        log.info("converting target=%s files=%d", self.target, len(self.paths))
        for path in self.paths:
            try:
                outputs.extend(convert(path, self.target, settings=self.settings))
            except ConversionError as exc:
                errors.append(f"{path.name}: {exc}")
                log.error("error file=%s: %s", path.name, exc)
            except Exception as exc:
                errors.append(f"{path.name}: {type(exc).__name__}: {exc}")
                log.exception("error unexpected conversion failure")
        log.info("done outputs=%d errors=%d", len(outputs), len(errors))
        self.signals.finished.emit(BatchResult(tuple(outputs), tuple(errors), self.session_id))
