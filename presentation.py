"""Platform-independent tray actions and completion policy; mockable without Qt."""
import logging
from .platform.base import TrayAction

log = logging.getLogger(__name__)


def tray_actions(prefs, callbacks, *, drag_wheel=True, open_log=False):
    workspace = (TrayAction('Open LocalShift', callbacks['workspace']),) if 'workspace' in callbacks else ()
    wheel = (TrayAction('Enable drag wheel', callbacks['toggle'], prefs.wheel_enabled),) if drag_wheel else ()
    log_action = (TrayAction('Open Log', callbacks['log']),) if open_log else ()
    return (*workspace, *wheel,
        TrayAction('Settings', callbacks['settings']),
        *log_action,
        TrayAction('Quit', callbacks['quit']),
    )


def present_result(platform, prefs, result):
    message = f'{len(result.outputs)} file(s) created.'
    if result.errors:
        message += f' {len(result.errors)} error(s): ' + '; '.join(result.errors)
    warning = prefs.output_folder_warning()
    if warning:
        message += ' ' + warning
    if prefs.notifications:
        try:
            platform.notify('LocalShift — conversion ' + ('finished with errors' if result.errors else 'complete'), message)
        except Exception:
            log.exception('Native notification failed')
    if prefs.reveal_in_finder and result.outputs:
        try:
            platform.reveal_files(result.outputs)
        except Exception:
            log.exception('File-manager reveal failed')
    return message
