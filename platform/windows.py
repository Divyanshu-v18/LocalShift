"""Windows adapter placeholder. No native Windows functionality yet."""
from .base import Platform


class WindowsPlatform(Platform):
    def start_drag_watcher(self, on_candidate, on_release, *, polling=False, diagnose=False):
        # TODO: observe OS file drags without injecting events.
        raise NotImplementedError('Windows drag watching is not implemented.')
    def stop(self):
        # TODO: remove Windows hooks and tray resources.
        pass
    def apply_blur(self, window):
        # TODO: Acrylic/Mica via ctypes and DWM.
        raise NotImplementedError('Windows blur is not implemented.')
    def add_tray(self, actions):
        raise NotImplementedError('Windows tray is not implemented.')
    def notify(self, title, message):
        raise NotImplementedError('Windows notifications are not implemented.')
    def reveal_in_finder(self, paths):
        raise NotImplementedError('Windows Explorer integration is not implemented.')
