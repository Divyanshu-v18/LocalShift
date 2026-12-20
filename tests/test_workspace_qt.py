"""Qt workspace tests; native services mocked. Real Finder drops remain manual."""
import os
from unittest.mock import Mock
import pytest
from PIL import Image
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
pytest.importorskip('PySide6',reason='PySide6 required for workspace UI tests')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QMimeData,QUrl,QPointF
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from localshift_py.application import Application
from localshift_py.platform.base import Platform
from localshift_py.preferences import Preferences
from localshift_py.ui.workspace.cards import ToolCard
from localshift_py.ui.workspace import window as workspace_window

@pytest.fixture
def controller(tmp_path):
    app=QApplication.instance() or QApplication([]); app.setQuitOnLastWindowClosed(False)
    adapter=Mock(file_picker_hint=Platform.file_picker_hint,
                 file_manager_name=Platform.file_manager_name,
                 folder_privacy_note=Platform.folder_privacy_note,
                 ocr_engine=Platform.ocr_engine)
    c=Application(app,adapter,prefs=Preferences(),preference_path=tmp_path/'prefs.json')
    c.open_workspace(); yield c
    c.shutdown(); c.deleteLater(); app.processEvents()

def test_workspace_navigation_and_settings(controller):
    w=controller.workspace; assert w.windowTitle()=='LocalShift' and len(w.findChildren(ToolCard))==6
    w.open_group('compress'); assert w.current.options and w.current.operation=='compress_image'
    w.home(); w.open_group('info'); assert w.current.operation=='info'
    controller.edit_settings=Mock(); w.settings.click(); controller.edit_settings.assert_called_once()
    w.home(); controller.open_workspace(); assert controller.workspace is w
    controller.adapter.activate_workspace.assert_called()


def test_windows_picker_and_drop_apply_the_same_queue_and_preview_policy(controller, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from localshift_py.core import windows_paths
    from localshift_py.core.errors import InvalidInputError
    from localshift_py.ui.workspace.preview import PreviewTask

    c = controller
    c.workspace.open_group('protect')
    page = c.workspace.current
    page.select_operation('image_redact')
    local, placeholder = (tmp_path / name for name in ('local.png', 'cloud.png'))

    def validate(path, **kwargs):
        if path == placeholder:
            raise InvalidInputError('Download the cloud file first.')

    monkeypatch.setattr(windows_paths, 'is_windows', lambda: True)
    monkeypatch.setattr(windows_paths, 'validate_path', validate)
    monkeypatch.setattr(windows_paths, '_file_id', lambda path: None)
    monkeypatch.setattr(c.adapter, 'validate_mounted_workspace_path', validate)
    picker = Mock(return_value=([str(placeholder), str(local)], ''))
    monkeypatch.setattr(QFileDialog, 'getOpenFileNames', picker)
    page.pick_files()
    assert picker.call_args.kwargs['options'] == QFileDialog.Option.DontResolveSymlinks
    assert page.paths == [local]
    assert 'Download the cloud file first' in page.selection_errors.toPlainText()

    page.clear_files()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(placeholder)), QUrl.fromLocalFile(str(local))])
    drop = QDropEvent(QPointF(4,4),Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    page.drop.dropEvent(drop)
    assert page.paths == [local]
    assert 'Download the cloud file first' in page.selection_errors.toPlainText()

    # A file that becomes a placeholder after selection is rejected before preview decoding.
    cache = Mock()
    task = PreviewTask(1, cache, placeholder, 'image_redact', {}, page.job_settings(), validate)
    finished = Mock()
    task.signals.finished.connect(finished)
    task.run()
    cache.render.assert_not_called()
    finished.assert_called_once_with(1, None, 'Download the cloud file first.')


def test_windows_geometry_roundtrip(controller, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QWidget
    from localshift_py import storage_paths

    controller.preference_path = None
    monkeypatch.setattr(storage_paths.platform, 'system', lambda: 'Windows')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'LocalAppData'))
    original = workspace_window.WorkspaceWindow(controller)
    original.resize(970, 670)
    original.move(45, 50)
    original.persist_geometry()

    ini = tmp_path / 'LocalAppData' / 'LocalShift' / 'workspace-window.ini'
    assert ini.is_file()
    assert original.geometry_settings.value('geometry') == original.saveGeometry()
    # Qt can constrain the restored rectangle to the available screen.
    expected = QWidget()
    expected.setMinimumSize(original.minimumSize())
    assert expected.restoreGeometry(original.saveGeometry())
    restored = workspace_window.WorkspaceWindow(controller)
    assert restored.geometry() == expected.geometry()


def test_workspace_opens_when_geometry_directory_is_blocked(controller, tmp_path, caplog):
    blocked = tmp_path / 'blocked'
    blocked.write_text('existing file', encoding='utf-8')
    controller.preference_path = blocked / 'settings.json'
    window = workspace_window.WorkspaceWindow(controller)
    window.show()
    assert window.isVisible()
    window.close()
    assert blocked.read_text(encoding='utf-8') == 'existing file'
    assert 'Cannot prepare Workspace geometry directory' in caplog.text

    blocked.unlink()
    window.persist_geometry()
    assert (blocked / 'workspace-window.ini').is_file()


def test_workspace_logs_qsettings_errors(controller, monkeypatch, caplog):
    qt_settings = workspace_window.QSettings
    store = Mock()
    store.status.return_value = qt_settings.Status.FormatError
    settings = Mock(return_value=store, Format=qt_settings.Format, Status=qt_settings.Status)
    monkeypatch.setattr(workspace_window, 'QSettings', settings)
    window = workspace_window.WorkspaceWindow(controller)
    assert 'Cannot read Workspace geometry' in caplog.text and 'FormatError' in caplog.text

    store.status.return_value = qt_settings.Status.AccessError
    window.persist_geometry()
    store.sync.assert_called_once()
    store.setValue.assert_called_once()
    assert 'Cannot save Workspace geometry' in caplog.text and 'AccessError' in caplog.text

def test_workspace_drop_worker_and_clear_success(controller,tmp_path):
    w=controller.workspace; w.open_group('convert'); page=w.current
    path=tmp_path/'image.png'; Image.new('RGB',(20,20),'red').save(path)
    page.select_operation('JPG')
    mime=QMimeData(); mime.setUrls([QUrl.fromLocalFile(str(path))]); event=QDropEvent(QPointF(4,4),Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    page.drop.dropEvent(event); assert event.isAccepted() and page.paths==[path]
    page.run(); assert page.busy
    for _ in range(500):
        if not page.busy: break
        QTest.qWait(10)
    assert not page.busy and not page.paths and page.files.count()==0
    assert (tmp_path/'image-converted.jpg').is_file()
    assert page.notice.text()=='1 file converted' and not page.errors.toPlainText()
    assert not page.run_button.isEnabled()
    assert controller.session.current is None

def test_workspace_file_type_and_order(controller,tmp_path):
    w=controller.workspace; w.open_group('pdf'); page=w.current
    a,b=tmp_path/'a.png',tmp_path/'b.jpg'; page.add_files((a,b,a,tmp_path/'bad.txt'))
    assert page.paths==[a,b]
    from PySide6.QtWidgets import QPushButton
    titles={button.text() for button in page.findChildren(QPushButton)}
    assert 'Clear' in titles and not titles & {'Move up','Move down','Remove selected','PDF to text','Reveal in Finder'}
    page.select_operation('pdf:PNG'); assert not page.paths and not page.run_button.isEnabled()


def test_workspace_guard_blocks_only_visible_cursor_target(controller,tmp_path,monkeypatch):
    from PySide6.QtCore import QPoint
    from localshift_py.drag_session import State
    from localshift_py.platform.base import Accessibility
    import localshift_py.application as app_module
    c=controller; w=c.workspace; c.adapter.accessibility.return_value=Accessibility(True,True,True); c.adapter.workspace_topmost_at_cursor.return_value=True
    source=tmp_path/'test.png'; Image.new('RGB',(20,20)).save(source)
    cursor=Mock(); cursor.pos.return_value=w.mapToGlobal(w.rect().center()); monkeypatch.setattr(app_module,'QCursor',cursor)
    c.adapter.current_modifier_flags.return_value=frozenset({'shift'})
    c._candidate(1,(source,)); assert c.session.state is State.IDLE and not c.wheel.isVisible()
    w.hide(); c._candidate(2,(source,)); assert c.session.state is State.WHEEL_SHOWN; c._cancel()


def test_advanced_controls_worker_and_preview(controller,tmp_path):
    from PySide6.QtWidgets import QLabel
    w=controller.workspace; w.open_group('protect'); page=w.current
    source=tmp_path/'redact.png'; Image.new('RGB',(60,40),'red').save(source)
    page.select_operation('image_redact'); page.add_files((source,)); page.advanced.fields['redact'][0].setChecked(True); page.advanced.fields['w'][0].setValue(50)
    for _ in range(500):
        if page.preview.status.text().startswith('Preview of first'): break
        QTest.qWait(10)
    assert page.preview.status.text().startswith('Preview of first')
    page.run()
    for _ in range(500):
        if not page.busy: break
        QTest.qWait(10)
    assert not page.busy and not page.paths
    with Image.open(tmp_path/'redact-redacted.png') as im: assert im.size==(60,40) and im.getpixel((12,12))==(0,0,0)
    w.home(); w.open_group('organize'); assert set(dict(w.current.options))=={'merge','split','extract','reorder'}
    w.home(); w.open_group('protect'); assert 'pdf_redact' in dict(w.current.options)


def wait_for_job(page):
    for _ in range(1000):
        if not page.busy: break
        QTest.qWait(10)
    assert not page.busy


def test_batch_success_removed_failure_retained_and_status_replaced(controller,tmp_path):
    w=controller.workspace; w.open_group('convert'); page=w.current
    a=tmp_path/'good.png'; b=tmp_path/'bad.png'; Image.new('RGB',(20,20),'red').save(a); b.write_bytes(b'bad')
    page.select_operation('JPG'); page.add_files((a,b)); page.run(); wait_for_job(page)
    assert page.paths==[b] and page.files.count()==1
    assert page.notice.text()=='1 converted, 1 failed' and 'bad.png' in page.errors.toPlainText()
    assert not page.inspection.isVisible() and page.run_button.isEnabled()
    page.add_files((a,)); assert page.notice.text()=='1 converted, 1 failed' and 'bad.png' in page.errors.toPlainText()
    Image.new('RGB',(20,20),'blue').save(b); page.run(); wait_for_job(page)
    assert not page.paths and page.notice.text()=='2 files converted' and not page.errors.toPlainText()
    assert not page.run_button.isEnabled()


def test_compression_quality_controls(controller,tmp_path):
    w=controller.workspace; w.open_group('compress'); page=w.current
    page.add_files((tmp_path/'a.png',)); assert page.quality_row.isHidden()
    page.add_files((tmp_path/'b.heif',)); assert not page.quality_row.isHidden()
    page.select_operation('target'); assert page.quality_row.isHidden()
    page.select_operation('pdf_compress'); assert not page.quality_row.isHidden()


@pytest.mark.parametrize('quality', [*range(1, 11), 100])
def test_workspace_initializes_from_saved_quality(controller, quality):
    path = controller.preference_path
    Preferences(image_quality=quality).save(path)
    saved = path.read_bytes()
    controller.prefs = Preferences.load(path)
    controller.workspace.open_group('convert')
    page = controller.workspace.current
    assert (page.quality.minimum(), page.quality.maximum()) == (1, 100)
    assert page.quality.value() == page.job_settings().image_quality == quality
    assert page.quality_value.text() == f'{quality}%'
    assert path.read_bytes() == saved


def test_workspace_quality_reaches_conversion_and_compression_workers(controller, tmp_path, monkeypatch):
    from localshift_py.core import workspace_jobs

    path = controller.preference_path
    controller.prefs = Preferences(image_quality=3, notifications=False)
    controller.prefs.save(path)
    saved = path.read_bytes()
    source = tmp_path / 'photo.jpg'
    with Image.effect_noise((80, 80), 70).convert('RGB') as photo:
        photo.save(source, quality=100)

    for group, operation, function, quality in (
        ('convert', 'JPG', 'convert_image', 3),
        ('compress', 'compress_image', 'compress_image', 8),
    ):
        spy = Mock(wraps=getattr(workspace_jobs, function))
        monkeypatch.setattr(workspace_jobs, function, spy)
        controller.workspace.open_group(group)
        page = controller.workspace.current
        page.select_operation(operation)
        page.quality.setValue(quality)
        page.add_files((source,))
        page.run_button.click()
        wait_for_job(page)
        assert page.notice.text() == '1 file converted'
        spy.assert_called_once()
        setting_index = 2 if function == 'convert_image' else 1
        assert spy.call_args.args[setting_index].image_quality == quality

    assert (tmp_path / 'photo-converted.jpg').is_file()
    assert (tmp_path / 'photo-compressed.jpg').is_file()
    assert path.read_bytes() == saved
    assert Preferences.load(path).image_quality == 3


def test_file_information_current_report_not_history(controller,tmp_path):
    w=controller.workspace; w.open_group('info'); page=w.current
    a=tmp_path/'a.txt'; a.write_text('hello'); page.add_files((a,)); page.run(); wait_for_job(page)
    assert not page.paths and page.notice.text()=='1 file inspected' and 'a.txt' in page.inspection.toPlainText()
    b=tmp_path/'b.txt'; b.write_text('world'); page.add_files((b,)); page.run(); wait_for_job(page)
    assert 'b.txt' in page.inspection.toPlainText() and 'a.txt' not in page.inspection.toPlainText()


def test_drop_zone_accepts_local_finder_url_events(controller,tmp_path):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QDragEnterEvent,QDragMoveEvent
    from PySide6.QtWidgets import QWidget
    w=controller.workspace; w.open_group('convert'); page=w.current; drop=page.drop
    assert drop.acceptDrops()
    assert all(not child.acceptDrops() for child in drop.findChildren(QWidget))
    source=tmp_path/'a.png'; Image.new('RGB',(20,20)).save(source)
    mime=QMimeData(); mime.setUrls([QUrl.fromLocalFile(str(source))]); args=(Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    enter=QDragEnterEvent(QPoint(4,4),*args); QApplication.sendEvent(drop,enter); assert enter.isAccepted()
    move=QDragMoveEvent(QPoint(4,4),*args); QApplication.sendEvent(drop,move); assert move.isAccepted()
    event=QDropEvent(QPointF(4,4),*args); QApplication.sendEvent(drop,event); assert event.isAccepted() and page.paths==[source]


def test_workspace_visibility_does_not_restart_watcher(controller):
    c=controller; c.adapter.start_drag_watcher.reset_mock(); c.adapter.stop_watcher.reset_mock()
    c.workspace.showMinimized(); c.workspace.close(); c.open_workspace(); c.workspace.home()
    c.adapter.start_drag_watcher.assert_not_called(); c.adapter.stop_watcher.assert_not_called()


def test_workspace_drop_diagnostic_lines(controller,tmp_path,caplog):
    import logging
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QDragEnterEvent,QDragMoveEvent,QDragLeaveEvent
    controller.workspace.open_group('convert'); page=controller.workspace.current; drop=page.drop
    source=tmp_path/'good.png'; Image.new('RGB',(20,20)).save(source)
    mime=QMimeData(); mime.setUrls([QUrl.fromLocalFile(str(source))])
    args=(Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    with caplog.at_level(logging.INFO):
        drop.dragEnterEvent(QDragEnterEvent(QPoint(4,4),*args))
        drop.dragMoveEvent(QDragMoveEvent(QPoint(4,4),*args))
        drop.dragLeaveEvent(QDragLeaveEvent())
        drop.dragEnterEvent(QDragEnterEvent(QPoint(4,4),*args))
        drop.dropEvent(QDropEvent(QPointF(4,4),*args))
        # Protocol-level rejection: remote URL. No file is queued.
        remote=QMimeData(); remote.setUrls([QUrl('https://example.invalid/image.png')])
        rejected=QDropEvent(QPointF(4,4),Qt.DropAction.CopyAction,remote,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
        drop.dropEvent(rejected); assert not rejected.isAccepted()
        # Queue-level rejection: unsupported extension despite a local URL.
        invalid=QMimeData(); invalid.setUrls([QUrl.fromLocalFile(str(tmp_path/'bad.txt'))])
        drop.dropEvent(QDropEvent(QPointF(4,4),Qt.DropAction.CopyAction,invalid,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier))
    text=caplog.text
    assert 'event=dragEnter urls=1 file_urls=1 result=accepted' in text
    assert 'event=dragMove urls=1 file_urls=1 result=accepted' in text
    assert 'event=dragLeave urls=1 file_urls=1 result=accepted reason=left_drop_zone_no_files_added' in text
    assert 'event=drop urls=1 file_urls=1 result=accepted' in text
    assert 'event=drop urls=1 file_urls=0 result=rejected reason=nonlocal_or_invalid_url' in text
    assert "WORKSPACE_QUEUE file='good.png' result=accepted" in text
    assert "WORKSPACE_QUEUE file='bad.txt' result=rejected reason=unsupported_type" in text
    assert page.paths==[source]


def test_save_location_sync_and_fallback(controller,tmp_path):
    c=controller; w=c.workspace; w.open_group('convert'); page=w.current
    folder=tmp_path/'custom'; folder.mkdir()
    assert c._save(c.prefs.updated(output_folder=str(folder)))
    assert page.folder_warning.isHidden() and c.conversion_settings().output_dir==folder
    missing=tmp_path/'missing'; assert not c._save(c.prefs.updated(output_folder=str(missing)))
    assert c.prefs.output_folder==str(folder)
    folder.rmdir(); page.refresh_destination()
    assert not page.folder_warning.isHidden()
    assert page.folder_warning.text()==c.prefs.output_folder_warning() and c.conversion_settings().output_dir is None
    assert c._save(c.prefs.updated(output_folder=None))
    assert page.folder_warning.isHidden() and not page.folder_warning.text()


def test_all_pages_fixed_action_bar_and_controls(controller,tmp_path):
    from PySide6.QtWidgets import QPushButton,QAbstractSpinBox,QComboBox,QLineEdit
    from localshift_py.ui.workspace.cards import GROUPS
    w=controller.workspace; w.resize(900,640); w.show(); QApplication.processEvents()
    for group in GROUPS:
        w.open_group(group[0]); page=w.current
        for key,_ in page.options:
            page.select_operation(key); QApplication.processEvents()
            assert page.run_button.isVisible() and page.folder_warning.isHidden()
            assert page.status_row.isHidden()
            assert not hasattr(page,'change_folder')
            from PySide6.QtWidgets import QLabel
            assert not any(child.text().startswith('Save to:') for child in page.findChildren(QLabel))
            assert not page.body_scroll.isAncestorOf(page.run_button)
            assert not page.body_scroll.isAncestorOf(page.folder_warning)
            assert page.body_scroll.isAncestorOf(page.drop)
            assert page.body_scroll.isAncestorOf(page.advanced)
            assert page.body_scroll.isAncestorOf(page.files)
            assert page.operation_buttons[key].isChecked()
            assert all(b.isVisible() and b.isCheckable() for b in page.operation_buttons.values())
            assert not hasattr(page,'op_select')
            assert page.run_button.mapTo(page,page.run_button.rect().bottomRight()).y() < page.height()
            assert page.run_button.height()>=36
            for child in page.findChildren(QPushButton):
                if child.isVisible(): assert child.height()>=36
            for cls in (QAbstractSpinBox,QComboBox,QLineEdit):
                for child in page.findChildren(cls):
                    if child.isVisible(): assert child.height()>=30
        w.home()
    from localshift_py.ui.workspace.theme import MIN_WIDTH, MIN_HEIGHT
    if workspace_window.is_windows():
        handle = w.windowHandle()
        bounds = handle.screen().availableGeometry()
        margins = handle.frameMargins()
        assert w.minimumWidth() == min(MIN_WIDTH, max(1, bounds.width()-margins.left()-margins.right()))
        assert w.minimumHeight() == min(MIN_HEIGHT, max(1, bounds.height()-margins.top()-margins.bottom()))
    else:
        assert w.minimumWidth()==MIN_WIDTH and w.minimumHeight()==MIN_HEIGHT
    w.resize(1100,760); w.persist_geometry()
    assert w.geometry_settings.contains('geometry')


def test_restored_vertical_layout_and_plain_rows(controller,tmp_path):
    from PySide6.QtWidgets import QLabel
    w=controller.workspace; w.resize(1040,720); w.open_group('convert'); page=w.current
    page.operation_buttons['JPG'].click(); assert page.operation=='JPG'
    source=tmp_path/'sample.png'; page.add_files((source,)); QApplication.processEvents()
    assert page.files.item(0).text()=='sample.png'
    labels={label.text():label for label in page.findChildren(QLabel)}
    headings=[labels[t] for t in ('1. Choose what to do','2. Choose your files','3. Review options and save')]
    ys=[item.mapTo(page,item.rect().topLeft()).y() for item in headings]
    assert ys==sorted(ys) and len(set(ys))==3
    assert all(page.body_scroll.isAncestorOf(item) for item in headings)
    note=labels['Original files are preserved']
    assert not page.body_scroll.isAncestorOf(note)
    assert note.mapTo(page,note.rect().center()).x()<page.run_button.mapTo(page,page.run_button.rect().center()).x()
    assert page.drop.prompt.text()=='Drop images here'
    assert page.drop.height()>=110
    bar=page.body_scroll.verticalScrollBar(); bar.setValue(bar.maximum()); QApplication.processEvents()
    assert page.run_button.isVisible() and note.isVisible()
    assert page.run_button.mapTo(page,page.run_button.rect().bottomRight()).y()<page.height()


def test_workspace_footer_removed_and_compact_file_list(controller,tmp_path):
    from PySide6.QtWidgets import QLabel
    w=controller.workspace; w.resize(1040,720); w.home(); QApplication.processEvents()
    assert not any('Private and offline' in child.text() for child in w.findChildren(QLabel))
    w.open_group('convert'); page=w.current; QApplication.processEvents()
    empty=page.files.height(); drop_height=page.drop.height()
    paths=tuple(tmp_path/f'file{i}.png' for i in range(8))
    page.add_files(paths[:2]); QApplication.processEvents()
    two=page.files.height(); row=page.files.sizeHintForRow(0)
    assert abs(empty-two)<=row and 2*row<=two<3*row+16
    page.add_files(paths[2:5]); QApplication.processEvents(); five=page.files.height()
    assert five>two and 5*row<=five<6*row+16
    page.add_files(paths[5:]); QApplication.processEvents()
    assert page.files.height()==five and page.files.verticalScrollBar().maximum()>0
    assert [page.files.item(i).text() for i in range(8)]==[p.name for p in paths]
    page.clear_button.click(); QApplication.processEvents()
    assert abs(page.files.height() - empty) <= 2 and page.drop.height() == drop_height
    assert page.status_row.isHidden() and page.folder_warning.isHidden()
    assert not any('Private and offline' in child.text() for child in w.findChildren(QLabel))


@pytest.mark.parametrize('operation',['image_redact','pdf_redact'])
def test_rectangle_controls_sync_clamp_and_preserve_precision(controller,operation):
    from PySide6.QtWidgets import QLabel,QDoubleSpinBox
    w=controller.workspace; w.open_group('protect'); page=w.current
    page.select_operation(operation); opts=page.advanced
    sliders=opts.rectangle_sliders; boxes={k:opts.fields[k][0] for k in ('x','y','w','h')}
    assert len(sliders)==4 and all(isinstance(box,QDoubleSpinBox) for box in boxes.values())
    assert all(box.decimals()==2 for box in boxes.values())
    assert any(label.text()=='Rectangle (% from top-left)' for label in opts.findChildren(QLabel))
    assert opts.values()['rect']==(10,10,80,80)
    seen=[]; opts.changed.connect(lambda:seen.append(opts.values()['rect']))
    boxes['x'].setValue(12.5); assert sliders['x'].value()==1250
    boxes['y'].setValue(20.25); assert sliders['y'].value()==2025
    sliders['w'].setValue(3375); assert boxes['w'].value()==33.75
    sliders['h'].setValue(4575); assert boxes['h'].value()==45.75
    assert opts.values()['rect']==(12.5,20.25,33.75,45.75)
    sliders['x'].setValue(9000); boxes['y'].setValue(98.5)
    assert opts.values()['rect']==(90,98.5,10,1.5)
    assert sliders['w'].value()==1000 and sliders['h'].value()==150
    boxes['w'].setValue(100); sliders['h'].setValue(10000)
    assert opts.values()['rect']==(90,98.5,10,1.5)
    assert all(x+width<=100.0000001 and y+height<=100.0000001 for x,y,width,height in seen)
    assert all(box.accessibleName() and slider.accessibleName() for box,slider in zip(boxes.values(),sliders.values()))
    assert opts.values()['redact'] is False
    opts.fields['redact'][0].setChecked(True); assert opts.values()['redact'] is True
    if operation=='pdf_redact': assert opts.values()['preview_page']==1


@pytest.mark.parametrize('size',[(1040,720),(900,640)])
def test_four_equal_operation_columns_and_label_fit(controller,size):
    from PySide6.QtWidgets import QStyle, QStyleOptionButton
    from localshift_py.ui.workspace.cards import GROUPS
    w=controller.workspace; w.resize(*size)
    for group in GROUPS:
        w.open_group(group[0]); page=w.current
        QApplication.processEvents()
        grid=page.operation_grid
        assert grid.columnCount()==4
        assert grid.count()==len(page.options)
        widths=[]
        for i,(key,title) in enumerate(page.options):
            row,col,rs,cs=grid.getItemPosition(i)
            assert (row,col,rs,cs)==(i//4,i%4,1,1)
            b=page.operation_buttons[key]
            assert grid.itemAtPosition(row,col).widget() is b
            widths.append(b.width())
            opt=QStyleOptionButton(); b.initStyleOption(opt)
            text_rect=b.style().subElementRect(QStyle.SubElement.SE_PushButtonContents,opt,b)
            assert b.fontMetrics().horizontalAdvance(title)<=text_rect.width(), title
            assert b.fontMetrics().height()<=text_rect.height(), title
            # Narrow displays may require horizontal scrolling to reach a full-width label.
            page.body_scroll.ensureWidgetVisible(b)
            QApplication.processEvents()
            assert b.mapTo(page.body_scroll.viewport(),b.rect().bottomRight()).x()<=page.body_scroll.viewport().width(), title
        assert max(widths)-min(widths)<=1
        w.home()


def test_operation_buttons_reachable_on_narrow_display(controller):
    w=controller.workspace
    w.setMinimumSize(1,1); w.resize(796,640); w.show()
    w.open_group('convert'); QApplication.processEvents()
    page=w.current
    button=page.operation_buttons['HEIC']
    page.body_scroll.ensureWidgetVisible(button)
    QApplication.processEvents()
    assert button.mapTo(page.body_scroll.viewport(),button.rect().bottomRight()).x() <= page.body_scroll.viewport().width()
