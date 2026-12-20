"""Load the optional PDF engine once and report expected loader failures."""
import logging
from functools import lru_cache
from threading import Lock

from .errors import PdfDependencyError

log = logging.getLogger(__name__)
_load_lock = Lock()


def _native_load_failure(exc):
    if isinstance(exc, OSError) and getattr(exc, 'winerror', None) in (126, 127, 193, 1114):
        return True
    message = str(exc).lower()
    if (isinstance(exc, ImportError) and exc.name == 'pymupdf'
            and message.startswith(("cannot import name '_extra'", "cannot import name '_mupdf'"))):
        return True
    return any(marker in message for marker in (
        'dll load failed', 'dlopen(', 'library not loaded:', 'cannot open shared object file',
        'undefined symbol:', 'wrong elf class:',
    ))


@lru_cache(maxsize=1)
def _load_pymupdf():
    try:
        import pymupdf
    except ModuleNotFoundError as exc:
        if exc.name == 'pymupdf':
            message = 'This operation requires PyMuPDF. Install PyMuPDF and restart LocalShift.'
        elif exc.name and exc.name.startswith('pymupdf.'):
            message = 'PyMuPDF is incomplete. Repair its installation and restart LocalShift.'
        else:
            raise
        log.warning('PyMuPDF unavailable: %s', exc)
    except (ImportError, OSError) as exc:
        if not _native_load_failure(exc):
            raise
        message = 'PyMuPDF could not load its native libraries. Repair its installation and restart LocalShift. See the log for details.'
        log.warning('PyMuPDF native library load failed: %s', exc, exc_info=True)
    else:
        return pymupdf, None
    return None, message


def require_pymupdf():
    """Return the PDF engine or raise a displayable error with a fresh traceback."""
    with _load_lock:
        module, message = _load_pymupdf()
    if message is not None:
        raise PdfDependencyError(message)
    return module
