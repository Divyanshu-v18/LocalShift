"""Swift-style workspace image conversion (independent of radial conversion)."""
import warnings
from PIL import Image, ImageOps
from .converter import (_input_path, _destination, _pixel_limit, _publish,
                        _write_image, _write_pdf, _write_svg)
from .formats import (capabilities, input_format, normalize_format, IMAGE_FORMATS,
                      PIL_FORMATS, EXTENSIONS, validate_image_format)
from .errors import (ConversionError, CorruptFileError, UnsupportedFormatError,
                     CodecUnavailableError, FileAccessError, SafetyLimitError)
from .pdf_runtime import require_pymupdf
from .settings import Settings


def read_first_image(source, settings):
    fmt = input_format(source)
    if fmt not in IMAGE_FORMATS:
        raise UnsupportedFormatError('Choose a supported image, not a PDF.')
    if not capabilities()[fmt].can_read:
        raise CodecUnavailableError(f'{fmt} decoder unavailable.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(source) as image:
                validate_image_format(image, source, fmt)
                _pixel_limit(*image.size, settings)
                image.seek(0)
                image.load()
                with ImageOps.exif_transpose(image) as oriented:
                    result = oriented.convert('RGBA' if 'A' in oriented.getbands() or 'transparency' in oriented.info else 'RGB')
                    result.info.clear()
                    return result
    except ConversionError:
        raise
    except PermissionError as exc:
        raise FileAccessError('Cannot read image.') from exc
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise SafetyLimitError('Image exceeds the pixel safety limit.') from exc
    except Exception as exc:
        raise CorruptFileError(f'Cannot decode image: {exc}') from exc


def convert_image(path, target, settings=None):
    """Allow same-format copies; Swift workspace explicitly uses first frame."""
    settings = settings or Settings()
    source = _input_path(path, settings)
    target = normalize_format(target)
    if target == 'PDF':
        require_pymupdf()
    if not capabilities()[target].can_write:
        raise CodecUnavailableError(f'{target} encoder unavailable.')
    folder = _destination(source, None, settings)
    with read_first_image(source, settings) as image:
        def write(dest):
            if target == 'PDF': _write_pdf(image, dest)
            elif target == 'SVG': _write_svg(image, dest)
            else: _write_image(image, target, dest, settings)
        return _publish(folder, source.stem+'-converted', EXTENSIONS[target], write)
