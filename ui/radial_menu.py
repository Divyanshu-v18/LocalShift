"""Portable, non-native Qt radial drop target and preview widget."""
from __future__ import annotations
import logging
from dataclasses import replace
from math import degrees, hypot
from pathlib import Path
from PySide6.QtCore import (QObject, Property, QEasingCurve, QPointF, QPropertyAnimation,
                            QRectF, QSize, Qt, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import QWidget
from . import geometry as geo
from . import theme as t
from ..core.errors import ConversionError
from ..file_selection import describe_files

log = logging.getLogger(__name__)


def painter_path(petal: geo.Petal) -> QPainterPath:
    """Convert clockwise, y-down math arcs to Qt's counterclockwise degrees."""
    path = QPainterPath()
    if not petal.polygon:  # A full annulus: two closed contours, no seam.
        path.setFillRule(Qt.FillRule.OddEvenFill)
        for arc in petal.arcs:
            x, y = arc.center
            r = arc.radius
            path.addEllipse(QRectF(x-r, y-r, 2*r, 2*r))
        return path
    for i, arc in enumerate(petal.arcs):
        x, y = arc.center
        r = arc.radius
        if r == 0:
            path.lineTo(x, y)
            continue
        bounds = QRectF(x-r, y-r, 2*r, 2*r)
        start = -degrees(arc.start)
        if i == 0:
            path.arcMoveTo(bounds, start)
        path.arcTo(bounds, start, -degrees(arc.end-arc.start))
    path.closeSubpath()
    return path


def _color(a):
    return QColor(*a)


def _mix(a, b, fraction):
    return QColor(*(round(x+(y-x)*fraction) for x, y in zip(a, b)))


def _font(size, bold=False):
    font = QFont(t.FONT_FAMILY) if t.FONT_FAMILY else QFont()
    font.setPixelSize(size)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    return font


class _PetalAnimation(QObject):
    """Invisible property holder; one animation per petal for smooth reversal."""
    def __init__(self, owner):
        super().__init__(owner)
        self._value = 0.0
        self.owner = owner
        self.animation = QPropertyAnimation(self, b"progress", self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def get_progress(self):
        return self._value

    def set_progress(self, value):
        self._value = float(value)
        self.owner.update()

    progress = Property(float, get_progress, set_progress)

    def animate(self, value):
        self.animation.stop()
        if self.owner.theme.reduce_motion:
            self.set_progress(value)
            return
        self.animation.setDuration(t.HOVER_MS)
        self.animation.setStartValue(self._value)
        self.animation.setEndValue(value)
        self.animation.start()


class RadialMenu(QWidget):
    conversion_requested = Signal(object, str)
    status_changed = Signal(str)
    dismissed = Signal()
    drag_cancelled = Signal()
    opacity_changed = Signal(float)

    def __init__(self, parent=None, *, theme=None, require_candidate=False):
        super().__init__(parent)
        self.theme = theme or t.Theme()
        self.setFixedSize(t.WINDOW_SIZE, t.WINDOW_SIZE)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if parent is None:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                                Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._formats = ()
        self._paths = ()
        self._files = ()
        self._candidate_files = None
        self._require_candidate = require_candidate
        self._title, self._subtitle = "Drop files", "Local only"
        self._hover = None
        self._active = False
        self._busy = False
        self._opacity = 0.0
        self._dismissing = False
        self._animation = QPropertyAnimation(self, b"artworkOpacity", self)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(self._fade_finished)
        self._petal_animations = [_PetalAnimation(self) for _ in range(t.MAX_PETALS)]

    def sizeHint(self):
        return QSize(t.WINDOW_SIZE, t.WINDOW_SIZE)

    @property
    def formats(self):
        return self._formats

    @property
    def hovered_format(self):
        return self._formats[self._hover] if self._hover is not None else None

    def get_opacity(self):
        return self._opacity

    def set_opacity(self, value):
        self._opacity = float(value)
        self.opacity_changed.emit(self._opacity)
        self.update()

    artworkOpacity = Property(float, get_opacity, set_opacity)

    def _fade(self, value, duration):
        self._animation.stop()
        if self.theme.reduce_motion:
            self.set_opacity(value)
            self._fade_finished()
            return
        self._animation.setDuration(duration)
        self._animation.setStartValue(self._opacity)
        self._animation.setEndValue(value)
        self._animation.start()

    def appear(self):
        self._dismissing = False
        self._fade(1.0, t.APPEAR_MS)

    def dismiss(self):
        if self._active or self._dismissing:
            return
        self._dismissing = True
        self._fade(0.0, t.DISMISS_MS)

    def _fade_finished(self):
        if self._dismissing and self._opacity <= 0:
            self._dismissing = False
            self.dismissed.emit()

    def set_reduce_motion(self, enabled):
        self.theme = replace(self.theme, reduce_motion=enabled)
        if enabled:
            for i, anim in enumerate(self._petal_animations):
                anim.animate(float(i == self._hover))
            if self._dismissing:
                self._fade(0.0, t.DISMISS_MS)
            else:
                self.appear()

    def replay_appearance(self):
        if not self._active:
            self.set_opacity(0.0)
            self.appear()

    def set_busy(self, busy):
        self._busy = busy

    def _set_content(self, formats, title, subtitle):
        self._set_hover(None)
        for anim in self._petal_animations:
            anim.animation.stop()
            anim.set_progress(0.0)
        self._formats = tuple(formats)
        self._paths = tuple(painter_path(p) for p in geo.petals(len(formats))) if formats else ()
        self._title, self._subtitle = title, subtitle
        self.update()

    def preview(self, formats, filename="photo.png", subtitle="PNG image"):
        """Visual-only preview. A real drop always recomputes format choices."""
        if self._active:
            return
        self._set_content(formats, filename, subtitle)
        self.appear()

    def prepare_candidate(self, files, formats, title, subtitle):
        """Paint a candidate before showing; only Qt entry can arm a drop."""
        self._animation.stop()
        self._dismissing = False
        self._active, self._files = False, ()
        self._candidate_files = tuple(files)
        self._set_content(formats, title, subtitle)
        self.set_opacity(0.0)

    def cancel_drag(self):
        self._active, self._files = False, ()
        self._candidate_files = None
        self._set_hover(None)
        if self._opacity > 0 or not self._dismissing:
            self.dismiss()

    def _set_hover(self, index):
        if index == self._hover:
            return
        old, self._hover = self._hover, index
        if old is not None:
            self._petal_animations[old].animate(0.0)
        if index is not None:
            self._petal_animations[index].animate(1.0)
        log.debug("hover petal=%s", self.hovered_format or "none")

    def _index_at(self, pos):
        p = QPointF(pos.x()-self.width()/2, pos.y()-self.height()/2)
        if not t.INNER_RADIUS <= hypot(p.x(), p.y()) <= t.OUTER_RADIUS:
            return None
        # Stable, unanimated paths: hover animation never moves the drop target.
        for i, path in enumerate(self._paths):
            if path.contains(p):
                return i
        return None

    def mouseMoveEvent(self, event):
        if not self._active and not self._busy and not self._dismissing:
            self._set_hover(self._index_at(event.position()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if not self._active:
            self._set_hover(None)
        super().leaveEvent(event)

    @staticmethod
    def _local_paths(event):
        mime = event.mimeData()
        if not mime.hasUrls():
            return ()
        urls = mime.urls()
        if not urls or any(not u.isLocalFile() or not u.toLocalFile() for u in urls):
            return ()
        return tuple(Path(u.toLocalFile()) for u in urls)

    @staticmethod
    def _copy(event):
        if event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            return True
        event.ignore()
        return False

    def _reject(self, event, message):
        log.debug("drag rejected: %s", message)
        self.status_changed.emit(message)
        event.ignore()

    def dragEnterEvent(self, event):
        log.debug("drag enter")
        if self._busy:
            self._reject(event, "Conversion running. Try again when it finishes.")
            return
        files = self._local_paths(event)
        if not files:
            self._reject(event, "Drag local files, not links or text.")
            return
        if self._require_candidate and self._candidate_files is None:
            self._reject(event, "No active drag session.")
            return
        if self._candidate_files is not None and sorted(files) != sorted(self._candidate_files):
            self._reject(event, "Drag payload changed; start a new drag.")
            return
        try:
            formats, title, kind = describe_files(files)
        except (OSError, ValueError, ConversionError) as exc:
            self._reject(event, str(exc))
            return
        if not self._copy(event):
            self._reject(event, "Source does not permit a copy drop.")
            return
        self._active, self._files = True, files
        self._set_content(formats, title, kind)
        self.appear()
        log.debug("wheel shown formats=%s", ",".join(formats))
        self._set_hover(self._index_at(event.position()))
        self.status_changed.emit("Choose a format petal to convert.")
        # Accept entry even on the hub, so subsequent movement is delivered.

    def dragMoveEvent(self, event):
        if not self._active or self._busy:
            event.ignore()
            return
        self._set_hover(self._index_at(event.position()))
        if self._hover is None:
            event.ignore()
        else:
            self._copy(event)

    def _end_drag(self):
        self._active, self._files = False, ()
        self._candidate_files = None
        self._set_hover(None)
        self.dismiss()

    def dragLeaveEvent(self, event):
        log.debug("drag leave; dismissing")
        if self._active:
            self.status_changed.emit("Drag left the wheel. No conversion started.")
            self._end_drag()
            self.drag_cancelled.emit()
        event.accept()

    def dropEvent(self, event):
        log.debug("drop received")
        if not self._active or self._busy:
            event.ignore()
            return
        files = self._local_paths(event)
        index = self._index_at(event.position())
        target = self._formats[index] if index is not None else None
        if sorted(files) != sorted(self._files) or target is None or not self._copy(event):
            self._reject(event, "Drop cancelled: choose a valid format petal.")
            self._end_drag()
            self.drag_cancelled.emit()
            return
        self._busy = True  # Guard before emitting; duplicate events cannot submit.
        log.info("dropped target=%s files=%d", target, len(files))
        self._end_drag()
        self.conversion_requested.emit(files, target)

    def _text(self, painter, bounds, text, font, color):
        painter.setFont(font)
        # Deliberately elide rather than clip or let long filenames cross petals.
        text = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideMiddle, int(bounds.width()))
        painter.setPen(_color(t.TEXT_SHADOW))
        painter.drawText(bounds.translated(0, t.TEXT_SHADOW_OFFSET), Qt.AlignmentFlag.AlignCenter, text)
        painter.setPen(_color(color))
        painter.drawText(bounds, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.translate(self.width()/2, self.height()/2)
        painter.setOpacity(self._opacity)
        shapes = geo.petals(len(self._formats)) if self._formats else ()
        # Draw hovered petal last; the fixed base geometry remains authoritative.
        order = sorted(range(len(shapes)), key=lambda i: i == self._hover)
        for i in order:
            self._paint_petal(painter, shapes[i], self._paths[i], self._formats[i])
        self._paint_hub(painter)
        painter.end()

    def _shadow(self, painter, path):
        painter.save()
        painter.translate(0, t.SHADOW_OFFSET)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for layer in range(t.SHADOW_LAYERS, 0, -1):
            painter.setPen(QPen(QColor(*t.SHADOW_RGB, t.SHADOW_ALPHA), layer*t.SHADOW_STEP*2))
            painter.drawPath(path)
        painter.restore()

    def _paint_petal(self, painter, shape, path, label):
        progress = self._petal_animations[shape.index].get_progress()
        x, y = geo.polar((t.INNER_RADIUS+t.OUTER_RADIUS)/2, shape.middle)
        painter.save()
        painter.translate(x, y)
        scale = 1+(t.HOVER_SCALE-1)*progress
        painter.scale(scale, scale)
        painter.translate(-x, -y)
        self._shadow(painter, path)
        gradient = QLinearGradient(0, -t.OUTER_RADIUS, 0, t.OUTER_RADIUS)
        gradient.setColorAt(0, self._accessible_color(_mix(t.PETAL_TOP, t.HOVER_TOP, progress)))
        gradient.setColorAt(1, self._accessible_color(_mix(t.PETAL_BOTTOM, t.HOVER_BOTTOM, progress)))
        painter.setBrush(QBrush(gradient))
        painter.setPen(self._edge_pen(_mix(t.EDGE, t.HOVER_EDGE, progress)))
        painter.drawPath(path)
        font = _font(t.LABEL_FONT_PX, True)
        metrics = QFontMetrics(font)
        width, height = metrics.horizontalAdvance(label)+t.LABEL_PADDING, metrics.height()+t.LABEL_PADDING
        self._text(painter, QRectF(x-width/2, y-height/2, width, height), label, font, t.TEXT)
        painter.restore()

    def _accessible_color(self, color):
        if self.theme.reduce_transparency or self.theme.increase_contrast:
            color.setAlpha(255)
        return color

    def _edge_pen(self, color):
        if self.theme.increase_contrast:
            return QPen(_color(t.CONTRAST_EDGE), t.CONTRAST_EDGE_WIDTH)
        return QPen(color, t.EDGE_WIDTH)

    def _paint_hub(self, painter):
        r = t.HUB_RADIUS
        path = QPainterPath()
        path.addEllipse(QRectF(-r, -r, 2*r, 2*r))
        self._shadow(painter, path)
        gradient = QLinearGradient(0, -r, 0, r)
        gradient.setColorAt(0, self._accessible_color(_color(t.HUB_TOP)))
        gradient.setColorAt(1, self._accessible_color(_color(t.HUB_BOTTOM)))
        painter.setBrush(QBrush(gradient))
        painter.setPen(self._edge_pen(_color(t.EDGE)))
        painter.drawPath(path)
        w = t.HUB_TEXT_WIDTH
        self._text(painter, QRectF(-w/2, t.HUB_TITLE_Y, w, t.HUB_LINE_HEIGHT),
                   self._title, _font(t.HUB_FONT_PX, True), t.TEXT)
        self._text(painter, QRectF(-w/2, t.HUB_SUBTITLE_Y, w, t.HUB_LINE_HEIGHT),
                   self._subtitle, _font(t.HUB_SECONDARY_PX), t.SECONDARY_TEXT)
