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
from localshift_py.preferences import Preferences
from localshift_py.ui.workspace.cards import ToolCard

@pytest.fixture
def controller(tmp_path):
    app=QApplication.instance() or QApplication([]); app.setQuitOnLastWindowClosed(False)
    adapter=Mock(); c=Application(app,adapter,prefs=Preferences(),preference_path=tmp_path/'prefs.json')
    c.open_workspace(); yield c
    c.shutdown(); c.deleteLater(); app.processEvents()

def test_workspace_navigation_and_settings(controller):
    w=controller.workspace; assert w.windowTitle()=='LocalShift' and len(w.findChildren(ToolCard))==6
    w.open_group('compress'); assert w.current.options and w.current.operation=='compress_image'
    w.home(); w.open_group('info'); assert w.current.operation=='info'
    controller.edit_settings=Mock(); w.settings.click(); controller.edit_settings.assert_called_once()
    w.home(); controller.open_workspace(); assert controller.workspace is w
    controller.adapter.activate_workspace.assert_called()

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
    assert w.minimumWidth()==900 and w.minimumHeight()==640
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
            # Ensure the actual button is within the horizontal scroll viewport.
            assert b.mapTo(page.body_scroll.viewport(),b.rect().bottomRight()).x()<page.body_scroll.viewport().width(), title
        assert max(widths)-min(widths)<=1
        w.home()
