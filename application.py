"""Qt orchestration; platform-specific calls use the injected native adapter."""
import logging
from pathlib import Path
import sys
from PySide6.QtCore import QObject, QThreadPool, QTimer, Qt, Slot
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QFileDialog, QDialog, QDialogButtonBox, QFormLayout,
                               QCheckBox, QComboBox, QSpinBox, QRadioButton, QButtonGroup,
                               QLabel, QPushButton, QWidget, QHBoxLayout, QVBoxLayout, QMessageBox,
                               QTextBrowser)
from .core.formats import capabilities
from .core.errors import ConversionError
from .drag_session import DragSession, State
from .wheel_trigger import WheelTrigger
from .file_selection import describe_files
from .positioning import clamp_wheel
from .preferences import Preferences, folder_available, picker_start_folder, validate_output_folder, validate_input_folder
from .presentation import tray_actions, present_result
from .ui.radial_menu import RadialMenu
from .ui.worker import ConversionWorker, BatchResult
from .ui import theme
from .main import log_path
from .storage_paths import is_windows

log = logging.getLogger(__name__)


class Application(QObject):
    def __init__(self, app, adapter, *, diagnose=False, prefs=None, preference_path=None):
        super().__init__(app)
        self.app, self.adapter, self.diagnose = app, adapter, diagnose
        self.preference_path = preference_path
        self.prefs = prefs if prefs is not None else Preferences.load(preference_path)
        self.session = DragSession()
        self.wheel = None
        if adapter.supports_drag_wheel:
            self.wheel = RadialMenu(require_candidate=True)
            self.wheel.conversion_requested.connect(self._drop)
            self.wheel.drag_cancelled.connect(self._cancel)
            self.wheel.dismissed.connect(self._hide)
            self.wheel.status_changed.connect(self._status)
            self.wheel.opacity_changed.connect(self._blur_opacity)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.job = None
        self.job_session = None
        self._last_status = self.prefs.output_folder_warning() or 'Ready'
        self._quitting = False
        self._dialog_open = False
        self._closed = False
        self.workspace = None
        self.workspace_only = False
        self._release_timer = QTimer(self)
        self._release_timer.setSingleShot(True)
        self._release_timer.timeout.connect(self._release_expired)
        self._release_session = None
        self._trigger = WheelTrigger()
        self._trigger_timer = QTimer(self)
        self._trigger_timer.setInterval(50)
        self._trigger_timer.timeout.connect(self._check_waiting_trigger)

    def start(self):
        caps = capabilities()  # Warm cache, no encoder probe in drag events.
        log.info('Available encoders: %s', ', '.join(k for k,v in caps.items() if v.can_write))
        if self._refresh_tray() is False:
            self.workspace_only = True
            log.info('System tray unavailable; opening Workspace')
            self.open_workspace()
        wheel_enabled = self.adapter.supports_drag_wheel and self.prefs.wheel_enabled
        if self.adapter.supports_drag_wheel and (wheel_enabled or self.diagnose):
            self._start_watcher()
        elif self.diagnose:
            log.info('Global drag diagnostics are unavailable on this platform')
        log.info('state IDLE; drag wheel enabled=%s', wheel_enabled)

    def _start_watcher(self):
        try:
            registered = self.adapter.start_drag_watcher(self._candidate, self._release,
                               polling=self.prefs.polling_fallback, diagnose=self.diagnose)
        except Exception:
            log.exception('Drag watcher could not start')
            self._status('Drag watcher unavailable. See the log.')
            return
        if not registered and not self.prefs.polling_fallback:
            self._status('Global monitor unavailable. Enable polling fallback in Settings.')

    def _refresh_tray(self):
        callbacks = {'toggle': self.toggle, 'folder': self.choose_folder,
                     'settings': self.edit_settings, 'log': self.open_log, 'quit': self.quit,
                     'workspace': self.open_workspace}
        from .platform.base import TrayAction
        actions = tray_actions(self.prefs, callbacks, drag_wheel=self.adapter.supports_drag_wheel,
                               open_log=self.adapter.tray_log_action is True)
        # Status is visible even when native notifications are disabled or denied.
        actions = (TrayAction(self._last_status[:180], lambda: None, enabled=False), *actions)
        try:
            return self.adapter.add_tray(actions)
        except Exception:
            log.exception('Tray refresh failed')
            raise

    def _status(self, message):
        self._last_status = message
        log.info('status: %s', message)
        if self.workspace_only or self._closed:
            return
        try:
            self._refresh_tray()
        except Exception:
            log.exception('Could not update status menu')

    def _apply_accessibility(self):
        a = self.adapter.accessibility()
        motion = a.reduce_motion if self.prefs.reduce_motion_override is None else self.prefs.reduce_motion_override
        self.wheel.theme = theme.Theme(motion, a.reduce_transparency, a.increase_contrast)
        log.debug('accessibility motion=%s transparency=%s contrast=%s', motion, a.reduce_transparency, a.increase_contrast)

    def _candidate(self, press_id, paths):
        if not self.adapter.supports_drag_wheel or not self.prefs.wheel_enabled or self._quitting or self._closed or self._dialog_open or self.session.state is not State.IDLE:
            return
        candidate = self._trigger.offer(press_id, paths, self.prefs.wheel_trigger,
                                        self.adapter.current_modifier_flags)
        self._dispatch_trigger(candidate)

    def _dispatch_trigger(self, candidate):
        if self._trigger.pending is not None:
            if not self._trigger_timer.isActive():
                self._trigger_timer.start()
        else:
            self._trigger_timer.stop()
        if candidate is not None:
            self._present_candidate(*candidate)

    def _check_waiting_trigger(self):
        if (self._trigger.pending is None or not self.prefs.wheel_enabled or
                self._quitting or self._dialog_open or self._closed or
                self.session.state is not State.IDLE):
            self._clear_trigger()
            return
        try:
            held = self.adapter.drag_button_held()
        except Exception:
            held = False
        if held is not True:
            self._clear_trigger()
            return
        candidate = self._trigger.evaluate(self.prefs.wheel_trigger,
                                           self.adapter.current_modifier_flags)
        self._dispatch_trigger(candidate)

    def _clear_trigger(self):
        self._trigger.cancel()
        self._trigger_timer.stop()

    def _present_candidate(self, press_id, paths):
        # Workspace drop target takes precedence; do not alter drag detection.
        from .ui.workspace.guard import blocks_wheel
        if blocks_wheel(self.workspace, QCursor.pos(),
                        getattr(self.adapter, 'workspace_topmost_at_cursor', None)):
            return
        try:
            formats, title, kind = describe_files(paths)
        except (OSError, ValueError, ConversionError) as exc:
            self._status(str(exc))
            if self.prefs.notifications:
                try:
                    self.adapter.notify('LocalShift — cannot convert', str(exc))
                except Exception:
                    log.exception('Rejection notification failed')
            return
        s = self.session.begin(press_id, paths, formats)
        if s is None:
            return
        try:
            self._apply_accessibility()
            # A prior fade may still be running; stop it before positioning again.
            self.wheel.prepare_candidate(paths, formats, title, kind)
            cursor = QCursor.pos()
            screen = self.app.screenAt(cursor) or self.app.primaryScreen()
            if screen is None:
                raise RuntimeError('No screen available for radial wheel')
            rect = screen.availableGeometry()
            x, y = clamp_wheel((cursor.x(), cursor.y()), (rect.x(),rect.y(),rect.width(),rect.height()),
                               (self.wheel.width(),self.wheel.height()))
            self.wheel.move(x,y)
            try:
                self.adapter.prepare_window(self.wheel)
            except Exception:
                log.exception('Native window not available before show; retrying after Qt show')
            self.session.shown(s.id)
            self.wheel.show()
            # Qt may update native flags on show; restore the intended behavior.
            try:
                self.adapter.prepare_window(self.wheel)
            except Exception:
                log.exception('Native window configuration failed; Qt flags remain active')
            try:
                self.adapter.apply_blur(self.wheel)
            except Exception:
                log.exception('Native blur failed; retaining translucent Qt fallback')
            self.wheel.appear()
            log.info('wheel shown session=%s screen=%s position=(%d,%d) formats=%s', s.id, screen.name(), x,y,','.join(formats))
        except Exception:
            log.exception('Wheel presentation failed')
            self._cancel()
            self._status('Could not show drag wheel. See the log.')

    def _release(self, press_id):
        self._trigger.release(press_id)
        if self._trigger.pending is None:
            self._trigger_timer.stop()
        s = self.session.current
        if s and s.press_id == press_id and self.session.state in (State.DRAG_DETECTED, State.WHEEL_SHOWN):
            # Mouse-up can arrive before Qt's authoritative drop event.
            self._release_session = s.id
            self._release_timer.start(theme.RELEASE_GRACE_MS)

    def _release_expired(self):
        sid, self._release_session = self._release_session, None
        s = self.session.current
        if s and s.id == sid:
            self._cancel()

    def _clear_release(self):
        self._release_timer.stop()
        self._release_session = None

    @Slot()
    def _cancel(self):
        self._clear_trigger()
        s = self.session.current
        if s and self.session.cancel(s.id):
            self._clear_release()
            if self.wheel.isVisible():
                self.wheel.cancel_drag()
            else:
                self._hide()

    @Slot(float)
    def _blur_opacity(self, value):
        try:
            self.adapter.blur_opacity(value)
        except Exception:
            log.exception('Blur opacity update failed')

    @Slot()
    def _hide(self):
        try:
            self.adapter.hide_blur()
        except Exception:
            log.exception('Blur cleanup failed')
        self.wheel.hide()

    @Slot(object, str)
    def _drop(self, paths, target):
        s = self.session.current
        if not s or not self.session.drop(s.id, paths, target):
            log.warning('Qt drop rejected by session guard')
            self.wheel.set_busy(False)
            self._cancel()
            return
        self._clear_release()
        self.session.converting(s.id)
        self.job_session = s.id
        try:
            self.job = ConversionWorker(paths, target, self.prefs.converter_settings(), session_id=s.id)
            self.job.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
            self.pool.start(self.job)
        except Exception as exc:
            log.exception('Could not start conversion worker')
            self._finished(BatchResult((), (f'Could not start conversion: {exc}',), s.id))

    @Slot(object)
    def _finished(self, result):
        sid = result.session_id
        if sid != self.job_session or not self.session.finish(sid, error=bool(result.errors)):
            log.warning('Ignored stale completion callback')
            return
        self.job = self.job_session = None
        self.wheel.set_busy(False)
        self._status(present_result(self.adapter, self.prefs, result))
        if self._quitting:
            self.app.quit()

    def conversion_settings(self):
        warning = self.prefs.output_folder_warning()
        if warning:
            self._status(warning)
        return self.prefs.converter_settings()

    def _save(self, new):
        try:
            if new.output_folder and new.output_folder != self.prefs.output_folder:
                new = new.updated(output_folder=validate_output_folder(new.output_folder))
            new.save(self.preference_path)
        except (OSError, ValueError) as exc:
            log.exception('Could not save settings')
            self._status(str(exc) if isinstance(exc, ValueError) else 'Could not save settings. Check folder permissions.')
            return False
        old, self.prefs = self.prefs, new
        if old.wheel_trigger != new.wheel_trigger:
            self._clear_trigger()
        if self.adapter.supports_drag_wheel and (
                old.wheel_enabled != new.wheel_enabled or old.polling_fallback != new.polling_fallback):
            self._cancel()
            self.adapter.stop_watcher()
            if new.wheel_enabled or self.diagnose:
                self._start_watcher()
        self._status('Settings saved.')
        if self.workspace is not None and self.workspace.current is not None and not self.workspace.current.busy:
            self.workspace.current.refresh_settings()
        return True

    def toggle(self):
        self._save(self.prefs.updated(wheel_enabled=not self.prefs.wheel_enabled))

    def _pick_folder(self, parent, title, start):
        if is_windows():
            try:
                start = picker_start_folder(start)
            except ValueError as exc:
                QMessageBox.warning(parent, title, str(exc))
                return ''
            return QFileDialog.getExistingDirectory(
                parent, title, start, QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks)
        return QFileDialog.getExistingDirectory(parent, title, start or str(Path.home()))

    def choose_folder(self):
        self._cancel()
        self._dialog_open = True
        try:
            folder = self._pick_folder(None, 'LocalShift output folder', self.prefs.output_folder)
            if folder:
                try: folder = validate_output_folder(folder)
                except ValueError as exc:
                    QMessageBox.warning(None, 'Save location', str(exc)); return
                if not self._save(self.prefs.updated(output_folder=folder)):
                    QMessageBox.warning(None, 'Save location', self._last_status)
        finally:
            self._dialog_open = False

    def edit_settings(self):
        self._cancel()
        self._dialog_open = True
        try:
            dialog = QDialog()
            dialog.setWindowTitle('LocalShift Settings')
            layout = QFormLayout(dialog)
            quality = QSpinBox(); quality.setRange(1,100); quality.setValue(self.prefs.image_quality)
            layout.addRow('Image quality', quality)
            controls = {}
            file_manager = self.adapter.file_manager_name
            checkbox_rows = (
                ('wheel_enabled', 'Enable drag wheel', self.adapter.supports_drag_wheel),
                ('reveal_in_finder', f'Reveal in {file_manager}', self.adapter.supports_desktop_integration),
                ('notifications', 'Completion notifications', self.adapter.supports_desktop_integration),
                ('polling_fallback', 'Mouse polling fallback', self.adapter.supports_drag_wheel),
            )
            for key, label, supported in checkbox_rows:
                if not supported:
                    continue
                control = QCheckBox(); control.setChecked(getattr(self.prefs,key)); controls[key] = control
                layout.addRow(label,control)
            trigger_buttons = {}
            if self.adapter.supports_drag_wheel:
                trigger_box = QWidget(); trigger_layout = QVBoxLayout(trigger_box)
                trigger_layout.setContentsMargins(0,0,0,0)
                trigger_choices = QButtonGroup(trigger_box)
                for value, title in (
                    ('shift', 'Hold Shift while dragging (recommended)'),
                    ('option', 'Hold Option while dragging'),
                    ('always', 'Always show when I drag files'),
                ):
                    control = QRadioButton(title); trigger_choices.addButton(control)
                    control.setChecked(value == self.prefs.wheel_trigger)
                    trigger_buttons[value] = control; trigger_layout.addWidget(control)
                layout.addRow('Drag wheel', trigger_box)
            location = QWidget(); location_layout = QVBoxLayout(location)
            location_layout.setContentsMargins(0,0,0,0)
            beside = QRadioButton('Beside the original file')
            custom = QRadioButton('Always save to this folder')
            choices = QButtonGroup(location); choices.addButton(beside); choices.addButton(custom)
            chosen = [self.prefs.output_folder]
            beside.setChecked(not chosen[0] or bool(self.prefs.output_folder_warning()))
            custom.setChecked(not beside.isChecked())
            location_layout.addWidget(beside); location_layout.addWidget(custom)
            path_label = QLabel(chosen[0] or 'No folder selected'); path_label.setWordWrap(True)
            path_label.setTextFormat(Qt.TextFormat.PlainText); path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            location_layout.addWidget(path_label)
            warning = self.prefs.output_folder_warning()
            if warning:
                note = QLabel(warning); note.setWordWrap(True); location_layout.addWidget(note)
            row = QHBoxLayout(); pick = QPushButton('Choose folder…'); show = QPushButton(f'Show in {file_manager}')
            row.addWidget(pick); row.addWidget(show); location_layout.addLayout(row)
            show.setVisible(bool(self.adapter.supports_desktop_integration))
            def choose():
                folder = self._pick_folder(dialog, 'LocalShift output folder', chosen[0])
                if folder:
                    try: chosen[0] = validate_output_folder(folder)
                    except ValueError as exc:
                        QMessageBox.warning(dialog, 'Save location', str(exc)); return
                    path_label.setText(chosen[0]); custom.setChecked(True); show.setEnabled(True)
            def reveal_folder():
                try:
                    if not folder_available(chosen[0]):
                        raise ValueError('Folder unavailable')
                    self.adapter.open_file(Path(chosen[0]))
                except Exception:
                    log.exception('Could not open output folder')
                    QMessageBox.warning(dialog, 'Save location', 'The folder could not be opened. Check that it still exists.')
            pick.clicked.connect(choose); show.clicked.connect(reveal_folder)
            show.setEnabled(folder_available(chosen[0]))
            privacy = QLabel(self.adapter.folder_privacy_note); privacy.setWordWrap(True); location_layout.addWidget(privacy)
            layout.addRow('Save location', location)

            input_location = QWidget(); input_layout = QVBoxLayout(input_location)
            input_layout.setContentsMargins(0,0,0,0)
            home_input = QRadioButton('Open home folder')
            custom_input = QRadioButton('Always open this folder')
            input_choices = QButtonGroup(input_location)
            input_choices.addButton(home_input); input_choices.addButton(custom_input)
            input_chosen = [self.prefs.input_folder]
            home_input.setChecked(not input_chosen[0]); custom_input.setChecked(bool(input_chosen[0]))
            input_layout.addWidget(home_input); input_layout.addWidget(custom_input)
            input_path = QLabel(input_chosen[0] or 'No folder selected')
            input_path.setWordWrap(True); input_path.setTextFormat(Qt.TextFormat.PlainText)
            input_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            input_layout.addWidget(input_path)
            input_row = QHBoxLayout()
            input_pick = QPushButton('Choose folder…'); input_show = QPushButton(f'Show in {file_manager}')
            input_pick.setAccessibleName('Choose input folder'); input_show.setAccessibleName(f'Show input folder in {file_manager}')
            input_row.addWidget(input_pick); input_row.addWidget(input_show); input_layout.addLayout(input_row)
            input_show.setVisible(bool(self.adapter.supports_desktop_integration))

            def choose_input():
                start = input_chosen[0]
                if not is_windows() and not folder_available(start): start = str(Path.home())
                selected = self._pick_folder(dialog, 'LocalShift input folder', start)
                if selected:
                    try: input_chosen[0] = validate_input_folder(selected)
                    except ValueError as exc:
                        QMessageBox.warning(dialog, 'Input location', str(exc)); return
                    except OSError:
                        QMessageBox.warning(dialog, 'Input location', 'Choose an existing folder that you can read.'); return
                    input_path.setText(input_chosen[0]); custom_input.setChecked(True); input_show.setEnabled(True)

            def reveal_input():
                try:
                    if not input_chosen[0]: raise ValueError('No folder selected')
                    self.adapter.open_file(Path(validate_input_folder(input_chosen[0])))
                except Exception:
                    log.exception('Could not open input folder')
                    QMessageBox.warning(dialog, 'Input location', 'The folder could not be opened. Check that it still exists.')

            input_pick.clicked.connect(choose_input); input_show.clicked.connect(reveal_input)
            input_show.setEnabled(folder_available(input_chosen[0]))
            layout.addRow('Input location', input_location)
            if self.adapter.supports_drag_wheel:
                motion = QComboBox(); motion.addItems(['Follow macOS','Reduce motion','Allow motion'])
                motion.setCurrentIndex((None, True, False).index(self.prefs.reduce_motion_override))
                layout.addRow('Animation', motion)
            licences = QWidget(); licence_layout = QVBoxLayout(licences)
            licence_layout.setContentsMargins(0, 0, 0, 0)
            licence_note = QLabel('LocalShift 0.5.0 · GNU Affero General Public License v3.0.\n'
                                  'Copyright ownership confirmation is pending; see COPYRIGHT.md.\n'
                                  'Provided without warranty. You may redistribute under the AGPL; '
                                  'the licence text and source are available in the source repository.\n'
                                  '<a href="https://github.com/Divyanshu-v18/LocalShift">LocalShift source repository</a>')
            licence_note.setWordWrap(True)
            licence_note.setOpenExternalLinks(True)
            licence_layout.addWidget(licence_note)
            licence_buttons = QHBoxLayout()
            view_agpl = QPushButton('View AGPL Licence…')
            view_third_party = QPushButton('Third-party Licences…')
            view_agpl.setAccessibleName('View GNU Affero General Public License')
            view_third_party.setAccessibleName('View third-party licences')
            licence_buttons.addWidget(view_agpl); licence_buttons.addWidget(view_third_party)
            licence_layout.addLayout(licence_buttons)
            layout.addRow('Licences', licences)

            def show_licence(filename, title):
                candidates = (
                    Path(__file__).resolve().parent / 'legal' / filename,
                    Path(__file__).resolve().parent.parent / 'legal' / filename,
                    Path(sys.executable).resolve().parent.parent / 'Resources' / 'legal' / filename,
                )
                document = next((candidate for candidate in candidates if candidate.is_file()), candidates[0])
                try:
                    content = document.read_text(encoding='utf-8')
                except OSError:
                    content = 'Licence document is unavailable in this application build.'
                viewer = QDialog(dialog); viewer.setWindowTitle(title); viewer.resize(720, 560)
                viewer_layout = QVBoxLayout(viewer)
                text = QTextBrowser(viewer); text.setPlainText(content)
                text.setAccessibleName(title); viewer_layout.addWidget(text)
                close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
                close.rejected.connect(viewer.reject); close.accepted.connect(viewer.accept)
                viewer_layout.addWidget(close); viewer.exec()

            view_agpl.clicked.connect(lambda: show_licence('AGPL-3.0.txt', 'GNU AGPL v3.0'))
            view_third_party.clicked.connect(lambda: show_licence('../THIRD_PARTY_NOTICES.md', 'Third-party licence notices'))
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            def accept_settings():
                folder = chosen[0] if custom.isChecked() else None
                if custom.isChecked():
                    try:
                        if not folder: raise ValueError('Choose a folder first.')
                        folder = validate_output_folder(folder)
                    except ValueError as exc:
                        QMessageBox.warning(dialog, 'Save location', str(exc)); return
                input_folder = input_chosen[0] if custom_input.isChecked() else None
                if custom_input.isChecked():
                    try:
                        if not input_folder: raise ValueError('Choose an input folder first.')
                        input_folder = validate_input_folder(input_folder)
                    except (OSError, ValueError):
                        QMessageBox.warning(dialog, 'Input location', 'Choose an existing folder that you can read.'); return
                changes = {k: v.isChecked() for k,v in controls.items()}
                if self.adapter.supports_drag_wheel:
                    changes['wheel_trigger'] = next(k for k,v in trigger_buttons.items() if v.isChecked())
                    changes['reduce_motion_override'] = (None, True, False)[motion.currentIndex()]
                if self._save(self.prefs.updated(**changes, image_quality=quality.value(),
                    output_folder=folder, input_folder=input_folder)):
                    dialog.accept()
                else:
                    QMessageBox.warning(dialog, 'LocalShift Settings', self._last_status)
            buttons.accepted.connect(accept_settings); buttons.rejected.connect(dialog.reject); layout.addRow(buttons)
            dialog.exec()
        finally:
            self._dialog_open = False

    def open_workspace(self):
        """Open from the tray or at startup when the tray is unavailable."""
        if self._quitting:
            return
        from .ui.workspace.window import WorkspaceWindow
        if self.workspace is None:
            self.workspace = WorkspaceWindow(self)
        if self.workspace.current:
            self.workspace.current.refresh_settings()
        self.workspace.showNormal()
        try:
            self.adapter.activate_workspace()
        except Exception:
            log.warning('Native Workspace activation failed; requesting focus through Qt', exc_info=True)
        self.workspace.raise_()
        self.workspace.activateWindow()

    def open_log(self):
        try:
            self.adapter.open_file(log_path())
        except Exception as exc:
            self._status(f'Cannot open log: {exc}')

    def quit(self):
        if self._closed:
            return
        if not self._quitting:
            self._quitting = True
            self._cancel()
            self.adapter.stop_watcher()
        page = self.workspace.current if self.workspace is not None else None
        if self.job is not None or (self.adapter.workspace_quit_action is True and page is not None and page.busy):
            self._status('Finishing current conversion before quitting.')
            return
        self.app.quit()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self._clear_trigger()
        self._clear_release()
        self.adapter.stop()
        if self.wheel is not None:
            self.wheel.hide()
        self.pool.waitForDone()
        if self.workspace is not None:
            self.workspace.shutdown()
