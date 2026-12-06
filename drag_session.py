"""Pure state machine: a candidate is never authority to convert a file."""
from dataclasses import dataclass
from enum import Enum, auto
import logging
from pathlib import Path
from uuid import uuid4

log = logging.getLogger(__name__)


class State(Enum):
    IDLE = auto()
    DRAG_DETECTED = auto()
    WHEEL_SHOWN = auto()
    DROPPED = auto()
    CONVERTING = auto()
    DONE = auto()
    CANCELLED = auto()


@dataclass(frozen=True)
class Session:
    id: str
    press_id: int
    paths: tuple[Path, ...]
    targets: tuple[str, ...]


class DragSession:
    def __init__(self):
        self.state = State.IDLE
        self.current = None
        self._last_press = -1

    def _transition(self, state):
        log.debug('state %s -> %s session=%s', self.state.name, state.name,
                  self.current.id if self.current else '-')
        self.state = state

    def begin(self, press_id, paths, targets):
        if self.state is not State.IDLE or press_id <= self._last_press:
            return None
        self._last_press = press_id
        if not paths or not targets:
            return None
        self.current = Session(uuid4().hex, press_id, tuple(paths), tuple(targets))
        self._transition(State.DRAG_DETECTED)
        return self.current

    def shown(self, sid):
        if self._is(sid, State.DRAG_DETECTED):
            self._transition(State.WHEEL_SHOWN)
            return True
        return False

    def _is(self, sid, *states):
        return self.current is not None and self.current.id == sid and self.state in states

    def drop(self, sid, paths, target):
        if not self._is(sid, State.WHEEL_SHOWN):
            return False
        if sorted(paths) != sorted(self.current.paths) or target not in self.current.targets:
            return False
        self._transition(State.DROPPED)
        return True

    def converting(self, sid):
        if self._is(sid, State.DROPPED):
            self._transition(State.CONVERTING)
            return True
        return False

    def cancel(self, sid):
        if self._is(sid, State.DRAG_DETECTED, State.WHEEL_SHOWN):
            self._transition(State.CANCELLED)
            self._reset()
            return True
        return False

    def finish(self, sid, *, error=False):
        if self._is(sid, State.CONVERTING, State.DROPPED):
            self._transition(State.DONE)
            if error:
                log.error('session completed with errors session=%s', sid)
            self._reset()
            return True
        return False

    def _reset(self):
        self._transition(State.IDLE)
        self.current = None


class PressTracker:
    """Deduplicate monitor + polling observations; do not reuse stale pasteboard data.

    IDs are monotonic for the lifetime of the adapter, including watcher restarts.
    One candidate per physical press, even if Qt rejects or cancels that candidate.
    """
    def __init__(self):
        self.press_id = 0
        self.pressed = False
        self.emitted = False
        self.baseline = None

    def reset(self, count, *, held=False):
        self.pressed = held
        self.emitted = held  # starting mid-press must not resurrect a stale drag
        self.baseline = count
        if held:
            self.press_id += 1

    def down(self, count):
        if not self.pressed:
            self.press_id += 1
            self.pressed = True
            self.emitted = False
            self.baseline = count
        return self.press_id

    def candidate(self, count, paths):
        if not self.pressed or self.emitted or count == self.baseline or not paths:
            return None
        self.emitted = True
        return self.press_id, tuple(paths)

    def up(self, count):
        result = self.press_id if self.pressed else None
        self.pressed = False
        self.emitted = False
        self.baseline = count
        return result
