"""Workspace PDF conversion; uses the original converter's safety primitives."""
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from .converter import (_input_path, _destination, _publish, _save_pdf,
                        _pixel_limit, _write_image, _rollback)
from .formats import capabilities, input_format, IMAGE_FORMATS, EXTENSIONS
from .settings import Settings
from .pdf_runtime import require_pymupdf
from .errors import (ConversionError, CorruptFileError, UnsupportedFormatError,
                     SafetyLimitError, FileAccessError, OutputError, CodecUnavailableError)
from PIL import Image
from .workspace_convert import read_first_image


@contextmanager
def open_pdf(path, settings):
    source = _input_path(path, settings)
    if input_format(source) != 'PDF':
        raise UnsupportedFormatError('Choose a PDF file.')
    pymupdf = require_pymupdf()
    try:
        with pymupdf.open(str(source)) as doc:
            if not doc.is_pdf or doc.is_repaired:
                raise CorruptFileError('Input is not an intact PDF.')
            if doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get('encryption'):
                raise UnsupportedFormatError('Unlock the PDF before converting it.')
            if not 1 <= doc.page_count <= settings.max_pdf_pages:
                raise SafetyLimitError('PDF exceeds the page limit or has no pages.')
            yield doc
    except ConversionError:
        raise
    except PermissionError as exc:
        raise FileAccessError('Cannot read PDF.') from exc
    except Exception as exc:
        raise CorruptFileError(f'Cannot process PDF: {exc}') from exc


def images_to_pdf(paths, settings=None, *, progress=lambda count: None):
    """One ordered PDF, one image at a time. No partial output on failure."""
    settings = settings or Settings()
    paths = tuple(paths)
    if not 1 <= len(paths) <= settings.max_pdf_pages:
        raise SafetyLimitError('Choose between 1 and the configured maximum number of images.')
    sources = [_input_path(p, settings) for p in paths]
    pymupdf = require_pymupdf()
    folder = _destination(sources[0], None, settings)
    def write(dest):
        total = 0
        with pymupdf.open() as doc:
            for i, source in enumerate(sources, 1):
                fmt = input_format(source)
                if fmt not in IMAGE_FORMATS:
                    raise UnsupportedFormatError('Choose images, not PDFs.')
                if not capabilities()[fmt].can_read:
                    raise CodecUnavailableError(f'{fmt} decoder unavailable.')
                with read_first_image(source, settings) as image, BytesIO() as data:
                    total += image.width * image.height
                    if total > settings.max_total_pdf_pixels:
                        raise SafetyLimitError('Combined images exceed the total PDF pixel limit.')
                    scale = min(0.75, 14400 / max(image.size))
                    page = doc.new_page(width=max(1, image.width*scale), height=max(1, image.height*scale))
                    image.save(data, format='PNG')
                    page.insert_image(page.rect, stream=data.getvalue())
                progress(i)
            _save_pdf(doc, dest, deflate=True)
        with pymupdf.open(str(dest)) as check:
            if check.is_repaired or check.page_count != len(sources) or not all(p.get_images() for p in check):
                raise OutputError('Combined PDF failed verification.')
    return _publish(folder, 'Images', '.pdf', write)


def pdf_to_text(path, settings=None):
    """Extract existing text only. Never run OCR or save a misleading empty file."""
    settings = settings or Settings()
    source = _input_path(path, settings)
    folder = _destination(source, None, settings)
    with open_pdf(source, settings) as doc:
        def write(dest):
            count = 0
            any_text = False
            with dest.open('w', encoding='utf-8') as stream:
                for page in doc:
                    text = page.get_text('text')
                    any_text |= bool(text.strip())
                    count += len(text.encode('utf-8')) + 1
                    if count > settings.max_input_bytes:
                        raise SafetyLimitError('Extracted text exceeds the safety limit.')
                    stream.write(text + '\n')
            if not any_text:
                raise UnsupportedFormatError('No selectable text found. Enable offline OCR in the workspace for scanned PDFs.')
        return _publish(folder, source.stem, '.txt', write)


def pdf_to_pictures(path, target, settings=None):
    """Swift workspace caps PNG at 2400px and JPEG at 3200px; radial unchanged."""
    settings = settings or Settings()
    if target not in ('PNG', 'JPG', 'JPEG'):
        raise UnsupportedFormatError('Choose PNG or JPEG output.')
    source = _input_path(path, settings)
    pymupdf = require_pymupdf()
    folder = _destination(source, None, settings)
    made = []
    try:
        with open_pdf(source, settings) as doc:
            plans = []
            total = 0
            for page in doc:
                if page.rect.is_empty or page.rect.is_infinite:
                    raise CorruptFileError('Invalid PDF page dimensions.')
                scale = min(2 if target == 'PNG' else settings.pdf_dpi/72,
                            (2400 if target == 'PNG' else 3200)/max(page.rect.width, page.rect.height))
                matrix = pymupdf.Matrix(scale, scale)
                bounds = (page.rect * matrix).irect
                _pixel_limit(bounds.width, bounds.height, settings)
                total += bounds.width * bounds.height
                if total > settings.max_total_pdf_pixels:
                    raise SafetyLimitError('PDF exceeds the total rendering pixel limit.')
                plans.append(matrix)
            for i, matrix in enumerate(plans):
                pix = doc[i].get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False)
                _pixel_limit(pix.width, pix.height, settings)
                with Image.frombytes('RGB', (pix.width, pix.height), pix.samples) as image:
                    _publish(folder, f'{source.stem}-page-{i+1}', EXTENSIONS[target],
                             lambda dest: _write_image(image, target, dest, settings), published=made)
        return [p for p, _ in made]
    except BaseException:
        _rollback(made)
        raise
