"""Pure state, preferences, geometry and mocked platform policy tests."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from localshift_py.drag_session import DragSession, State, PressTracker
from localshift_py.preferences import Preferences
from localshift_py.positioning import clamp_wheel
from localshift_py.presentation import tray_actions, present_result
from localshift_py.file_selection import describe_files
from localshift_py.core.errors import InvalidInputError, UnsupportedFormatError, FileAccessError, CodecUnavailableError
from localshift_py.core.formats import capabilities

P = (Path('/tmp/photo.png'),)
T = ('PDF', 'WEBP')


def test_session_success_only_once():
    machine = DragSession()
    s = machine.begin(1,P,T)
    assert machine.state is State.DRAG_DETECTED
    assert not machine.drop(s.id,P,'PDF')
    assert machine.shown(s.id)
    assert machine.drop(s.id,P,'PDF')
    assert not machine.drop(s.id,P,'PDF')
    assert machine.converting(s.id)
    assert not machine.cancel(s.id)
    assert machine.finish(s.id)
    assert machine.state is State.IDLE and machine.current is None
    assert machine.begin(1,P,T) is None
    assert machine.begin(2,P,T).id != s.id


@pytest.mark.parametrize('shown', [False,True])
def test_cancel_and_stale_callbacks(shown):
    m = DragSession(); s = m.begin(7,P,T)
    if shown: m.shown(s.id)
    assert m.cancel(s.id)
    assert not m.cancel(s.id)
    assert m.begin(7,P,T) is None
    next_s = m.begin(8,P,T); m.shown(next_s.id)
    assert not m.cancel(s.id)
    assert not m.drop(s.id,P,'PDF')
    assert not m.finish(s.id)
    assert m.state is State.WHEEL_SHOWN


def test_wrong_payload_or_format_not_authority():
    m = DragSession(); s = m.begin(1,P,T); m.shown(s.id)
    assert not m.drop(s.id,(Path('/tmp/other.png'),),'PDF')
    assert not m.drop(s.id,P,'HEIC')
    assert m.state is State.WHEEL_SHOWN
    assert m.drop(s.id,P,'PDF'); assert m.converting(s.id)
    assert m.finish(s.id,error=True); assert m.state is State.IDLE


def test_multiple_files_order_independent_but_multiplicity_checked():
    paths = (*P,Path('/tmp/b.png')); m=DragSession(); s=m.begin(1,paths,T); m.shown(s.id)
    assert not m.drop(s.id,(*paths,P[0]),'PDF')
    assert m.drop(s.id,paths[::-1],'PDF')


def test_press_tracker_stale_duplicate_and_restart():
    p=PressTracker(); p.reset(10)
    assert p.candidate(11,P) is None
    first=p.down(10); assert p.down(11)==first
    assert p.candidate(10,P) is None
    assert p.candidate(11,()) is None
    assert p.candidate(11,P)==(first,P)
    assert p.candidate(12,P) is None
    assert p.up(12)==first
    assert p.up(12) is None
    p.reset(12,held=True); assert p.candidate(13,P) is None
    p.up(13); second=p.down(13); assert second>first
    assert p.candidate(14,P)==(second,P)


def test_settings_roundtrip_and_core_mapping(tmp_path):
    path=tmp_path/'nested/settings.json'
    prefs=Preferences(str(tmp_path),87,False,True,False,True,True)
    prefs.save(path)
    assert Preferences.load(path)==prefs
    assert prefs.converter_settings().output_dir==tmp_path
    assert prefs.converter_settings().image_quality==87
    assert not list(path.parent.glob('.settings-*'))
    prefs.updated(output_folder=None).save(path)
    assert Preferences.load(path).output_folder is None


@pytest.mark.parametrize('raw', [
    '{', '[]', '{"image_quality":0}', '{"image_quality":101}', '{"image_quality":true}',
    '{"image_quality":1.5}', '{"image_quality":"9"}', '{"wheel_enabled":"false"}',
    '{"output_folder":"relative"}', '{"reduce_motion_override":1}',
])
def test_invalid_settings_defaults(tmp_path,raw):
    path=tmp_path/'settings.json'; path.write_text(raw)
    assert Preferences.load(path)==Preferences()
    assert path.read_text()==raw


def test_settings_missing_unknown_and_atomic_failure(tmp_path,monkeypatch):
    path=tmp_path/'settings.json'; assert Preferences.load(path)==Preferences()
    path.write_text('{"image_quality":80,"future_setting":true}')
    prefs=Preferences.load(path); assert prefs.image_quality==80
    import localshift_py.preferences as module
    def fail(*args): raise PermissionError('blocked')
    monkeypatch.setattr(module.os,'replace',fail)
    with pytest.raises(PermissionError): prefs.updated(image_quality=95).save(path)
    assert Preferences.load(path)==prefs
    assert not list(tmp_path.glob('.settings-*'))


@pytest.mark.parametrize('cursor,screen,expected',[
    ((500,400),(0,0,1000,800),(330,230)), ((0,0),(0,0,1000,800),(0,0)),
    ((999,799),(0,0,1000,800),(660,460)), ((-10,100),(-1920,0,1920,1080),(-340,0)),
    ((-900,-700),(-1000,-800,1000,800),(-1000,-800)), ((50,50),(0,0,200,100),(0,0)),
])
def test_screen_clamp(cursor,screen,expected):
    assert clamp_wheel(cursor,screen,(340,340))==expected


def test_mocked_tray_actions_and_toggle():
    callbacks={k:Mock() for k in ('toggle','folder','settings','log','quit')}
    adapter=Mock(); prefs=Preferences(wheel_enabled=False)
    adapter.add_tray(tray_actions(prefs,callbacks)); actions=adapter.add_tray.call_args.args[0]
    assert [action.title for action in actions] == ['Enable drag wheel', 'Settings', 'Quit']
    assert actions[0].checked is False
    for action in actions: action.callback()
    for key in ('toggle', 'settings', 'quit'): callbacks[key].assert_called_once_with()
    for key in ('folder', 'log'): callbacks[key].assert_not_called()
    assert tray_actions(prefs.updated(wheel_enabled=True),callbacks)[0].checked is True
    callbacks['workspace'] = Mock()
    actions = tray_actions(prefs, callbacks)
    assert [action.title for action in actions] == ['Open LocalShift', 'Enable drag wheel', 'Settings', 'Quit']
    assert actions[1].checked is False
    actions[0].callback()
    callbacks['workspace'].assert_called_once_with()
    assert actions[2].callback is callbacks['settings']
    assert actions[3].callback is callbacks['quit']


@pytest.mark.parametrize('notifications,reveal',[(True,True),(True,False),(False,True),(False,False)])
def test_mocked_completion_policy(notifications,reveal):
    adapter=Mock(); prefs=Preferences(notifications=notifications,reveal_in_finder=reveal)
    result=SimpleNamespace(outputs=P,errors=())
    assert present_result(adapter,prefs,result)=='1 file(s) created.'
    assert adapter.notify.call_count==int(notifications)
    assert adapter.reveal_files.call_count==int(reveal)


def test_mocked_failure_policy_and_notification_exception():
    adapter=Mock(); adapter.notify.side_effect=RuntimeError('denied')
    result=SimpleNamespace(outputs=(),errors=('Corrupt file',))
    assert 'Corrupt file' in present_result(adapter,Preferences(reveal_in_finder=True),result)
    adapter.notify.assert_called_once(); adapter.reveal_files.assert_not_called()
    result=SimpleNamespace(outputs=P,errors=('second file failed',))
    assert 'second file failed' in present_result(adapter,Preferences(reveal_in_finder=True),result)
    adapter.reveal_files.assert_called_once_with(P)


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS adapter is available only on Darwin')
def test_macos_completion_still_routes_to_finder_and_native_notifications(monkeypatch):
    pytest.importorskip('AppKit')
    pytest.importorskip('PySide6')
    from localshift_py.platform import macos

    workspace = Mock()
    note = Mock()
    center = Mock()
    appkit = SimpleNamespace(
        NSWorkspace=Mock(sharedWorkspace=Mock(return_value=workspace)),
        NSUserNotification=Mock(alloc=Mock(return_value=Mock(init=Mock(return_value=note)))),
        NSUserNotificationCenter=Mock(defaultUserNotificationCenter=Mock(return_value=center)),
    )
    monkeypatch.setattr(macos, 'A', appkit)
    monkeypatch.setattr(macos, 'NSBundle', Mock(mainBundle=Mock(return_value=Mock(bundlePath=Mock(return_value='/usr/bin/python')))))
    urls = Mock(fileURLWithPath_=Mock(side_effect=lambda path: f'url:{path}'))
    monkeypatch.setattr(macos, 'NSURL', urls)

    adapter = macos.MacPlatform.__new__(macos.MacPlatform)
    present_result(adapter, Preferences(reveal_in_finder=True), SimpleNamespace(outputs=P, errors=()))

    workspace.activateFileViewerSelectingURLs_.assert_called_once_with([f'url:{P[0]}'])
    note.setTitle_.assert_called_once_with('LocalShift — conversion complete')
    note.setInformativeText_.assert_called_once_with('1 file(s) created.')
    center.deliverNotification_.assert_called_once_with(note)


def test_clear_input_errors(tmp_path):
    folder_message = 'regular Windows file' if sys.platform == 'win32' else 'folders'
    with pytest.raises(InvalidInputError,match=folder_message): describe_files((tmp_path,))
    p=tmp_path/'x.txt'; p.write_text('not an image')
    with pytest.raises(UnsupportedFormatError,match='extension'): describe_files((p,))
    missing_error = InvalidInputError if sys.platform == 'win32' else FileAccessError
    missing_message = 'does not exist' if sys.platform == 'win32' else 'Cannot access'
    with pytest.raises(missing_error,match=missing_message):
        describe_files((tmp_path/'missing.png',))
    if not capabilities()['HEIC'].can_read:
        p=tmp_path/'x.heic'; p.touch()
        with pytest.raises(CodecUnavailableError,match='decoder is unavailable'): describe_files((p,))


def test_macos_module_cannot_be_imported_on_windows(monkeypatch):
    import platform
    import sys
    monkeypatch.setattr(platform, 'system', lambda: 'Windows')
    monkeypatch.delitem(sys.modules, 'localshift_py.platform.macos', raising=False)
    with pytest.raises(ImportError,match='requires Darwin'):
        import localshift_py.platform.macos


def test_diagnose_unsupported_host(capsys, monkeypatch):
    import platform
    monkeypatch.setattr(platform, 'system', lambda: 'Linux')
    from localshift_py.main import main
    assert main(['--diagnose'])==2
    assert 'detected Linux' in capsys.readouterr().err
