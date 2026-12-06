"""Debounced previews with cached decoding and stale result suppression."""
from PySide6.QtCore import QObject,Signal,QRunnable,QTimer,Qt,Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QSizePolicy
from ...core.preview import PreviewCache
from ...core.errors import friendly_error

PREVIEW_OPS={'split','pdf_redact','image_redact'}

class PreviewSignals(QObject):
    finished=Signal(int,object,str)

class PreviewTask(QRunnable):
    def __init__(self,serial,cache,path,op,options,settings,validate):
        super().__init__(); self.serial=serial; self.cache=cache; self.path=path; self.op=op; self.options=options; self.settings=settings; self.validate=validate; self.signals=PreviewSignals()
    @Slot()
    def run(self):
        try:
            self.validate(self.path); result=self.cache.render(self.path,self.op,self.options,self.settings)
            self.signals.finished.emit(self.serial,result,'')
        except Exception as exc: self.signals.finished.emit(self.serial,None,friendly_error(exc))

class LivePreview(QWidget):
    def __init__(self,page,pool):
        super().__init__(); self.page=page; self.pool=pool; self.cache=PreviewCache(); self.serial=0; self.active=None
        layout=QVBoxLayout(self); self.status=QLabel('Choose a file to preview.'); self.status.setWordWrap(True); layout.addWidget(self.status)
        row=QHBoxLayout(); layout.addLayout(row); self.images=[]
        for title in ('Before','After'):
            col=QVBoxLayout(); col.addWidget(QLabel(title)); label=QLabel(); label.setAlignment(Qt.AlignmentFlag.AlignCenter); label.setMinimumHeight(180); label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred); col.addWidget(label); row.addLayout(col,1); self.images.append(label)
        self.timer=QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(140); self.timer.timeout.connect(self.start)
        self.hide()
    def request(self):
        self.serial+=1
        valid=self.page.operation in PREVIEW_OPS
        self.setVisible(valid)
        self.timer.stop()
        if not valid or not self.page.paths:
            self.status.setText('Choose a file to preview.'); [label.clear() for label in self.images]; return
        self.status.setText('Updating preview…'); self.timer.start()
    def start(self):
        if self.active is not None or self.page.busy or not self.page.paths or self.page.operation not in PREVIEW_OPS: return
        self.active=PreviewTask(self.serial,self.cache,self.page.paths[0],self.page.operation,self.page.advanced.values(),self.page.job_settings(),self.page.controller.adapter.validate_mounted_workspace_path)
        self.active.signals.finished.connect(self.finished,Qt.ConnectionType.QueuedConnection); self.pool.start(self.active)
    @Slot(int,object,str)
    def finished(self,serial,result,error):
        self.active=None
        if serial!=self.serial:
            if not self.timer.isActive(): self.start()
            return
        if error:
            self.status.setText(error); [label.clear() for label in self.images]; return
        self.status.setText('Preview of first file — inspect actual saved output.');
        pixmaps=[]
        for data in result:
            image=QPixmap(); image.loadFromData(data); pixmaps.append(image)
        # Common display scale: a reduced image should look smaller than its original.
        available=min(320,max(80,(self.width()-30)//2))
        scale=min(available/max(1,*(im.width() for im in pixmaps)),240/max(1,*(im.height() for im in pixmaps)))
        for label,image in zip(self.images,pixmaps):
            label.setPixmap(image.scaled(max(1,round(image.width()*scale)),max(1,round(image.height()*scale)),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
