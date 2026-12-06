"""Platform-independent tray actions and completion policy; mockable without Qt."""
import logging
from .platform.base import TrayAction

log = logging.getLogger(__name__)


def tray_actions(prefs, callbacks):
    workspace = (TrayAction('Open LocalShift', callbacks['workspace']),) if 'workspace' in callbacks else ()
    return (*workspace,
        TrayAction('Enable drag wheel', callbacks['toggle'], prefs.wheel_enabled),
        TrayAction('Output folder…', callbacks['folder']),
        TrayAction('Settings…', callbacks['settings']),
        TrayAction('Open log', callbacks['log']),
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
            platform.reveal_in_finder(result.outputs)
        except Exception:
            log.exception('Reveal in Finder failed')
    return message
