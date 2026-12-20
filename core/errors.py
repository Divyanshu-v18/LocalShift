"""Exceptions that callers can display without exposing a traceback."""

class ConversionError(Exception):
    """Base class for expected conversion failures."""


class InvalidInputError(ConversionError):
    """Missing, nonregular or otherwise invalid input."""


class UnsupportedFormatError(ConversionError):
    """Unsupported input/target or unsupported conversion pair."""


class CodecUnavailableError(ConversionError):
    """Required encoder or decoder is unavailable."""


class PdfDependencyError(CodecUnavailableError):
    """PyMuPDF is missing or its native libraries could not be loaded."""


class CorruptFileError(ConversionError):
    """Input cannot be decoded safely."""


class SafetyLimitError(ConversionError):
    """Input exceeds configured safety limits."""


class OutputError(ConversionError):
    """Output cannot be created or published safely."""


class FileAccessError(ConversionError):
    """The input or output cannot be accessed."""


def friendly_error(exc):
    """Display domain errors, not raw filesystem/decoder details."""
    if isinstance(exc, PdfDependencyError):
        # The dependency loader records the diagnostic once per process.
        return str(exc)
    import logging
    logging.getLogger(__name__).warning('Workspace operation failed: %s', type(exc).__name__, exc_info=(type(exc), exc, exc.__traceback__))
    message = str(exc)
    if isinstance(exc, ConversionError) and not any(token in message.lower() for token in ('[errno', 'traceback', 'cannot identify image file', 'encoder crashed', 'exception:', 'failed to open file')):
        # Some decoder wrappers append library-specific diagnostics after a colon.
        for prefix, friendly in (('Cannot decode image:', 'Cannot decode this image. Check that the file is intact.'),
                                 ('Cannot inspect file:', 'Cannot inspect this file. Check that it is readable and intact.'),
                                 ('Cannot decode or render PDF:', 'Cannot read this PDF. Check that it is intact and unlocked.'),
                                 ('Cannot process PDF:', 'Cannot process this PDF. Check that it is intact and unlocked.'),
                                 ('Cannot access input:', 'Cannot access this file. Check permissions and that it is still available.'),
                                 ('Cannot access output directory:', 'Cannot access the save folder. Choose another folder in Settings.'),
                                 ('Cannot read image:', 'Cannot read this image. Check its permissions.'),
                                 ('Cannot read PDF:', 'Cannot read this PDF. Check its permissions.')):
            if message.startswith(prefix): return friendly
        if 'codec unavailable:' in message.lower() or 'encoder unavailable:' in message.lower() or 'decoder unavailable:' in message.lower():
            return message.split(':',1)[0]+'. Check that the format codec is installed.'
        if ' encoder failed:' in message.lower():
            return message.split(':',1)[0]+'. Check that the encoder supports this image and format.'
        if 'cannot be cleaned losslessly with the available encoder:' in message:
            return message.split(':',1)[0]+'. No output written.'
        return message
    if isinstance(exc, (PermissionError, FileAccessError)):
        return 'Cannot access the file or save folder. Check permissions or choose another folder.'
    if isinstance(exc, CorruptFileError):
        return 'Cannot read this file. Check that it is intact and uses the expected format.'
    if isinstance(exc, (OSError, OutputError)):
        return 'Could not save or process this file. Check the file, available space and save location; see the log for details.'
    return 'Could not complete this operation. Check your files and options and try again. See the log for details.'
