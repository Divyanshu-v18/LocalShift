"""Workspace worker; no changes to the radial worker or session."""
import logging
from PySide6.QtCore import QObject, QRunnable, Signal, Slot
from ...core.workspace_jobs import run_jobs, JobResult
from ...core.errors import friendly_error

log = logging.getLogger(__name__)

class Signals(QObject):
    progress=Signal(int)
    finished=Signal(object)

class WorkspaceWorker(QRunnable):
    def __init__(self, paths, operation, settings, report, validate_local, *, options=None, recognize=None):
        super().__init__(); self.signals=Signals()
        self.paths,self.operation,self.settings,self.report=paths,operation,settings,report
        self.validate_local=validate_local; self.options=options or {}; self.recognize=recognize
    @Slot()
    def run(self):
        log.info('workspace operation=%s files=%d',self.operation,len(self.paths))
        try:
            result=run_jobs(self.paths,self.operation,self.settings,self.report,
                            validate_local=self.validate_local,progress=self.signals.progress.emit,options=self.options,recognize=self.recognize)
        except Exception as exc:
            result=(JobResult('Workspace',friendly_error(exc),success=False),)
        self.options.clear()  # Release password after job.
        # Never log report contents or embedded metadata.
        log.info('workspace done jobs=%d errors=%d',len(result),sum(not j.success for j in result))
        self.signals.finished.emit(result)
