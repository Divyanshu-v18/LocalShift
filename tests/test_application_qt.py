"""Qt controller integration against a mock native adapter, not real macOS."""
import os
from pathlib import Path
from unittest.mock import Mock
import pytest
from PIL import Image
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6', reason='PySide6 required for controller integration tests')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QMimeData, QUrl, Qt, QPoint, QPointF
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QDragLeaveEvent
from PySide6.QtTest import QTest
from localshift_py.application import Application
from localshift_py.drag_session import State
from localshift_py.platform.base import Accessibility
from localshift_py.preferences import Preferences
from localshift_py.ui.worker import BatchResult
from localshift_py.core.formats import available_targets


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def controller(app,tmp_path):
    adapter=Mock(); adapter.accessibility.return_value=Accessibility(True,True,True)
    adapter.start_drag_watcher.return_value=True
    adapter.current_modifier_flags.return_value=frozenset({'shift'})
    adapter.drag_button_held.return_value=True
    c=Application(app,adapter,prefs=Preferences(reduce_motion_override=True), preference_path=tmp_path/'settings.json')
    c.start()
    yield c
    c.shutdown()
    c.deleteLater()
    app.processEvents()


@pytest.fixture
def source(tmp_path):
    p=tmp_path/'image.png'
    with Image.new('RGB',(20,20),'white') as im: im.save(p)
    return p


def events(source):
    mime=QMimeData(); mime.setUrls([QUrl.fromLocalFile(str(source))])
    enter=QDragEnterEvent(QPoint(170,74), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    drop=QDropEvent(QPointF(170,74), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    return mime,enter,drop


def test_candidate_prepopulates_without_authorizing_drop(controller,source):
    c=controller; c._candidate(1,(source,))
    assert c.wheel.formats==available_targets((source,))
    assert c.session.state is State.WHEEL_SHOWN
    mime,enter,drop=events(source)
    c.wheel.dropEvent(drop)
    assert not drop.isAccepted() and c.job is None
    c._release(1); c._release_expired()
    assert c.session.state is State.IDLE and not c.wheel.isVisible()
    c._candidate(1,(source,))
    assert c.session.state is State.IDLE


def test_drop_after_mouse_up_and_duplicate_guard(controller,source):
    c=controller; c._candidate(1,(source,)); sid=c.session.current.id
    mime,enter,drop=events(source); c.wheel.dragEnterEvent(enter)
    assert enter.isAccepted()
    c._release(1); c.wheel.dropEvent(drop)
    assert drop.isAccepted() and c.session.state is State.CONVERTING
    c._finished(BatchResult((),(), 'stale-session'))
    assert c.session.state is State.CONVERTING
    _,_,duplicate=events(source); c.wheel.dropEvent(duplicate)
    assert not duplicate.isAccepted()
    for _ in range(500):
        if c.job is None: break
        QTest.qWait(10)
    assert c.job is None and c.session.state is State.IDLE
    c.adapter.notify.assert_called_once()
    assert source.with_suffix('.'+available_targets((source,))[0].lower()).exists()
    assert c.session.current is None
    c._candidate(1,(source,)); assert c.session.state is State.IDLE


def test_cancel_leave_and_preference_change(controller,source):
    c=controller; c._candidate(1,(source,)); mime,enter,drop=events(source)
    c.wheel.dragEnterEvent(enter); c.wheel.dragLeaveEvent(QDragLeaveEvent())
    assert c.session.state is State.IDLE and not c.wheel.isVisible()
    c._candidate(2,(source,)); c.toggle()
    assert c.session.state is State.IDLE and not c.prefs.wheel_enabled
    assert Preferences.load(c.preference_path)==c.prefs
    c.adapter.stop_watcher.assert_called()


def test_mismatched_payload_never_arms_drop(controller,source,tmp_path):
    c=controller; c._candidate(1,(source,))
    other=tmp_path/'other.png'; other.write_bytes(source.read_bytes())
    mime,enter,drop=events(other); c.wheel.dragEnterEvent(enter); c.wheel.dropEvent(drop)
    assert not enter.isAccepted() and not drop.isAccepted() and c.job is None
    c._cancel(); assert c.session.state is State.IDLE


def test_trigger_ignored_drag_has_no_ui_or_job_side_effects(controller,source):
    c=controller
    c.adapter.current_modifier_flags.return_value=frozenset()
    c.adapter.reset_mock()
    c._candidate(1,(source,))
    assert c.session.state is State.IDLE and c.session.current is None
    assert c._trigger_timer.isActive() and not c.wheel.isVisible()
    assert c.job is None
    c.adapter.prepare_window.assert_not_called()
    c.adapter.activate_workspace.assert_not_called()
    c.adapter.notify.assert_not_called()
    c.adapter.add_tray.assert_not_called()
    c._release(1)
    c.adapter.current_modifier_flags.return_value=frozenset({'shift'})
    QTest.qWait(100)
    c._candidate(1,(source,)) # a stale observation cannot resurrect this press
    assert c.session.state is State.IDLE and c.job is None and not c.wheel.isVisible()
    assert not c._trigger_timer.isActive()
    assert sorted(source.parent.glob('*')) == [source]


def test_trigger_late_shift_then_release_key_and_drop(controller,source):
    c=controller
    c.adapter.current_modifier_flags.return_value=frozenset()
    c._candidate(1,(source,))
    QTest.qWait(300)
    assert c.session.state is State.IDLE and not c.wheel.isVisible()
    c.adapter.current_modifier_flags.return_value=frozenset({'shift'})
    for _ in range(50):
        if c.wheel.isVisible(): break
        QTest.qWait(10)
    assert c.session.state is State.WHEEL_SHOWN and c.wheel.isVisible()
    assert not c._trigger_timer.isActive()
    c.adapter.current_modifier_flags.return_value=frozenset()
    QTest.qWait(100)
    assert c.session.state is State.WHEEL_SHOWN and c.wheel.isVisible()
    mime,enter,drop=events(source); c.wheel.dragEnterEvent(enter)
    assert enter.isAccepted()
    c._release(1); c.wheel.dropEvent(drop)
    assert drop.isAccepted() and c.session.state is State.CONVERTING
    for _ in range(500):
        if c.job is None: break
        QTest.qWait(10)
    assert c.job is None and c.session.state is State.IDLE
    assert source.with_suffix('.'+available_targets((source,))[0].lower()).exists()


@pytest.mark.parametrize('mode,flags,shows',[
    ('shift',{'shift'},True),('shift',{'option'},False),
    ('option',{'shift'},False),('option',{'option'},True),
    ('always',set(),True),
])
def test_trigger_modes(controller,source,mode,flags,shows):
    c=controller; c.prefs=c.prefs.updated(wheel_trigger=mode)
    c.adapter.current_modifier_flags.return_value=frozenset(flags)
    c._candidate(1,(source,))
    assert c.wheel.isVisible() == shows
    assert c.session.state is (State.WHEEL_SHOWN if shows else State.IDLE)
    c._cancel()


def test_waiting_trigger_stops_on_physical_release_or_settings_change(controller,source):
    c=controller
    c.adapter.current_modifier_flags.return_value=frozenset()
    c._candidate(1,(source,))
    c.adapter.drag_button_held.return_value=False
    c.adapter.current_modifier_flags.return_value=frozenset({'shift'})
    c._check_waiting_trigger() # release callback has not arrived yet
    assert not c.wheel.isVisible() and c.session.state is State.IDLE
    assert not c._trigger_timer.isActive()
    c.adapter.drag_button_held.return_value=True
    c.adapter.current_modifier_flags.return_value=frozenset()
    c._candidate(2,(source,)); assert c._trigger_timer.isActive()
    assert c._save(c.prefs.updated(wheel_trigger='always'))
    assert not c._trigger_timer.isActive() and not c.wheel.isVisible()
    c._candidate(3,(source,)); assert c.wheel.isVisible()
    c._cancel()


def test_trigger_rechecks_guard_at_late_presentation(controller,source,monkeypatch):
    c=controller
    from localshift_py.ui.workspace import guard
    block=Mock(return_value=True); monkeypatch.setattr(guard,'blocks_wheel',block)
    c.adapter.current_modifier_flags.return_value=frozenset()
    c._candidate(1,(source,)); block.assert_not_called()
    c.adapter.current_modifier_flags.return_value=frozenset({'shift'})
    c._check_waiting_trigger(); block.assert_called_once()
    assert not c.wheel.isVisible() and c.session.state is State.IDLE
    assert not c._trigger_timer.isActive()
    c._release(1); block.return_value=False
    c._candidate(2,(source,)); assert c.wheel.isVisible()
    c._cancel()
