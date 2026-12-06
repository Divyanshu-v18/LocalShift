"""Native boundary; no Qt or platform imports required by the interface."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Accessibility:
    reduce_transparency: bool = False
    increase_contrast: bool = False
    reduce_motion: bool = False


@dataclass(frozen=True)
class TrayAction:
    title: str
    callback: Callable[[], None]
    checked: bool | None = None
    enabled: bool = True


class Platform(ABC):
    @abstractmethod
    def start_drag_watcher(self, on_candidate, on_release, *, polling=False, diagnose=False):
        """Callbacks run on UI thread: candidate(press_id, paths), release(press_id)."""
    @abstractmethod
    def stop(self): ...
    @abstractmethod
    def apply_blur(self, window): ...
    @abstractmethod
    def add_tray(self, actions: tuple[TrayAction, ...]): ...
    @abstractmethod
    def notify(self, title: str, message: str): ...
    @abstractmethod
    def reveal_in_finder(self, paths: tuple[Path, ...]): ...

    def activate_workspace(self):
        """Explicit user action only; never called by drag handling."""
        pass

    def validate_workspace_path(self, path, directory=False):
        """Native locality check for workspace jobs. Core performs regular-file checks."""
        pass

    def recognize_text(self, image_bytes: bytes) -> str:
        """Offline OCR from validated image bytes; worker thread safe."""
        raise NotImplementedError("Offline OCR requires Apple Vision on macOS.")

    def workspace_topmost_at_cursor(self, workspace, cursor) -> bool | None:
        """Native hit-test for this workspace; None means unknown (allow wheel)."""
        return None

    def validate_mounted_workspace_path(self, path, directory=False):
        """Validate explicitly selected mounted paths; default to the existing check."""
        return self.validate_workspace_path(path, directory=directory)

    def current_modifier_flags(self) -> frozenset[str]:
        """Current Shift/Option state; unavailable means neither is held."""
        return frozenset()

    def drag_button_held(self) -> bool:
        """Physical left button state, used only while waiting for a trigger."""
        return False
