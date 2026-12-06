"""Guard behavior without Qt/macOS; native logic is exercised with AppKit mocks."""
import ast
import logging
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from localshift_py.ui.workspace.guard import blocks_wheel


@pytest.mark.parametrize('visible,minimized,inside,hit,expected,reason',[
    (True,False,True,True,True,'workspace_topmost'),
    (True,False,True,False,False,'other_window_at_cursor'),
    (True,False,True,None,False,'native_check_indeterminate'),
    (True,False,True,1,False,'native_check_indeterminate'),
    (True,True,True,True,False,'workspace_minimized'),
    (False,False,True,True,False,'workspace_hidden'),
    (True,False,False,True,False,'cursor_outside_workspace'),
])
def test_guard_fails_open_and_logs(visible,minimized,inside,hit,expected,reason,caplog):
    w=Mock(); w.isVisible.return_value=visible; w.isMinimized.return_value=minimized
    w.rect.return_value.contains.return_value=inside
    native=Mock(return_value=hit)
    with caplog.at_level(logging.INFO):
        assert blocks_wheel(w,(-100,20),native) is expected
    assert len(caplog.records)==1
    message=caplog.records[0].getMessage()
    assert f'visible={str(visible).lower()}' in message
    assert f'minimized={str(minimized).lower()}' in message
    assert 'cursor=(-100, 20)' in message and 'topmost=' in message
    assert f'result={"suppress" if expected else "allow"}' in message
    assert f'reason={reason}' in message
    if visible and not minimized and inside: native.assert_called_once_with(w,(-100,20))
    else: native.assert_not_called()


def test_native_exception_missing_workspace_and_missing_check(caplog):
    w=Mock(); w.isVisible.return_value=True; w.isMinimized.return_value=False
    w.rect.return_value.contains.return_value=True
    native=Mock(side_effect=RuntimeError('unavailable'))
    with caplog.at_level(logging.INFO):
        assert not blocks_wheel(w,(1,2),native)
        assert not blocks_wheel(w,(1,2))
        assert not blocks_wheel(None,(1,2),native)
    assert len(caplog.records)==3
    assert 'native_or_geometry_error:RuntimeError' in caplog.records[0].message
    assert 'native_check_unavailable' in caplog.records[1].message
    assert 'no_workspace' in caplog.records[2].message


@pytest.mark.parametrize('native,qt,hit,expected',[
    ((-900,500),(-900,400),71,True),   # display to the left
    ((200,1500),(200,-600),71,True),  # display above primary
    ((-900,500),(-900,400),91,False), # covered by different process/window
    ((200,1500),(200,-600),0,None),   # unknown hit
    ((200,1500),(200,600),71,None),   # wrong coordinate / stale sample
])
def test_native_method_appkit_style_multimonitor(native,qt,hit,expected):
    # Compile only the new method with a mocked AppKit namespace. This tests
    # production coordinate and window-ID logic, not native OS behavior.
    tree=ast.parse((Path(__file__).resolve().parents[1]/'platform'/'macos.py').read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MacPlatform')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='workspace_topmost_at_cursor')
    point=NS(x=native[0],y=native[1]); primary=NS(origin=NS(x=0,y=0),size=NS(width=1440,height=900))
    appkit=Mock(); appkit.NSEvent.mouseLocation.return_value=point; appkit.NSScreen.screens.return_value=[NS(frame=lambda:primary)]
    appkit.NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_.return_value=hit
    env={'A':appkit}; exec(compile(ast.Module(body=[method],type_ignores=[]),'<native method with mocks>','exec'),env)
    win=Mock(); win.isVisible.return_value=True; win.isMiniaturized.return_value=False; win.windowNumber.return_value=71
    adapter=Mock(); adapter._native_window.return_value=win
    assert env[method.name](adapter,Mock(),NS(x=lambda:qt[0],y=lambda:qt[1])) is expected
    if qt==(200,600): appkit.NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_.assert_not_called()
    else: appkit.NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_.assert_called_once_with(point,0)
