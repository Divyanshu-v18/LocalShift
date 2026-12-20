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
    supports_drag_wheel = True
    supports_ocr = True
    ocr_engine = 'Apple Vision on-device'
    supports_desktop_integration = True  # File reveal and completion notifications.
    workspace_quit_action = False
    workspace_error_notifications = False
    tray_log_action = False
    file_manager_name = 'Finder'
    file_picker_hint = 'or choose files from your Mac'
    folder_privacy_note = 'Synced folders and mounted drives are handled by macOS. LocalShift does not upload files itself.'

    @abstractmethod
    def start_drag_watcher(self, on_candidate, on_release, *, polling=False, diagnose=False):
        """Callbacks run on UI thread: candidate(press_id, paths), release(press_id)."""
    @abstractmethod
    def stop_watcher(self):
        """Stop drag observation. Safe to call before startup or repeatedly."""
    @abstractmethod
    def stop(self):
        """Release the watcher and platform UI resources. Safe to call repeatedly."""
    @abstractmethod
    def apply_blur(self, window): ...

    def accessibility(self) -> Accessibility:
        """Return platform appearance preferences when available."""
        return Accessibility()

    @abstractmethod
    def add_tray(self, actions: tuple[TrayAction, ...]) -> bool | None:
        """Install or update the tray menu. Return False if no tray is available."""

    def notify(self, title: str, message: str):
        """Optional desktop notification."""

    def open_file(self, path: Path):
        """Open a file or folder with its desktop application."""
        raise NotImplementedError('Desktop file opening is unavailable.')

    def reveal_files(self, paths: tuple[Path, ...]):
        """Select output files in the desktop file manager."""
        self.reveal_in_finder(paths)

    def reveal_in_finder(self, paths: tuple[Path, ...]):
        """Finder hook implemented by the macOS adapter."""

    def activate_workspace(self):
        """Explicit user action only; never called by drag handling."""
        pass

    def validate_workspace_path(self, path, directory=False):
        """Native locality check for workspace jobs. Core performs regular-file checks."""
        pass

    def recognize_text(self, image_bytes: bytes) -> str:
        """Offline OCR from validated image bytes; worker thread safe."""
        raise NotImplementedError("No offline OCR engine is available.")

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
