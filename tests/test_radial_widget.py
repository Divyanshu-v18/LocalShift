"""Qt contract tests; skipped only when PySide6 is not installed.

Synthetic Qt events exercise the real widget and worker, not Finder or the
native OS drag transport. Offscreen rendering needs no display server.
"""
import os
from pathlib import Path
import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6", reason="PySide6 is required for Qt widget integration tests")
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from localshift_py.core.formats import available_targets
from localshift_py.ui import geometry, theme
from localshift_py.ui.demo import DemoWindow
from localshift_py.ui.radial_menu import RadialMenu, painter_path

@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])

@pytest.fixture
def wheel(app):
    widget = RadialMenu(theme=theme.Theme(reduce_motion=True))
    yield widget
    widget.close()

@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "photo.png"
    with Image.new("RGB", (20, 20), "white") as image:
        image.save(path)
    return path


def mime_for(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def enter(mime, x=170, y=74):
    return QDragEnterEvent(QPoint(x,y), Qt.DropAction.CopyAction, mime,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)


def move(mime, x, y):
    return QDragMoveEvent(QPoint(x,y), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)


def drop(mime, x=170, y=74):
    return QDropEvent(QPointF(x,y), Qt.DropAction.CopyAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)

@pytest.mark.parametrize("count", range(1, 13))
def test_qt_path_matches_math_on_clear_points(app, count):
    paths = [painter_path(p) for p in geometry.petals(count)]
    for angle in range(0, 360, 3):
        for radius in (25, 70, 96, 120, 155):
            x, y = geometry.polar(radius, angle)
            hits = [i for i, path in enumerate(paths) if path.contains(QPointF(x,y))]
            expected = geometry.hit_test((x,y), count)
            # Qt approximates circular arcs internally. Ignore only subpixel
            # discrepancies right on a boundary; all clear points must agree.
            if hits != ([] if expected is None else [expected]):
                neighbors = [geometry.hit_test((x+dx,y+dy), count)
                             for dx,dy in ((-.15,0),(.15,0),(0,-.15),(0,.15))]
                assert len(set(neighbors+[expected])) > 1
                assert len(hits) <= 1


def test_entry_populates_and_selects_immediately(wheel, sample):
    mime = mime_for(sample)
    e = enter(mime)
    wheel.dragEnterEvent(e)
    assert e.isAccepted()
    assert wheel.formats == available_targets((sample,))
    assert wheel.hovered_format == wheel.formats[0]
    emitted = []
    wheel.conversion_requested.connect(lambda files,target: emitted.append((files,target)))
    # No dragMoveEvent needed before the drop.
    d = drop(mime)
    wheel.dropEvent(d)
    assert d.isAccepted()
    assert emitted == [((sample,), available_targets((sample,))[0])]
    wheel.dropEvent(drop(mime))
    assert len(emitted) == 1


def test_gap_hub_and_outside_reject(wheel, sample):
    mime = mime_for(sample)
    wheel.dragEnterEvent(enter(mime))
    count = len(wheel.formats)
    x,y = geometry.polar(96, 180/count)
    for x,y in ((170,170),(0,0),(round(170+x),round(170+y))):
        e = move(mime,x,y)
        wheel.dragMoveEvent(e)
        assert not e.isAccepted()
        assert wheel.hovered_format is None
    emitted = []
    wheel.conversion_requested.connect(lambda *args: emitted.append(args))
    d = drop(mime,170,170)
    wheel.dropEvent(d)
    assert not d.isAccepted()
    assert not emitted


def test_invalid_inputs_and_preview_not_authority(wheel, tmp_path):
    wheel.preview(("HEIC", "AVIF"))
    for source in (tmp_path, tmp_path/"missing.png", tmp_path/"file.txt"):
        if source.suffix == ".txt":
            source.write_text("text")
        mime = mime_for(source)
        e = enter(mime)
        wheel.dragEnterEvent(e)
        assert not e.isAccepted()
        d = drop(mime)
        wheel.dropEvent(d)
        assert not d.isAccepted()


def test_multiple_files_and_leave(wheel, sample, tmp_path):
    other = tmp_path / "other.jpg"
    with Image.new("RGB", (20,20), "white") as image:
        image.save(other)
    mime = mime_for(sample,other)
    wheel.dragEnterEvent(enter(mime))
    assert wheel.formats == available_targets((sample,other))
    assert "PNG" not in wheel.formats and "JPG" not in wheel.formats
    assert wheel._title == "2 files"
    wheel.dragLeaveEvent(QDragLeaveEvent())
    d = drop(mime)
    wheel.dropEvent(d)
    assert not d.isAccepted()


def test_reduce_motion_preview_and_render(app, wheel):
    wheel.preview(("PDF", "WEBP"), "very-long-filename-"*20+".png")
    assert wheel.get_opacity() == 1.0
    wheel.show()
    app.processEvents()
    assert not wheel.grab().isNull()
    wheel.dismiss()
    assert wheel.get_opacity() == 0.0


@pytest.mark.parametrize("corrupt", (False, True))
def test_demo_worker_runs_real_conversion(app, sample, corrupt):
    if corrupt:
        sample.write_bytes(b"not an image")
    window = DemoWindow(reduce_motion=True)
    try:
        mime = mime_for(sample)
        window.wheel.dragEnterEvent(enter(mime))
        target = window.wheel.formats[0]
        window.wheel.dropEvent(drop(mime))
        assert window._job is not None
        for _ in range(500):
            if window._job is None:
                break
            QTest.qWait(10)
        assert window._job is None, "Conversion did not finish within 5 seconds"
        output = sample.with_suffix("."+target.lower())
        if corrupt:
            assert "Errors:" in window.status.text()
            assert not output.exists()
        else:
            assert "Done: 1 output(s)" in window.status.text()
            assert output.is_file()
        assert not window.wheel._busy
    finally:
        # Do not destroy a live worker in case a slow test times out.
        window._pool.waitForDone()
        app.processEvents()
        window.close()
