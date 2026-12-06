"""Portable tests of the modifier gate; native state and time are injected."""
from pathlib import Path
from unittest.mock import Mock
import logging
import pytest
from localshift_py.wheel_trigger import WheelTrigger
from localshift_py.drag_session import DragSession, State
from localshift_py.preferences import Preferences
from localshift_py.ui.workspace.guard import blocks_wheel

PATHS=(Path('/sample.png'),)


def test_old_preferences_default_shift_and_preserve_values(tmp_path):
    path=tmp_path/'prefs.json'
    path.write_text('{"image_quality":80,"wheel_enabled":false}')
    prefs=Preferences.load(path)
    assert prefs.wheel_trigger=='shift' and prefs.image_quality==80 and not prefs.wheel_enabled
    for value in ('shift','option','always'):
        prefs.updated(wheel_trigger=value).save(path)
        assert Preferences.load(path).wheel_trigger==value
    with pytest.raises(ValueError): prefs.updated(wheel_trigger='invalid')


@pytest.mark.parametrize('required,flags,allows',[
    ('shift',set(),False),('shift',{'shift'},True),('shift',{'option'},False),
    ('option',set(),False),('option',{'shift'},False),('option',{'option'},True),
    ('shift',{'shift','option'},True),('always',set(),True),
])
def test_trigger_modes(required,flags,allows,caplog):
    gate=WheelTrigger(); read=Mock(return_value=frozenset(flags))
    with caplog.at_level(logging.INFO):
        assert gate.offer(1,PATHS,required,read)==((1,PATHS) if allows else None)
    assert f'WHEEL_TRIGGER required={required} held={str(allows).lower()} result={"show" if allows else "ignore"}' in caplog.text
    if required=='always': read.assert_not_called()
    assert (gate.pending is None)==allows


def test_waiting_until_late_shift_and_no_recheck_after_show(caplog):
    gate=WheelTrigger(); flags=Mock(return_value=frozenset()); session=DragSession()
    with caplog.at_level(logging.INFO):
        assert gate.offer(1,PATHS,'shift',flags) is None
        # Simulate six 50ms rechecks, i.e. 300ms without Shift.
        for _ in range(6):
            assert gate.evaluate('shift',flags) is None
            assert session.state is State.IDLE and session.current is None
        flags.return_value=frozenset({'shift'})
        candidate=gate.evaluate('shift',flags)
        assert candidate==(1,PATHS)
        s=session.begin(*candidate,('JPG',)); assert session.shown(s.id)
        flags.return_value=frozenset()
        assert gate.evaluate('shift',flags) is None
        assert session.state is State.WHEEL_SHOWN
        assert session.drop(s.id,PATHS,'JPG') and session.converting(s.id)
        assert session.finish(s.id) and session.state is State.IDLE
    assert caplog.text.count('result=ignore')==1
    assert caplog.text.count('result=show')==1


def test_ignored_drag_release_never_arms_or_converts():
    gate=WheelTrigger(); read=Mock(return_value=frozenset()); session=DragSession()
    assert gate.offer(1,PATHS,'shift',read) is None
    gate.release(0); assert gate.pending==(1,PATHS) # stale release
    gate.release(1); assert gate.pending is None
    read.return_value=frozenset({'shift'})
    assert gate.evaluate('shift',read) is None
    assert gate.offer(1,PATHS,'shift',read) is None
    assert not session.drop('ignored',PATHS,'JPG')
    assert session.current is None and session.state is State.IDLE
    assert gate.offer(2,PATHS,'shift',read)==(2,PATHS)


def test_modifier_read_failure_fails_closed():
    gate=WheelTrigger(); read=Mock(side_effect=RuntimeError('native unavailable'))
    assert gate.offer(1,PATHS,'shift',read) is None
    gate.cancel(); assert gate.pending is None
    assert gate.offer(2,PATHS,'always',read)==(2,PATHS)


@pytest.mark.parametrize('topmost',[True,False,None])
def test_modifier_and_existing_workspace_guard(topmost):
    gate=WheelTrigger(); workspace=Mock()
    workspace.isVisible.return_value=True
    workspace.isMinimized.return_value=False
    workspace.rect.return_value.contains.return_value=True
    native=Mock(return_value=topmost)
    flags=Mock(return_value=frozenset())
    assert gate.offer(1,PATHS,'shift',flags) is None
    native.assert_not_called()
    flags.return_value=frozenset({'shift'})
    candidate=gate.evaluate('shift',flags)
    assert candidate==(1,PATHS)
    assert blocks_wheel(workspace,(0,0),native) is (topmost is True)
    native.assert_called_once()
