"""A presentation-only gate for an already detected native file drag.

Waiting is deliberately outside DragSession: an unrequested drag never arms a
conversion or touches the radial widget. The native watcher owns press IDs.
"""
import logging

log = logging.getLogger(__name__)


class WheelTrigger:
    def __init__(self):
        self.pending = None
        self._last_press = -1
        self._last_decision = None

    def offer(self, press_id, paths, required, read_modifiers):
        if press_id <= self._last_press:
            return None
        self.cancel()
        self._last_press = press_id
        self.pending = (press_id, tuple(paths))
        return self.evaluate(required, read_modifiers)

    def evaluate(self, required, read_modifiers):
        if self.pending is None:
            return None
        if required == 'always':
            held = True
        else:
            try:
                flags = read_modifiers()
                held = required in ('shift', 'option') and required in flags
            except Exception:
                # Fail closed if the native modifier state cannot be read.
                held = False
        decision = (required, held)
        # Log one line per decision/change, not identical timer heartbeats.
        if decision != self._last_decision:
            log.info('WHEEL_TRIGGER required=%s held=%s result=%s',
                     required, str(held).lower(), 'show' if held else 'ignore')
            self._last_decision = decision
        if not held:
            return None
        candidate = self.pending
        self.cancel()
        return candidate

    def release(self, press_id):
        if self.pending is not None and self.pending[0] == press_id:
            self.cancel()

    def cancel(self):
        self.pending = None
        self._last_decision = None
