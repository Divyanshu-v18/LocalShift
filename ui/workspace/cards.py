"""Six source-matched tool cards with custom local vector icons."""
from PySide6.QtCore import Qt, Signal, QSize, QRectF
from PySide6.QtGui import QPainter, QPen, QColor, QPainterPath, QPalette
from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel, QWidget

GROUPS = (
 ('convert','Convert images','Change photos to JPG, PNG or another image format.','#65aaff',6),
 ('pdf','Convert PDF','Turn photos into PDFs, or save PDF pages as pictures.','#f2a451',6),
 ('compress','Reduce file size','Make images or PDF files smaller.','#45c9c2',7),
 ('organize','Organize PDF','Combine, split and arrange PDF pages.','#65aaff',8),
 ('protect','Protect files','Add passwords, hide sensitive details or remove metadata.','#63d39b',8),
 ('info','File information','See file details and hidden metadata.','#45c9c2',6),
)

class ToolIcon(QWidget):
    def __init__(self, kind, color, parent=None):
        super().__init__(parent); self.kind=kind; self.color=color; self.setFixedSize(34,34)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width()/32,self.height()/32)
        color = self.palette().color(QPalette.ColorRole.WindowText) if self.color is None else QColor(self.color)
        p.setPen(QPen(color,2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        k=self.kind
        if k in ('convert','pdf','organize'):
            p.drawRoundedRect(QRectF(9,3,19,21),3,3); p.drawRoundedRect(QRectF(3,9,19,20),3,3)
            if k=='convert':
                p.drawEllipse(QRectF(7,12,4,4)); path=QPainterPath(); path.moveTo(5,25); path.lineTo(12,18); path.lineTo(20,25); p.drawPath(path)
            else:
                for y in (15,20,25): p.drawLine(8,y,17,y)
        elif k=='compress':
            p.drawLine(4,4,14,14); p.drawLine(7,14,14,14); p.drawLine(14,7,14,14)
            p.drawLine(28,28,18,18); p.drawLine(18,25,18,18); p.drawLine(25,18,18,18)
        elif k=='protect':
            path=QPainterPath(); path.moveTo(16,3); path.lineTo(28,8); path.lineTo(26,20); path.quadTo(23,26,16,29); path.quadTo(9,26,6,20); path.lineTo(4,8); path.closeSubpath(); p.drawPath(path)
            p.drawRoundedRect(QRectF(11,14,10,8),2,2); p.drawArc(QRectF(13,8,6,12),0,180*16)
        else:
            p.drawEllipse(QRectF(3,3,26,26)); p.drawPoint(16,10); p.drawLine(16,15,16,23)
        p.end()

class ToolCard(QFrame):
    clicked=Signal(str)
    def __init__(self, data, parent=None, *, system_contrast=False):
        super().__init__(parent)
        self.key,title,description,color,stage=data
        self.setProperty('card',True); self.setMinimumHeight(125)
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(title); self.setAccessibleDescription(description)
        layout=QVBoxLayout(self); layout.setContentsMargins(18,14,18,14); layout.setSpacing(7)
        layout.addWidget(ToolIcon(self.key,None if system_contrast else color))
        label=QLabel(title); label.setProperty('section',True); layout.addWidget(label)
        desc=QLabel(description); desc.setWordWrap(True); desc.setProperty('muted',True); layout.addWidget(desc)
        layout.addStretch()
        for child in self.findChildren(QLabel): child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()): self.clicked.emit(self.key)
        else: super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space): self.clicked.emit(self.key)
        else: super().keyPressEvent(event)
