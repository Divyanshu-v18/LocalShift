"""Presentation-only workspace exclusion; no event monitoring or Qt imports."""
import logging

log = logging.getLogger(__name__)


def blocks_wheel(workspace, cursor, native_topmost=None):
    """Suppress only on a positive native hit; missing/failed checks fail open."""
    visible = minimized = topmost = None
    suppress = False
    reason = 'no_workspace'
    if workspace is None:
        visible = minimized = False
    try:
        if workspace is not None:
            visible = bool(workspace.isVisible())
            minimized = bool(workspace.isMinimized())
            if not visible:
                reason = 'workspace_hidden'
            elif minimized:
                reason = 'workspace_minimized'
            elif not workspace.rect().contains(workspace.mapFromGlobal(cursor)):
                reason = 'cursor_outside_workspace'
            elif native_topmost is None:
                reason = 'native_check_unavailable'
            else:
                hit = native_topmost(workspace, cursor)
                # A truthy mock or arbitrary integer is not a confirmed hit.
                if hit is True:
                    topmost, suppress, reason = True, True, 'workspace_topmost'
                elif hit is False:
                    topmost, reason = False, 'other_window_at_cursor'
                else:
                    reason = 'native_check_indeterminate'
    except Exception as exc:
        reason = 'native_or_geometry_error:' + type(exc).__name__
    def state(value):
        return 'unknown' if value is None else str(value).lower()
    try:
        point = (cursor.x(), cursor.y()) if hasattr(cursor, 'x') else tuple(cursor)
    except Exception:
        point = ('unknown', 'unknown')
    log.info('WORKSPACE_GUARD cursor=%s visible=%s minimized=%s topmost=%s result=%s reason=%s',
             point, state(visible), state(minimized), state(topmost),
             'suppress' if suppress else 'allow', reason)
    return suppress
