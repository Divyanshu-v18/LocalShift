"""macOS native adapter. No event injection, no general clipboard access.

Global mouse monitors and the drag pasteboard are best-effort signals; the Qt
widget remains the only authoritative drop destination. All callbacks run on
AppKit's main thread, with the Qt event loop supplying timers.
"""
import platform
if platform.system() != 'Darwin':
    raise ImportError('LocalShift macOS adapter requires Darwin.')

import logging
from pathlib import Path
from math import hypot
from uuid import uuid4
import objc
import AppKit as A
import Quartz as Q
from Foundation import NSObject, NSURL, NSBundle
from PySide6.QtCore import QTimer
from ..drag_session import PressTracker
from ..ui import theme
from .base import Accessibility, Platform

log = logging.getLogger(__name__)


class _TrayTarget(NSObject):
    @objc.IBAction
    def invoke_(self, sender):
        try:
            QTimer.singleShot(0, self.callbacks[sender.tag()])
        except Exception:
            log.exception('Tray action failed')


class MacPlatform(Platform):
    def __init__(self):
        self._app = A.NSApplication.sharedApplication()
        self._app.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)
        self._tracker = PressTracker()
        self._monitor = None
        self._timer = QTimer()
        self._timer.timeout.connect(self._tick)
        self._status_item = None
        self._tray_target = _TrayTarget.alloc().init()
        self._blur_panel = None
        self._blur_owner = None
        self._origin = None
        self._last_location = None
        self._motion = False
        self._running = False
        self._diagnose = False
        self._polling = False
        self._pb = A.NSPasteboard.pasteboardWithName_(getattr(A, 'NSPasteboardNameDrag', 'NSDragPboard'))
        self._notifications = None

    def accessibility(self):
        ws = A.NSWorkspace.sharedWorkspace()
        def query(selector):
            fn = getattr(ws, selector, None)
            try:
                return bool(fn()) if fn else False
            except Exception:
                log.exception('Accessibility setting read failed: %s', selector)
                return False
        return Accessibility(query('accessibilityDisplayShouldReduceTransparency'),
                             query('accessibilityDisplayShouldIncreaseContrast'),
                             query('accessibilityDisplayShouldReduceMotion'))

    def permissions(self):
        for label, selector in (('Input Monitoring', 'CGPreflightListenEventAccess'),
                                ('Accessibility', 'AXIsProcessTrusted')):
            fn = getattr(Q, selector, None)
            try:
                value = 'unknown (API unavailable)' if fn is None else ('granted' if fn() else 'not granted / may be restricted')
            except Exception as exc:
                value = f'unknown ({type(exc).__name__})'
            log.info('Permission preflight %s: %s; mouse-only monitoring may still work', label, value)

    def _count(self):
        return int(self._pb.changeCount())

    def _paths(self):
        # Strictly local file URLs; reject mixed or remote payloads.
        urls = self._pb.readObjectsForClasses_options_([NSURL], {A.NSPasteboardURLReadingFileURLsOnlyKey: True}) or []
        paths = []
        for url in urls:
            host = url.host()
            if not url.isFileURL() or (host and str(host).lower() != 'localhost') or not url.path():
                return ()
            path = Path(str(url.path()))
            if not path.is_absolute():
                return ()
            paths.append(path)
        return tuple(paths)

    def _held(self):
        return bool(A.NSEvent.pressedMouseButtons() & 1)

    @staticmethod
    def _location():
        point = A.NSEvent.mouseLocation()
        return float(point.x), float(point.y)

    def start_drag_watcher(self, on_candidate, on_release, *, polling=False, diagnose=False):
        self.stop_watcher()
        self._candidate_callback, self._release_callback = on_candidate, on_release
        self._polling, self._diagnose = polling, diagnose
        self._tracker.reset(self._count(), held=self._held())
        self._origin = self._last_location = None
        self._motion = False
        self._running = True
        mask = A.NSEventMaskLeftMouseDown | A.NSEventMaskLeftMouseDragged | A.NSEventMaskLeftMouseUp
        try:
            self._monitor = A.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mask, self._event)
        except Exception:
            log.exception('Global event monitor registration failed')
        log.info('Global event monitor registered=%s polling fallback=%s', self._monitor is not None, polling)
        self.permissions()
        # Even in event mode a heartbeat detects a lost mouse-up and late pasteboard
        # population after a seen drag event. Poll mode also discovers missing drags.
        self._timer.start(theme.WATCH_IDLE_MS)
        return self._monitor is not None

    def stop_watcher(self):
        self._running = False
        self._timer.stop()
        if self._monitor is not None:
            A.NSEvent.removeMonitor_(self._monitor)
            self._monitor = None

    def _down(self, count, location):
        if not self._tracker.pressed:
            self._tracker.down(count)
            self._origin = location
            self._motion = False
            self._timer.setInterval(theme.WATCH_DRAG_MS)
            log.debug('mouse down press=%s pasteboard=%s', self._tracker.press_id, count)

    def _release(self, count):
        press = self._tracker.up(count)
        self._motion = False
        self._origin = None
        self._timer.setInterval(theme.WATCH_IDLE_MS)
        if press is not None:
            log.debug('mouse up press=%s', press)
            self._release_callback(press)

    def _probe(self, count):
        if not self._motion or self._tracker.emitted or count == self._tracker.baseline:
            return
        paths = self._paths()
        log.debug('drag pasteboard changeCount=%s file URL count=%d', count, len(paths))
        # If source updates pasteboard during read, retry on the next observation.
        if self._count() != count:
            return
        candidate = self._tracker.candidate(count, paths)
        if candidate:
            self._candidate_callback(*candidate)

    def _event(self, event):
        if not self._running:
            return
        try:
            typ = event.type()
            count, loc = self._count(), self._location()
            if self._diagnose:
                log.debug('raw NSEvent type=%s timestamp=%.3f mouse=%s changeCount=%s', typ, event.timestamp(), loc, count)
            if typ == A.NSEventTypeLeftMouseDown:
                # Do not start a second press when the polling fallback saw it first.
                self._down(count, loc)
            elif typ == A.NSEventTypeLeftMouseUp:
                self._release(count)
            elif typ == A.NSEventTypeLeftMouseDragged:
                if not self._held():
                    return  # queued drag observation after physical release
                # Some drags deliver no down event; use last idle count conservatively.
                if not self._tracker.pressed:
                    baseline = self._tracker.baseline
                    self._down(count if baseline is None else baseline, loc)
                self._motion = True
                self._probe(count)
        except Exception:
            log.exception('Global event processing failed')

    def _tick(self):
        if not self._running:
            return
        try:
            count, loc, held = self._count(), self._location(), self._held()
            if self._diagnose and (held or self._tracker.pressed):
                log.debug('raw poll held=%s mouse=%s changeCount=%s', held, loc, count)
            if not held:
                self._release(count) if self._tracker.pressed else self._tracker.up(count)
            elif self._polling and not self._tracker.pressed:
                baseline = self._tracker.baseline
                self._down(count if baseline is None else baseline, loc)
                if self._last_location is not None:
                    self._origin = self._last_location
            if held and self._tracker.pressed:
                if self._polling and self._origin:
                    self._motion |= hypot(loc[0]-self._origin[0], loc[1]-self._origin[1]) >= theme.MOTION_THRESHOLD
                self._probe(count)
            self._last_location = loc
        except Exception:
            log.exception('Drag polling failed')

    @staticmethod
    def _native_window(widget):
        # Qt Cocoa WId is NSView*. Never reinterpret it as NSWindow*.
        view = objc.objc_object(c_void_p=int(widget.winId()))
        window = view.window()
        if window is None:
            raise RuntimeError('Qt native window not yet created')
        return window

    @staticmethod
    def _configure_window(window):
        flags = (A.NSWindowCollectionBehaviorCanJoinAllSpaces |
                 A.NSWindowCollectionBehaviorFullScreenAuxiliary |
                 A.NSWindowCollectionBehaviorStationary |
                 A.NSWindowCollectionBehaviorIgnoresCycle)
        window.setCollectionBehavior_(flags)
        window.setLevel_(A.NSFloatingWindowLevel)
        window.setHidesOnDeactivate_(False)
        if window.isKindOfClass_(A.NSPanel):
            window.setStyleMask_(window.styleMask() | A.NSWindowStyleMaskNonactivatingPanel)
            window.setBecomesKeyOnlyIfNeeded_(True)
            window.setFloatingPanel_(True)
        else:
            log.warning('Qt did not create an NSPanel; native nonactivation is not assured')

    def prepare_window(self, widget):
        self._configure_window(self._native_window(widget))

    def apply_blur(self, widget):
        """Separate mouse-transparent native panel behind Qt artwork.

        Avoid inserting an NSVisualEffectView on top of Qt's painted backing
        store. This native composition must be tested against real Finder drags.
        """
        self.hide_blur()
        if widget.theme.reduce_transparency or widget.theme.increase_contrast:
            log.debug('Blur disabled by accessibility preferences')
            return False
        owner = self._native_window(widget)
        frame = owner.frame()
        diameter = 2 * theme.BLUR_RADIUS
        rect = A.NSMakeRect(frame.origin.x+(frame.size.width-diameter)/2,
                           frame.origin.y+(frame.size.height-diameter)/2, diameter, diameter)
        panel = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, A.NSWindowStyleMaskBorderless | A.NSWindowStyleMaskNonactivatingPanel,
            A.NSBackingStoreBuffered, False)
        self._configure_window(panel)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(A.NSColor.clearColor())
        panel.setIgnoresMouseEvents_(True)
        panel.setHasShadow_(False)
        panel.setReleasedWhenClosed_(False)
        effect = A.NSVisualEffectView.alloc().initWithFrame_(A.NSMakeRect(0, 0, diameter, diameter))
        effect.setMaterial_(A.NSVisualEffectMaterialHUDWindow)
        effect.setBlendingMode_(A.NSVisualEffectBlendingModeBehindWindow)
        effect.setState_(A.NSVisualEffectStateActive)
        effect.setWantsLayer_(True)
        effect.layer().setCornerRadius_(theme.BLUR_RADIUS)
        effect.layer().setMasksToBounds_(True)
        panel.setContentView_(effect)
        self._blur_owner, self._blur_panel = owner, panel
        panel.setAlphaValue_(widget.get_opacity())
        owner.addChildWindow_ordered_(panel, A.NSWindowBelow)
        panel.orderWindow_relativeTo_(A.NSWindowBelow, owner.windowNumber())
        log.debug('Native blur view attached (visual result not verified by this log)')
        return True

    def blur_opacity(self, value):
        if self._blur_panel is not None:
            self._blur_panel.setAlphaValue_(max(0., min(1., float(value))))

    def hide_blur(self):
        if self._blur_panel is not None:
            panel, owner = self._blur_panel, self._blur_owner
            self._blur_panel = self._blur_owner = None
            try:
                if owner is not None:
                    owner.removeChildWindow_(panel)
            finally:
                panel.orderOut_(None)
                panel.close()

    def add_tray(self, actions):
        if self._status_item is None:
            self._status_item = A.NSStatusBar.systemStatusBar().statusItemWithLength_(A.NSVariableStatusItemLength)
            self._status_item.button().setTitle_('LocalShift')
        menu = A.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self._tray_target.callbacks = [action.callback for action in actions]
        for index, action in enumerate(actions):
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(action.title, 'invoke:', '')
            item.setTarget_(self._tray_target)
            item.setTag_(index)
            item.setEnabled_(action.enabled)
            if action.checked is not None:
                item.setState_(A.NSControlStateValueOn if action.checked else A.NSControlStateValueOff)
            menu.addItem_(item)
        self._status_item.setMenu_(menu)
        log.debug('Native tray menu configured')

    def notify(self, title, message):
        # Modern notification center requires an application bundle. The source
        # runner uses the older API on a best-effort basis; it may not display.
        message = message[:theme.NOTIFICATION_TEXT_LIMIT]
        bundle = NSBundle.mainBundle()
        if str(bundle.bundlePath()).endswith('.app') and bundle.bundleIdentifier():
            try:
                import UserNotifications as U
                center = U.UNUserNotificationCenter.currentNotificationCenter()
                self._notifications = center
                content = U.UNMutableNotificationContent.alloc().init()
                content.setTitle_(title)
                content.setBody_(message)
                request = U.UNNotificationRequest.requestWithIdentifier_content_trigger_(uuid4().hex, content, None)
                def delivered(error):
                    if error:
                        log.error('Notification submission failed: %s', error)
                    else:
                        log.info('Notification request accepted (delivery not confirmed)')
                def authorized(granted, error):
                    if granted:
                        center.addNotificationRequest_withCompletionHandler_(request, delivered)
                    else:
                        log.warning('Notification authorization denied or unavailable: %s', error)
                center.requestAuthorizationWithOptions_completionHandler_(U.UNAuthorizationOptionAlert, authorized)
                return
            except Exception:
                log.exception('Modern notification API unavailable; trying legacy API')
        legacy = getattr(A, 'NSUserNotification', None)
        legacy_center = getattr(A, 'NSUserNotificationCenter', None)
        if legacy is None or legacy_center is None:
            from Foundation import NSUserNotification as legacy, NSUserNotificationCenter as legacy_center
        note = legacy.alloc().init()
        note.setTitle_(title)
        note.setInformativeText_(message)
        legacy_center.defaultUserNotificationCenter().deliverNotification_(note)
        log.info('Legacy notification submitted; delivery not confirmed')

    def reveal_in_finder(self, paths):
        urls = [NSURL.fileURLWithPath_(str(p)) for p in paths]
        if urls:
            A.NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_(urls)

    def open_file(self, path):
        if not A.NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(path))):
            raise OSError('Could not open the log file.')

    def stop(self):
        self.stop_watcher()
        self.hide_blur()
        if self._status_item is not None:
            A.NSStatusBar.systemStatusBar().removeStatusItem_(self._status_item)
            self._status_item = None

    def activate_workspace(self):
        # Explicit tray action only. Never called from the drag watcher.
        self._app.activateIgnoringOtherApps_(True)

    def validate_workspace_path(self, path, directory=False):
        """Read URL resource flags before workspace jobs access data. Worker-safe."""
        import Foundation as F
        from ..core.errors import InvalidInputError, FileAccessError
        with objc.autorelease_pool():
            url = NSURL.fileURLWithPath_(str(path))
            keys = [F.NSURLVolumeIsLocalKey, F.NSURLIsUbiquitousItemKey,
                    F.NSURLIsAliasFileKey, F.NSURLIsSymbolicLinkKey,
                    F.NSURLIsDirectoryKey, F.NSURLIsRegularFileKey]
            values, error = url.resourceValuesForKeys_error_(keys, None)
            if values is None:
                raise FileAccessError('Cannot inspect local file or folder permissions.')
            if (not values.get(F.NSURLVolumeIsLocalKey, False)
                or values.get(F.NSURLIsUbiquitousItemKey, False)
                or values.get(F.NSURLIsAliasFileKey, False)
                or values.get(F.NSURLIsSymbolicLinkKey, False)
                or not values.get(F.NSURLIsDirectoryKey if directory else F.NSURLIsRegularFileKey, False)):
                raise InvalidInputError('Choose a regular local file or folder, not a link, remote volume or iCloud item.')

    def recognize_text(self, image_bytes: bytes) -> str:
        """Synchronous on-device Vision recognition, called by workspace worker."""
        try:
            import Vision as V
            from Foundation import NSData, NSDictionary
        except ImportError as exc:
            raise RuntimeError('Apple Vision OCR framework unavailable.') from exc
        with objc.autorelease_pool():
            data = NSData.dataWithBytes_length_(image_bytes, len(image_bytes))
            request = V.VNRecognizeTextRequest.alloc().init()
            request.setRecognitionLevel_(V.VNRequestTextRecognitionLevelAccurate)
            handler = V.VNImageRequestHandler.alloc().initWithData_options_(data, NSDictionary.dictionary())
            ok, error = handler.performRequests_error_([request], None)
            if not ok:
                raise RuntimeError('Apple Vision could not recognize this image.')
            lines = []
            for observation in request.results() or []:
                candidates = observation.topCandidates_(1)
                if candidates:
                    lines.append(str(candidates[0].string()))
            return '\n'.join(lines)

    def workspace_topmost_at_cursor(self, workspace, cursor) -> bool | None:
        """Read-only AppKit hit test; no drag monitor or event changes."""
        window = self._native_window(workspace)
        if not window.isVisible() or window.isMiniaturized():
            return None  # Qt and AppKit disagree; do not suppress.
        number = int(window.windowNumber())
        if number <= 0:
            return None
        # AppKit takes a bottom-left screen point. Sample it natively rather
        # than feeding the Qt top-left point to an AppKit hit-test.
        point = A.NSEvent.mouseLocation()
        screens = A.NSScreen.screens()
        if not screens:
            return None
        primary = screens[0].frame()
        qt_x = point.x - primary.origin.x
        qt_y = primary.origin.y + primary.size.height - point.y
        # The two samples may differ during a drag or with unusual Qt scaling.
        # Never suppress on a stale or mismatched cursor sample.
        if abs(qt_x - cursor.x()) > 1 or abs(qt_y - cursor.y()) > 1:
            return None
        hit = int(A.NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_(point, 0))
        if hit <= 0:
            return None
        return hit == number

    def validate_mounted_workspace_path(self, path, directory=False):
        """Check mounted filesystem paths; never request cloud downloads."""
        import Foundation as F
        import stat
        from ..core.errors import InvalidInputError, FileAccessError
        try:
            info = Path(path).lstat()
        except OSError as exc:
            raise FileAccessError('Cannot access this file or folder. Check that the drive is connected and permissions allow access.') from exc
        if getattr(info, 'st_flags', 0) & getattr(stat, 'SF_DATALESS', 0x40000000):
            raise InvalidInputError('Download the cloud item in Finder first.')
        with objc.autorelease_pool():
            url = NSURL.fileURLWithPath_(str(path))
            keys = [F.NSURLIsUbiquitousItemKey, F.NSURLIsAliasFileKey,
                    F.NSURLIsSymbolicLinkKey, F.NSURLIsDirectoryKey,
                    F.NSURLIsRegularFileKey]
            values, error = url.resourceValuesForKeys_error_(keys, None)
            if values is None:
                raise FileAccessError('Cannot inspect file or folder permissions.')
            if (values.get(F.NSURLIsAliasFileKey, False)
                or values.get(F.NSURLIsSymbolicLinkKey, False)
                or not values.get(F.NSURLIsDirectoryKey if directory else F.NSURLIsRegularFileKey, False)):
                raise InvalidInputError('Choose a regular file or folder, not a link or alias.')
            if not directory and values.get(F.NSURLIsUbiquitousItemKey, False):
                key = F.NSURLUbiquitousItemDownloadingStatusKey
                status, error = url.resourceValuesForKeys_error_([key], None)
                if status is None or status.get(key) not in (F.NSURLUbiquitousItemDownloadingStatusCurrent, F.NSURLUbiquitousItemDownloadingStatusDownloaded):
                    raise InvalidInputError('Download the cloud file in Finder first.')

    def current_modifier_flags(self) -> frozenset[str]:
        """Sample modifier state without registering a keyboard event monitor."""
        flags = int(A.NSEvent.modifierFlags())
        return frozenset(name for name, mask in (
            ('shift', A.NSEventModifierFlagShift),
            ('option', A.NSEventModifierFlagOption),
        ) if flags & int(mask))

    def drag_button_held(self) -> bool:
        """Prevent delayed presentation after physical mouse-up."""
        return self._held()
