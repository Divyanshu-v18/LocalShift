"""Qt controller integration against a mock native adapter, not real macOS."""
import os
from pathlib import Path
from threading import get_ident
from unittest.mock import Mock
import pytest
from PIL import Image
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6', reason='PySide6 required for controller integration tests')
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QLabel, QPushButton, QRadioButton, QSpinBox, QSystemTrayIcon,
)
from PySide6.QtCore import QMargins, QMimeData, QRect, QSize, QUrl, Qt, QPoint, QPointF
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QDragLeaveEvent, QKeySequence, QShortcut
from PySide6.QtTest import QTest
from localshift_py.application import Application
from localshift_py.drag_session import State
from localshift_py.main import platform_adapter
from localshift_py.platform.base import Accessibility, Platform, TrayAction
from localshift_py.platform.windows import WindowsPlatform
from localshift_py.preferences import Preferences
from localshift_py.ui.worker import BatchResult
from localshift_py.core.formats import available_targets


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def controller(app,tmp_path):
    adapter=Mock(file_manager_name=Platform.file_manager_name,
                 file_picker_hint=Platform.file_picker_hint,
                 folder_privacy_note=Platform.folder_privacy_note,
                 ocr_engine=Platform.ocr_engine)
    adapter.accessibility.return_value=Accessibility(True,True,True)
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


def test_failed_settings_replace_keeps_running_and_saved_preferences(controller, monkeypatch):
    from localshift_py import preferences

    original = controller.prefs
    original.save(controller.preference_path)
    monkeypatch.setattr(preferences.os, 'replace', Mock(side_effect=PermissionError('sharing violation')))

    assert not controller._save(original.updated(image_quality=92, wheel_enabled=False))
    assert controller.prefs == Preferences.load(controller.preference_path) == original
    assert 'Could not save settings' in controller._last_status
    controller.adapter.stop_watcher.assert_not_called()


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


@pytest.fixture
def windows_controller(app, tmp_path, monkeypatch):
    monkeypatch.setattr(app, 'quit', Mock())
    adapter = platform_adapter('Windows')()
    c = Application(app, adapter, diagnose=True, prefs=Preferences(reveal_in_finder=True),
                    preference_path=tmp_path / 'settings.json')
    yield c
    c.shutdown()
    c.shutdown()
    c.deleteLater()
    app.processEvents()


@pytest.mark.parametrize('adapter_fixture', ['controller', 'windows_controller'])
def test_settings_quality_persists_and_refreshes_workspace(adapter_fixture, request, monkeypatch):
    c = request.getfixturevalue(adapter_fixture)
    c.prefs = c.prefs.updated(image_quality=9)
    c.prefs.save(c.preference_path)
    c.open_workspace()
    c.workspace.open_group('convert')

    def save_settings(dialog):
        quality = dialog.findChild(QSpinBox)
        assert (quality.minimum(), quality.maximum(), quality.value()) == (1, 100, 9)
        quality.setValue(1)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
        return dialog.result()

    monkeypatch.setattr(QDialog, 'exec', save_settings)
    c.workspace.settings.click()
    assert Preferences.load(c.preference_path).image_quality == 1
    assert c.workspace.current.quality_value.text() == '1%'
    assert c.workspace.current.job_settings().image_quality == 1


def test_windows_tray_wires_shared_actions(windows_controller, monkeypatch):
    c = windows_controller
    assert isinstance(c.adapter, WindowsPlatform)
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    settings = Mock()
    monkeypatch.setattr(c, 'edit_settings', settings)
    open_file = Mock()
    monkeypatch.setattr(c.adapter, 'open_file', open_file)
    monkeypatch.setattr('localshift_py.application.log_path', lambda: c.preference_path.with_suffix('.log'))
    c.start()
    assert c.adapter._tray.isVisible()
    actions = {action.text(): action for action in c.adapter._menu.actions()}
    assert set(actions) == {'Ready', 'Open LocalShift', 'Settings', 'Open Log', 'Quit'}
    assert not actions['Ready'].isEnabled()
    actions['Open LocalShift'].trigger()
    actions['Settings'].trigger()
    actions['Open Log'].trigger()
    c.app.processEvents()
    settings.assert_called_once()
    open_file.assert_called_once_with(c.preference_path.with_suffix('.log'))
    assert c.workspace.isVisible()
    c.workspace.close()
    assert not c.workspace.isVisible()
    c.app.quit.assert_not_called()
    actions['Quit'].trigger()
    c.app.processEvents()
    c.app.quit.assert_called_once()
    c.adapter.add_tray((TrayAction('Checked', settings, checked=True),
                        TrayAction('Unchecked', settings, checked=False)))
    checked, unchecked = c.adapter._menu.actions()
    assert checked.isCheckable() and checked.isChecked()
    assert unchecked.isCheckable() and not unchecked.isChecked()


def test_windows_tray_creation_error_opens_workspace(windows_controller, monkeypatch):
    c = windows_controller
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    original = QSystemTrayIcon.setContextMenu

    def broken_menu(tray, menu):
        if menu is not None:
            raise RuntimeError('shell tray setup failed')
        return original(tray, menu)

    monkeypatch.setattr(QSystemTrayIcon, 'setContextMenu', broken_menu)
    c.start()
    assert c.workspace_only and c.workspace.isVisible()
    assert c.adapter._tray is None and c.adapter._menu is None
    assert any(button.text() == 'Quit LocalShift' for button in c.workspace.findChildren(QPushButton))


def test_windows_optional_activation_failure_still_requests_qt_focus(windows_controller, monkeypatch, caplog):
    c = windows_controller
    c.open_workspace()
    window = c.workspace
    activate = Mock(side_effect=RuntimeError('native activation unavailable'))
    request = Mock()
    blur = Mock(side_effect=RuntimeError('native blur unavailable'))
    monkeypatch.setattr(c.adapter, 'activate_workspace', activate)
    monkeypatch.setattr(c.adapter, 'apply_blur', blur)
    monkeypatch.setattr(window, 'activateWindow', request)
    c.open_workspace()
    activate.assert_called_once()
    request.assert_called_once()
    blur.assert_not_called()
    assert window.isVisible() and 'native activation unavailable' in caplog.text


def test_windows_workspace_fits_small_negative_origin_display(windows_controller, monkeypatch):
    from localshift_py.ui.workspace import window as workspace_module

    monkeypatch.setattr(workspace_module, 'is_windows', lambda: True)
    c = windows_controller
    c.open_workspace()
    window = c.workspace
    screen = Mock()
    screen.availableGeometry.return_value = QRect(-740, 40, 740, 520)
    native = Mock()
    native.screen.return_value = screen
    native.frameMargins.return_value = QMargins(8, 30, 8, 10)
    native.framePosition.return_value = QPoint(-4, 70)
    monkeypatch.setattr(window, 'windowHandle', lambda: native)
    window.hide()
    window.showNormal()
    c.app.processEvents()
    assert window.width() <= 724 and window.height() <= 480
    position = native.setFramePosition.call_args.args[0]
    frame = QRect(position, QSize(window.width() + 16, window.height() + 40))
    assert screen.availableGeometry.return_value.contains(frame)


def test_windows_high_contrast_workspace_uses_system_colors_and_keyboard_navigation(windows_controller, monkeypatch):
    from localshift_py.ui.workspace import window as workspace_module
    from localshift_py.ui.workspace.cards import ToolCard, ToolIcon
    from localshift_py.ui.workspace.theme import SYSTEM_CONTRAST_STYLE

    monkeypatch.setattr(workspace_module, 'is_windows', lambda: True)
    c = windows_controller
    monkeypatch.setattr(c.adapter, 'accessibility', lambda: Accessibility(increase_contrast=True))
    c.open_workspace()
    window = c.workspace
    assert window.styleSheet() == SYSTEM_CONTRAST_STYLE
    assert all(icon.color is None for icon in window.findChildren(ToolIcon))
    window.settings.setFocus()
    for _ in range(8):
        focused = window.focusWidget()
        if isinstance(focused, ToolCard):
            break
        QTest.keyClick(focused, Qt.Key.Key_Tab)
    assert isinstance(focused, ToolCard)
    assert focused.accessibleName()
    QTest.keyClick(focused, Qt.Key.Key_Return)
    page = window.current
    assert page is not None and page.group[0] == focused.key
    page.set_status('Example failure', 'error')
    assert not page.notice.styleSheet() and not page.errors.styleSheet()


def test_windows_workspace_survives_missing_accessibility_provider(windows_controller, monkeypatch, caplog):
    from localshift_py.ui.workspace import window as workspace_module
    from localshift_py.ui.workspace.theme import STYLE

    monkeypatch.setattr(workspace_module, 'is_windows', lambda: True)
    c = windows_controller
    unplugged = Mock(side_effect=RuntimeError('accessibility provider unavailable'))
    monkeypatch.setattr(c.adapter, 'accessibility', unplugged)
    c.open_workspace()
    unplugged.assert_called_once()
    assert c.workspace.styleSheet() == STYLE and c.workspace.isVisible()
    assert 'accessibility provider unavailable' in caplog.text


def test_windows_workspace_fallback_and_offline_jobs(windows_controller, source, monkeypatch):
    c = windows_controller
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: False)
    monkeypatch.setattr(c.adapter, 'start_drag_watcher', Mock())
    monkeypatch.setattr(c.adapter, 'stop_watcher', Mock())
    monkeypatch.setattr(c.adapter, 'reveal_files', Mock())
    c.start()
    w = c.workspace
    assert w.isVisible() and c.wheel is None
    assert w.windowIcon().availableSizes()
    c.adapter.start_drag_watcher.assert_not_called()
    c.toggle()
    c.adapter.stop_watcher.assert_not_called()

    def save_settings(dialog):
        buttons = dialog.findChild(QDialogButtonBox)
        buttons.button(QDialogButtonBox.StandardButton.Ok).click()
        return dialog.result()

    monkeypatch.setattr(QDialog, 'exec', save_settings)
    w.settings.click()
    assert Preferences.load(c.preference_path) == c.prefs
    w.open_group('info')
    assert 'ocr' in w.current.operation_buttons
    w.current.select_operation('ocr')
    assert w.current.operation == 'ocr'
    w.close()
    assert w.isMinimized()
    c.app.quit.assert_not_called()
    w.showNormal()

    w.open_group('pdf')
    page = w.current
    monkeypatch.setattr(QFileDialog, 'getOpenFileNames', lambda *args, **kwargs: ([str(source)], ''))
    page.drop.pick.click()
    page.run_button.click()
    for _ in range(500):
        if not page.busy:
            break
        QTest.qWait(10)
    pdf = source.with_name('Images.pdf')
    assert pdf.is_file() and page.notice.text() == '1 file converted'
    c.adapter.reveal_files.assert_called_once_with((pdf,))

    invalid = source.with_name('invalid.pdf')
    invalid.write_bytes(b'corrupt')
    page.select_operation('pdf:PNG')
    page.add_files((pdf, invalid))
    page.run_button.click()
    assert any(button.text() == 'Quit LocalShift' for button in w.findChildren(QPushButton))
    assert w.findChildren(QShortcut) == [w.quit_shortcut]
    assert w.quit_shortcut.key().toString(QKeySequence.SequenceFormat.PortableText) == 'Ctrl+Q'
    QTest.keyClick(w, Qt.Key.Key_Q, Qt.KeyboardModifier.ControlModifier)
    assert c._quitting
    c.app.quit.assert_not_called()
    for _ in range(500):
        if c.app.quit.called:
            break
        QTest.qWait(10)
    c.app.quit.assert_called_once()
    assert not page.busy and 'invalid.pdf' in page.errors.toPlainText()
    assert source.with_name('Images-page-1.png').is_file()


def test_windows_workspace_matches_shared_cards_and_operations(windows_controller, controller, monkeypatch):
    from localshift_py.ui.workspace import window as workspace_module
    from localshift_py.ui.workspace.cards import GROUPS, ToolCard
    from localshift_py.ui.workspace.theme import STYLE

    # Compare the normal theme, independently of any system contrast setting on the host.
    monkeypatch.setattr(workspace_module, 'is_windows', lambda: False)
    windows_controller.open_workspace()
    controller.open_workspace()
    win, mac = windows_controller.workspace, controller.workspace
    assert win.styleSheet() == mac.styleSheet() == STYLE
    assert win.windowTitle() == mac.windowTitle() == 'LocalShift'
    assert win.settings.text() == mac.settings.text()
    for window in (win, mac):
        cards = window.findChildren(ToolCard)
        assert [(card.key, card.accessibleName(), card.accessibleDescription()) for card in cards] == [
            (key, title, description) for key, title, description, _, _ in GROUPS
        ]
        grid = cards[0].parentWidget().layout().itemAt(2).layout()
        assert [grid.getItemPosition(i)[:2] for i in range(len(cards))] == [
            (i // 2, i % 2) for i in range(6)
        ]
    for key, *_ in GROUPS:
        win.open_group(key)
        mac.open_group(key)
        assert win.current.options == mac.current.options
    for window, engine in ((win, 'Tesseract'), (mac, 'Apple Vision')):
        window.current.select_operation('ocr')
        assert any(engine in label.text() for label in window.current.advanced.findChildren(QLabel))


def test_windows_workspace_ocr_runs_in_worker_and_exports_image_and_scan(windows_controller, source, monkeypatch):
    import pymupdf
    from localshift_py.platform import tesseract

    c = windows_controller
    c.prefs = c.prefs.updated(notifications=False, reveal_in_finder=False)
    scanned = source.with_name('scanned.pdf')
    with pymupdf.open() as document:
        for _ in range(2):
            page = document.new_page(width=40, height=40)
            page.insert_image(page.rect, filename=str(source))
            assert not page.get_text().strip()
        document.save(scanned)
    ui_thread = get_ident()

    def recognize(payload):
        assert get_ident() != ui_thread
        assert payload.startswith(b'\x89PNG\r\n\x1a\n')
        return 'English OCR text'

    recognizer = Mock(side_effect=recognize)
    monkeypatch.setattr(tesseract, 'recognize_text', recognizer)
    c.open_workspace()
    c.workspace.open_group('info')
    page = c.workspace.current
    page.select_operation('ocr')
    page.add_files((source, scanned))
    page.run_button.click()
    for _ in range(500):
        if not page.busy:
            break
        QTest.qWait(10)
    assert not page.busy and page.notice.text() == '2 files converted'
    assert recognizer.call_count == 3
    assert source.with_name('image-ocr.txt').read_text(encoding='utf-8').strip() == 'English OCR text'
    assert scanned.with_name('scanned-ocr.txt').read_text(encoding='utf-8').splitlines() == [
        'Page 1', 'English OCR text', '', 'Page 2', 'English OCR text', '',
    ]


def test_windows_workspace_ocr_reports_missing_resources(windows_controller, source, monkeypatch):
    from localshift_py.platform import tesseract

    c = windows_controller
    c.prefs = c.prefs.updated(notifications=False)
    monkeypatch.setattr(tesseract, '_engine_candidates', lambda: ())
    c.open_workspace()
    c.workspace.open_group('info')
    page = c.workspace.current
    page.select_operation('ocr')
    page.add_files((source,))
    page.run_button.click()
    for _ in range(500):
        if not page.busy:
            break
        QTest.qWait(10)
    assert not page.busy and 'Tesseract OCR is missing' in page.errors.toPlainText()
    assert page.paths == [source]
    assert not source.with_name('image-ocr.txt').exists()


@pytest.mark.parametrize('enabled,valid', [(True, True), (True, False), (False, True), (False, False)])
def test_windows_workspace_completion_notifications(windows_controller, source, monkeypatch, enabled, valid):
    c = windows_controller
    c.prefs = c.prefs.updated(notifications=enabled, reveal_in_finder=False)
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    monkeypatch.setattr(QSystemTrayIcon, 'supportsMessages', lambda: True)
    show_message = Mock()
    monkeypatch.setattr(QSystemTrayIcon, 'showMessage', show_message)
    if not valid:
        source.write_bytes(b'corrupt')
    c.start()
    c.open_workspace()
    c.workspace.open_group('convert')
    page = c.workspace.current
    page.add_files((source,))
    page.run()
    for _ in range(500):
        if not page.busy:
            break
        QTest.qWait(10)
    page.finished(())  # An already-handled completion must not redisplay the notification.

    assert not page.busy
    if valid:
        assert page.notice.text() == '1 file converted'
        if enabled:
            show_message.assert_called_once_with('LocalShift — workspace complete', '1 file converted')
        else:
            show_message.assert_not_called()
    else:
        assert '1 failed' in page.notice.text() and source.name in page.errors.toPlainText()
        if enabled:
            show_message.assert_called_once()
            title, message = show_message.call_args.args
            assert title == 'LocalShift — workspace finished with errors'
            assert source.name in message
        else:
            show_message.assert_not_called()


def test_windows_and_macos_ui_labels(windows_controller, controller, tmp_path, monkeypatch):
    for c, manager, device in ((windows_controller, 'File Explorer', 'PC'), (controller, 'Finder', 'Mac')):
        c.prefs = c.prefs.updated(output_folder=str(tmp_path), input_folder=str(tmp_path))
        open_file = Mock()
        monkeypatch.setattr(c.adapter, 'open_file', open_file)

        def check_dialog(dialog):
            boxes = {dialog.layout().labelForField(box).text() for box in dialog.findChildren(QCheckBox)}
            assert f'Reveal in {manager}' in boxes and 'Completion notifications' in boxes
            shows = [button for button in dialog.findChildren(QPushButton) if button.text() == f'Show in {manager}']
            assert len(shows) == 2
            for button in shows:
                button.click()
            has_option = any('Option' in radio.text() for radio in dialog.findChildren(QRadioButton))
            follows_macos = any('Follow macOS' in combo.itemText(0) for combo in dialog.findChildren(QComboBox))
            assert has_option == follows_macos == (device == 'Mac')
            return 0

        monkeypatch.setattr(QDialog, 'exec', check_dialog)
        c.edit_settings()
        assert open_file.call_count == 2
        open_file.assert_called_with(tmp_path)
        c.open_workspace()
        c.workspace.open_group('convert')
        labels = {label.text() for label in c.workspace.current.drop.findChildren(QLabel)}
        assert f'or choose files from your {device}' in labels
        if device == 'Mac':
            assert c.workspace.quit_shortcut.keys() == QKeySequence.keyBindings(QKeySequence.StandardKey.Quit)
