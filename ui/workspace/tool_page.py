"""Reusable three-step page, local file drops and background results."""
from dataclasses import replace
import logging
from pathlib import Path
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,
    QScrollArea,QFrame,QListWidget,QListWidgetItem,QFileDialog,QButtonGroup,QComboBox,QSlider,QProgressBar,
    QPlainTextEdit,QAbstractItemView,QSizePolicy)
from ...core.workspace_jobs import operations,input_kind
from ...core.formats import INPUT_EXTENSIONS
from ...core.compress import QUALITY_FORMATS
from ...core import windows_paths
from .worker import WorkspaceWorker
from .advanced_options import AdvancedOptions

SINGLE_PDF = {'split'}
from .preview import LivePreview
from ...core.workspace_jobs import JobResult
from ...core.errors import ConversionError, friendly_error

log = logging.getLogger(__name__)


def label(text, prop=None):
    widget=QLabel(); widget.setTextFormat(Qt.TextFormat.PlainText); widget.setText(text); widget.setWordWrap(True)
    if prop: widget.setProperty(prop,True)
    return widget


def button(text, callback, primary=False):
    b=QPushButton(text); b.setAccessibleName(text); b.setMinimumHeight(36); b.clicked.connect(callback)
    if primary: b.setProperty('primary',True)
    return b


class DropArea(QFrame):
    received=Signal(object)
    def __init__(self, picker_hint):
        super().__init__(); self.setProperty('drop',True); self.setAcceptDrops(True); self.setAccessibleName('File drop zone')
        layout=QVBoxLayout(self); layout.setContentsMargins(22,22,22,22); layout.setSpacing(6)
        self.prompt=label('Drop files here','section'); self.prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.prompt)
        hint=label(picker_hint,'muted'); hint.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(hint)
        self.pick=QPushButton('Choose files…'); self.pick.setProperty('primary',True); self.pick.setMinimumHeight(36); self.pick.setAccessibleName('Choose files')
        layout.addWidget(self.pick,alignment=Qt.AlignmentFlag.AlignHCenter)
    def _inspect_drop(self,event):
        urls=tuple(event.mimeData().urls()) if event.mimeData().hasUrls() else ()
        local=tuple(u.isLocalFile() and u.host() in ('','localhost') and bool(u.toLocalFile()) for u in urls)
        if not self.isEnabled(): reason='drop_zone_disabled'
        elif not urls: reason='no_urls'
        elif not all(local): reason='nonlocal_or_invalid_url'
        elif not event.possibleActions() & Qt.DropAction.CopyAction: reason='copy_not_offered'
        else: reason='local_file_urls'
        accepted=reason=='local_file_urls'
        items=tuple(f'{i+1}:{"accepted" if accepted else "rejected"}:{reason if accepted or valid else "nonlocal_or_invalid_url"}' for i,valid in enumerate(local))
        return urls, sum(u.isLocalFile() for u in urls), accepted, reason, items

    def _log_drop(self,name,urls,file_urls,accepted,reason,items):
        log.info('WORKSPACE_DROP event=%s urls=%d file_urls=%d result=%s reason=%s items=%s',
                 name,len(urls),file_urls,'accepted' if accepted else 'rejected',reason,','.join(items) or 'none')

    def _drag(self,name,event):
        urls,count,accepted,reason,items=self._inspect_drop(event)
        self._last_drop=(urls,count,items)
        if accepted:
            event.setDropAction(Qt.DropAction.CopyAction); event.accept()
        else: event.ignore()
        self._log_drop(name,urls,count,accepted,reason,items)

    def dragEnterEvent(self,event): self._drag('dragEnter',event)
    def dragMoveEvent(self,event): self._drag('dragMove',event)
    def dragLeaveEvent(self,event):
        # QDragLeaveEvent has no MIME data; report the last observed payload.
        urls,count,items=getattr(self,'_last_drop',((),0,()))
        self._last_drop=((),0,()); event.accept()
        self._log_drop('dragLeave',urls,count,True,'left_drop_zone_no_files_added',
                       tuple(f'{i+1}:rejected:left_drop_zone_no_drop' for i in range(len(items))))

    def dropEvent(self,event):
        urls,count,accepted,reason,items=self._inspect_drop(event)
        self._last_drop=((),0,())
        if accepted:
            event.setDropAction(Qt.DropAction.CopyAction); event.accept()
        else: event.ignore()
        self._log_drop('drop',urls,count,accepted,reason,items)
        if accepted: self.received.emit(tuple(Path(u.toLocalFile()) for u in urls))
        elif reason=='nonlocal_or_invalid_url': self.received.emit(None)


class ToolPage(QWidget):
    busy_changed=Signal(bool)
    def __init__(self,group,controller,pool,parent=None,*,system_contrast=False):
        super().__init__(parent); self.group=group; self.controller=controller; self.pool=pool
        self.system_contrast = system_contrast
        self.paths=[]; self.job=None; self.operation=None; self.active_sources=()
        self.options = tuple(
            (key, title) for key, title in operations(group[0])
            if key != 'ocr' or controller.adapter.supports_ocr
        )
        self.busy = False
        self.setObjectName('toolPage')
        outer=QVBoxLayout(self); outer.setContentsMargins(24,12,24,20); outer.setSpacing(10)
        self.body_scroll=QScrollArea(); self.body_scroll.setWidgetResizable(True)
        self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.body_scroll,1)
        content=QWidget(); content.setObjectName('workspaceBody'); self.body_scroll.setWidget(content)
        body=QVBoxLayout(content); body.setContentsMargins(0,0,10,0); body.setSpacing(13)
        body.addWidget(label(group[1],'heading')); body.addWidget(label(group[2],'muted'))
        if not self.options: return
        self.controls=QWidget(); control_layout=QVBoxLayout(self.controls)
        control_layout.setContentsMargins(0,0,0,0); control_layout.setSpacing(13); body.addWidget(self.controls)
        control_layout.addWidget(label('1. Choose what to do','section'))
        grid=QGridLayout(); grid.setSpacing(9); control_layout.addLayout(grid)
        self.operation_grid=grid
        self.op_buttons=QButtonGroup(self); self.op_buttons.setExclusive(True)
        self.operation_buttons={}
        for i,(key,title) in enumerate(self.options):
            b=button(title,lambda checked=False,k=key:self.select_operation(k) if self.operation!=k else None); b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            self.op_buttons.addButton(b,i); self.operation_buttons[key]=b; grid.addWidget(b,i//4,i%4)
            b.ensurePolished()
        # Reserve four equal columns even when the last row has fewer buttons.
        minimum=max(b.minimumSizeHint().width() for b in self.operation_buttons.values())
        for col in range(4):
            grid.setColumnMinimumWidth(col,minimum); grid.setColumnStretch(col,1)
        self.input_note=label('','muted'); control_layout.addWidget(self.input_note)
        control_layout.addWidget(label('2. Choose your files','section'))
        self.drop=DropArea(controller.adapter.file_picker_hint); self.drop.received.connect(self.add_files); self.drop.pick.clicked.connect(self.pick_files); control_layout.addWidget(self.drop)
        row=QHBoxLayout(); self.count=label('FILES · 0','muted'); row.addWidget(self.count); row.addStretch()
        self.clear_button=button('Clear',self.clear_files); row.addWidget(self.clear_button); control_layout.addLayout(row)
        self.files=QListWidget(); self.files.setAccessibleName('Selected files'); self.files.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.files.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        control_layout.addWidget(self.files)
        self.selection_errors=QPlainTextEdit(); self.selection_errors.setReadOnly(True); self.selection_errors.setAccessibleName('File selection errors'); self.selection_errors.setMaximumHeight(58); self.selection_errors.hide(); control_layout.addWidget(self.selection_errors)
        if not self.system_contrast:
            self.selection_errors.setStyleSheet('color: #f0a19a;')
        control_layout.addWidget(label('3. Review options and save','section'))
        self.quality_row=QWidget(); q=QHBoxLayout(self.quality_row); q.setContentsMargins(0,0,0,0); q.addWidget(label('Quality'))
        self.quality=QSlider(Qt.Orientation.Horizontal); self.quality.setRange(1,100); self.quality.setAccessibleName('Quality'); q.addWidget(self.quality,1)
        self.quality_value=label(f'{self.quality.value()}%'); self.quality.valueChanged.connect(lambda v:self.quality_value.setText(f'{v}%')); q.addWidget(self.quality_value); control_layout.addWidget(self.quality_row)
        self.dpi_row=QWidget(); d=QHBoxLayout(self.dpi_row); d.setContentsMargins(0,0,0,0); d.addWidget(label('Rendering DPI'))
        self.dpi=QComboBox(); self.dpi.setMinimumHeight(36); self.dpi.addItems(['72','96','120','150','180','240']); self.dpi.setCurrentText('120'); self.dpi.setAccessibleName('Rendering resolution'); d.addWidget(self.dpi); d.addStretch(); control_layout.addWidget(self.dpi_row)
        self.report_row=QWidget(); r=QHBoxLayout(self.report_row); r.setContentsMargins(0,0,0,0); r.addWidget(label('Report'))
        self.report=QComboBox(); self.report.setMinimumHeight(36); self.report.addItems(['View on screen','Export as text (.txt)','Export as PDF (.pdf)']); self.report.setAccessibleName('Report format'); self.report.currentIndexChanged.connect(self.update_action); r.addWidget(self.report); r.addStretch(); control_layout.addWidget(self.report_row)
        self.option_note=label('','muted'); control_layout.addWidget(self.option_note)
        self.advanced=AdvancedOptions(); control_layout.addWidget(self.advanced)
        self.preview=LivePreview(self,pool); control_layout.addWidget(self.preview)
        self.advanced.changed.connect(self.preview.request)
        self.dpi.currentTextChanged.connect(self.preview.request)
        self.inspection=QPlainTextEdit(); self.inspection.setAccessibleName('File information report'); self.inspection.setReadOnly(True); self.inspection.setMinimumHeight(160); self.inspection.hide(); control_layout.addWidget(self.inspection)
        body.addStretch()
        # Keep transient warnings, status and action outside the scroll area.
        bar=QFrame(); bar.setObjectName('actionBar'); bar_layout=QVBoxLayout(bar); bar_layout.setContentsMargins(0,0,0,0); bar_layout.setSpacing(6); outer.addWidget(bar)
        self.folder_warning=label('','muted'); self.folder_warning.setAccessibleName('Save folder warning'); self.folder_warning.hide(); bar_layout.addWidget(self.folder_warning)
        self.status_row=QWidget(); status=QHBoxLayout(self.status_row); status.setContentsMargins(0,0,0,0); self.status_icon=label(''); status.addWidget(self.status_icon); self.notice=label(''); self.notice.setAccessibleName('Conversion status'); status.addWidget(self.notice,1)
        self.progress=QProgressBar(); self.progress.setAccessibleName('Conversion progress'); self.progress.setMinimumWidth(90); self.progress.hide(); status.addWidget(self.progress,1); self.status_row.hide(); bar_layout.addWidget(self.status_row)
        self.errors=QPlainTextEdit(); self.errors.setAccessibleName('Conversion errors'); self.errors.setReadOnly(True); self.errors.setMaximumHeight(74); self.errors.hide(); bar_layout.addWidget(self.errors)
        if not self.system_contrast:
            self.errors.setStyleSheet('color: #f0a19a;')
        bottom=QHBoxLayout(); bottom.addWidget(label('Original files are preserved','muted')); bottom.addStretch()
        self.run_button=button('Convert',self.run,True); bottom.addWidget(self.run_button); bar_layout.addLayout(bottom)
        self.select_operation(self.options[0][0]); self.refresh_settings(); self.refresh_files()

    def set_status(self,text,kind='neutral'):
        self.notice.setText(text)
        self.status_row.setVisible(bool(text) or not self.progress.isHidden())
        self.status_icon.setText({'success':'✓','error':'⚠','neutral':''}[kind])
        if not self.system_contrast:
            color={'success':'#75c8b7','error':'#f0a19a','neutral':'#adb0b6'}[kind]
            for widget in (self.status_icon,self.notice): widget.setStyleSheet(f'color: {color};')

    def refresh_destination(self):
        warning=self.controller.prefs.output_folder_warning()
        self.folder_warning.setText(warning or '')
        self.folder_warning.setVisible(bool(warning))

    def refresh_settings(self):
        if not self.options: return
        self.refresh_destination()
        self.quality.setValue(self.controller.prefs.image_quality)

    def select_operation(self,key):
        if self.busy or key not in self.operation_buttons: return
        previous=self.operation; self.operation=key
        self.operation_buttons[key].setChecked(True)
        if previous and input_kind(previous)!=input_kind(key): self.clear_files()
        elif key in SINGLE_PDF and len(self.paths)>1:
            self.paths=self.paths[:1]; self.refresh_files()
        self.clear_results(); self.set_status('')
        kind=input_kind(key)
        self.drop.prompt.setText({'image':'Drop images here','pdf':'Drop PDF files here','any':'Drop files here','either':'Drop images or PDF files here'}[kind])
        self.input_note.setText(('Choose single-frame images (MPO camera photos use the primary image). The original format and extension are preserved.' if key in ('compress_image','target','image_redact','clean_image') else 'Use any supported image type. Animated or multi-image files use the first frame only.') if kind=='image' else 'Choose one PDF to select its individual pages.' if key in SINGLE_PDF else '')
        self.dpi_row.setVisible(key in ('pdf:JPG','pdf:JPEG','pdf_compress','pdf_redact','clean_pdf'))
        self.report_row.setVisible(kind=='any')
        self.option_note.setText({'SVG':'Creates a self-contained SVG containing the original pixels, not editable vector paths.', 'combined':'Images become pages in the order they were added.', 'pdf:PNG':'Each page is saved as PNG, capped at 2400 px.'}.get(key,'Reports may contain private metadata. Exported files use your Settings output folder.' if kind=='any' else ''))
        self.update_quality()
        self.advanced.configure(key, ocr_engine=self.controller.adapter.ocr_engine)
        self.preview.request()
        self.update_action(); self.update_tab_order()

    def update_tab_order(self):
        controls=[*self.operation_buttons.values(),self.drop.pick,self.clear_button,self.files,self.quality,self.dpi,self.report]
        for key,(widget,_) in self.advanced.fields.items():
            if key=='x': controls.extend(self.advanced.rectangle_sliders.values())
            controls.append(widget)
        controls.extend(self.advanced.findChildren(QPushButton))
        controls.append(self.run_button)
        for first,second in zip(controls,controls[1:]):
            QWidget.setTabOrder(first,second)

    def update_action(self,*args):
        if not hasattr(self,'run_button') or self.operation is None: return
        text=dict(self.options)[self.operation]
        if input_kind(self.operation)=='any': text=('Inspect files','Export text report','Export PDF report')[self.report.currentIndex()]
        self.run_button.setText(text); self.run_button.setAccessibleName(text); self.run_button.setEnabled(bool(self.paths) and not self.busy)

    def pick_files(self):
        kind=input_kind(self.operation)
        ext=' '.join('*'+suffix for x,f in INPUT_EXTENSIONS.items() if f!='PDF' for suffix in (x,x.upper()))
        filters={'image':f'Images ({ext})','pdf':'PDF files (*.pdf *.PDF)','any':'All files (*)','either':f'Images and PDF ({ext} *.pdf *.PDF)'}[kind]
        try:
            start_folder = self.controller.prefs.initial_input_folder()
        except ValueError as exc:
            self.selection_errors.setPlainText(str(exc)); self.selection_errors.show()
            return
        options = {'options': QFileDialog.Option.DontResolveSymlinks} if windows_paths.is_windows() else {}
        if self.operation in SINGLE_PDF:
            file,_=QFileDialog.getOpenFileName(self,'Choose file',start_folder,filters,**options)
            if file: self.clear_files(); self.add_files((Path(file),))
        else:
            files,_=QFileDialog.getOpenFileNames(self,'Choose files',start_folder,filters,**options)
            if files: self.add_files(tuple(Path(p) for p in files))

    @Slot(object)
    def add_files(self,paths):
        if self.busy:
            log.info('WORKSPACE_QUEUE result=rejected reason=busy'); return
        if paths is None: self.selection_errors.setPlainText('Choose local files, not remote URLs.'); self.selection_errors.show(); return
        errors=[]; kind=input_kind(self.operation)
        seen = {windows_paths.selection_key(path) for path in self.paths}
        for p in paths:
            p=Path(p).absolute()
            if windows_paths.is_windows():
                try:
                    self.controller.adapter.validate_mounted_workspace_path(p)
                except ConversionError as exc:
                    errors.append(f'{p.name}: {exc}')
                    log.info('WORKSPACE_QUEUE file=%r result=rejected reason=windows_path_policy', p.name)
                    continue
            # Content and permissions are checked again before processing.
            fmt=INPUT_EXTENSIONS.get(p.suffix.lower())
            if kind=='image' and (not fmt or fmt=='PDF') or kind=='pdf' and fmt!='PDF' or kind=='either' and not fmt:
                errors.append(f'{p.name}: Choose a supported {kind.upper() if kind=="pdf" else kind} file.'); log.info('WORKSPACE_QUEUE file=%r result=rejected reason=unsupported_type',p.name); continue
            key = windows_paths.selection_key(p)
            if key in seen:
                log.info('WORKSPACE_QUEUE file=%r result=rejected reason=duplicate',p.name); continue
            if self.operation in SINGLE_PDF and self.paths:
                errors.append(f'{p.name}: Choose one PDF at a time.'); log.info('WORKSPACE_QUEUE file=%r result=rejected reason=single_pdf_only',p.name); continue
            self.paths.append(p)
            seen.add(key)
            log.info('WORKSPACE_QUEUE file=%r result=accepted reason=added_to_queue_pending_validation',p.name)
        self.selection_errors.setPlainText('\n'.join(errors)); self.selection_errors.setVisible(bool(errors)); self.refresh_files()

    def refresh_files(self):
        self.files.clear()
        for p in self.paths:
            item=QListWidgetItem(p.name); item.setToolTip(str(p)); self.files.addItem(item)
        # Use the styled row height, with an empty-list font-based fallback.
        self.files.ensurePolished()
        row_height=self.files.sizeHintForRow(0) if self.files.count() else self.files.fontMetrics().height()+10
        rows=max(2,min(5,self.files.count()))
        self.files.setFixedHeight(rows*max(1,row_height)+max(8,2*self.files.frameWidth())+2)
        self.count.setText(f'FILES · {len(self.paths)}'); self.update_action(); self.update_quality(); self.refresh_destination()
        if hasattr(self,'preview'): self.preview.request()

    def clear_files(self):
        self.paths=[]; self.selection_errors.clear(); self.selection_errors.hide(); self.refresh_files()
    def update_quality(self):
        if self.operation == 'compress_image':
            applicable = [p for p in self.paths if INPUT_EXTENSIONS.get(p.suffix.lower()) in QUALITY_FORMATS]
            self.quality_row.setVisible(bool(applicable))
            self.option_note.setText('Quality applies only to JPEG, WEBP, HEIC, HEIF and AVIF. Other formats use their own compression.' if applicable else 'Lossless optimization where supported; quality does not apply to these formats.')
        else:
            self.quality_row.setVisible(self.operation in (*QUALITY_FORMATS,'pdf:JPG','pdf:JPEG','pdf_compress'))

    def clear_results(self):
        self.set_status(''); self.errors.clear(); self.errors.hide(); self.selection_errors.clear(); self.selection_errors.hide()
        self.inspection.clear(); self.inspection.hide()

    def job_settings(self):
        return replace(self.controller.conversion_settings(),image_quality=self.quality.value(),pdf_dpi=int(self.dpi.currentText()))

    def run(self):
        if self.busy or not self.paths: return
        self.preview.timer.stop(); self.clear_results(); self.set_status(''); self.busy=True; self.controls.setEnabled(False); self.busy_changed.emit(True); self.update_action()
        self.progress.setRange(0,0 if len(self.paths)==1 else len(self.paths)); self.progress.setValue(0); self.progress.show(); self.set_status('Processing locally…'); self.refresh_destination()
        settings=self.job_settings()
        self.active_sources=tuple(self.paths)
        recognize = self.controller.adapter.recognize_text if self.controller.adapter.supports_ocr else None
        self.job=WorkspaceWorker(self.active_sources,self.operation,settings,('VIEW','TXT','PDF')[self.report.currentIndex()],self.controller.adapter.validate_mounted_workspace_path, options=self.advanced.values(), recognize=recognize)
        self.advanced.clear_password()
        self.job.signals.progress.connect(self.progress.setValue,Qt.ConnectionType.QueuedConnection)
        self.job.signals.finished.connect(self.finished,Qt.ConnectionType.QueuedConnection)
        try:
            self.pool.start(self.job)
        except Exception as exc:
            self.finished((JobResult('Workspace',friendly_error(exc),success=False),))

    @Slot(object)
    def finished(self,results):
        if not self.busy:
            return
        from ...core.workspace_jobs import summarize_results
        outputs=tuple(p for result in results for p in result.outputs)
        status, errors, completed = summarize_results(self.active_sources, results, inspection=self.operation in ('info','metadata') and self.report.currentIndex()==0)
        self.active_sources=()
        self.paths=[p for p in self.paths if windows_paths.source_key(p) not in completed]
        self.job=None; self.busy=False; self.controls.setEnabled(True); self.progress.hide(); self.busy_changed.emit(False); self.refresh_files()
        self.refresh_destination(); self.set_status(status,'error' if errors else 'success'); self.errors.setPlainText('\n'.join(errors)); self.errors.setVisible(bool(errors))
        if self.operation in ('info','metadata') and self.report.currentIndex()==0:
            report='\n\n'.join(result.name+'\n'+result.text for result in results if result.success)
            self.inspection.setPlainText(report); self.inspection.setVisible(bool(report))
        adapter, prefs = self.controller.adapter, self.controller.prefs
        if outputs and adapter.supports_desktop_integration and prefs.reveal_in_finder:
            self.reveal(outputs)
        report_errors = bool(errors) and adapter.workspace_error_notifications is True
        if adapter.supports_desktop_integration and prefs.notifications and (outputs or report_errors):
            title = 'LocalShift — workspace finished with errors' if report_errors else 'LocalShift — workspace complete'
            message = f'{status}\n{errors[0]}' if report_errors else status
            try:
                adapter.notify(title, message)
            except Exception:
                log.exception('Workspace notification failed')

    def reveal(self,paths):
        adapter = self.controller.adapter
        try:
            adapter.reveal_files(paths)
        except Exception:
            log.exception('Cannot reveal output')
            message = f'Cannot open the result in {adapter.file_manager_name}. Check that the file still exists.'
            self.errors.setPlainText('\n'.join(filter(None, (self.errors.toPlainText(), message))))
            self.errors.show()
