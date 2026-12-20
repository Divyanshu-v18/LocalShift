"""Bounded, local file details and private metadata reports."""
from datetime import datetime, timezone
from pathlib import Path
import warnings
from PIL import Image, ExifTags
from .converter import _input_path, _destination, _pixel_limit, _publish, _save_pdf
from .formats import capabilities, INPUT_EXTENSIONS, PIL_FORMATS, validate_image_format
from .settings import Settings
from .pdf_runtime import require_pymupdf
from .errors import (CorruptFileError, CodecUnavailableError, SafetyLimitError,
                     FileAccessError, InvalidInputError, ConversionError, OutputError)

REPORT_LIMIT = 1_000_000


def _date(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else 'unknown'


def _value(value, depth=0):
    # Never expand thumbnails, ICC blobs or unbounded nested metadata into UI text.
    if isinstance(value, bytes):
        return f'[binary data: {len(value)} bytes]'
    if depth >= 4:
        return '[nested value omitted]'
    if isinstance(value, dict):
        return '{' + ', '.join(f'{k}: {_value(v, depth+1)}' for k,v in list(value.items())[:100]) + ('; more omitted' if len(value)>100 else '') + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ', '.join(_value(v, depth+1) for v in value[:100]) + ('; more omitted' if len(value)>100 else '') + ']'
    text = str(value)
    return text[:4000] + (' [truncated]' if len(text)>4000 else '')


def inspect_file(path, metadata=False, settings=None):
    settings = settings or Settings()
    # General file info is intentionally available for unknown types, even empty files.
    source = _input_path(path, settings, allow_empty=True)
    st = source.stat()
    fmt = INPUT_EXTENSIONS.get(source.suffix.lower())
    pymupdf = require_pymupdf() if fmt == 'PDF' else None
    lines = [f'Name: {source.name}', f'Size: {st.st_size} bytes',
             f'Type: {fmt or "Unknown / general file"}',
             f'Created: {_date(getattr(st,"st_birthtime",None))}', f'Modified: {_date(st.st_mtime)}']
    try:
        if fmt == 'PDF':
            with pymupdf.open(str(source)) as doc:
                if not doc.is_pdf or doc.is_repaired:
                    raise CorruptFileError('Input is not an intact PDF.')
                locked = bool(doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get('encryption'))
                if not locked and not 1 <= doc.page_count <= settings.max_pdf_pages:
                    raise SafetyLimitError('PDF exceeds the page limit or has no pages.')
                lines += [f'Pages: {doc.page_count if not doc.needs_pass else "unknown"}', f'Locked / encrypted: {locked}']
                if metadata and not locked:
                    lines.extend(f'{key}: {_value(value)}' for key,value in (doc.metadata or {}).items())
                    xml = doc.get_xml_metadata()
                    if xml: lines.append('XMP: ' + _value(xml))
        elif fmt:
            if not capabilities()[fmt].can_read:
                raise CodecUnavailableError(f'{fmt} decoder unavailable.')
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(source) as image:
                    validate_image_format(image, source, fmt)
                    _pixel_limit(*image.size, settings)
                    image.load()
                    lines += [f'Dimensions: {image.width} × {image.height}', f'Color mode: {image.mode}', f'Frames: {getattr(image,"n_frames",1)}']
                    if metadata:
                        lines += [f'{key}: {_value(value)}' for key,value in image.info.items()]
                        exif = image.getexif()
                        lines += [f'EXIF {ExifTags.TAGS.get(key,key)}: {_value(value)}' for key,value in exif.items()]
                        for tag in (34665, 34853):
                            if tag in exif:
                                lines += [f'{ExifTags.TAGS.get(tag,tag)} {key}: {_value(value)}' for key,value in exif.get_ifd(tag).items()]
        elif metadata:
            lines.append('Embedded metadata is not supported for this file type.')
    except ConversionError:
        raise
    except PermissionError as exc:
        raise FileAccessError('Cannot read file information.') from exc
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise SafetyLimitError('Image exceeds the pixel safety limit.') from exc
    except Exception as exc:
        raise CorruptFileError(f'Cannot inspect file: {exc}') from exc
    text = '\n'.join(lines)
    if len(text) > REPORT_LIMIT:
        text = text[:REPORT_LIMIT] + '\n[Report truncated at safety limit]'
    return text


def _write_report_pdf(text, dest, settings, pymupdf):
    """Paginate measured Unicode text; explicitly escape unsupported glyphs."""
    font = pymupdf.Font('cjk')
    size, width = 10, 515
    def lines():
        for line in text.splitlines():
            current, length = [], 0
            for ch in line:
                token = ch if font.has_glyph(ord(ch)) else f'\\U{ord(ch):08X}'
                advance = font.text_length(token, fontsize=size)
                if current and length+advance > width:
                    yield ''.join(current)
                    current, length = [], 0
                current.append(token); length += advance
            yield ''.join(current)
    with pymupdf.open() as doc:
        page, y = None, 0
        for line in lines():
            if page is None or y > 792:
                if doc.page_count >= settings.max_pdf_pages:
                    raise SafetyLimitError('Report exceeds the PDF page limit. Export as text instead.')
                page = doc.new_page(width=595,height=842)
                page.insert_font(fontname='ReportFont', fontbuffer=font.buffer)
                y = 50
            page.insert_text((40,y), line, fontsize=size, fontname='ReportFont')
            y += 14
        _save_pdf(doc, dest, deflate=True)
    with pymupdf.open(str(dest)) as check:
        if check.is_repaired or not check.page_count or not check[0].get_text().strip():
            raise OutputError('Report PDF failed verification.')


def export_report(path, metadata=False, report_format='TXT', settings=None):
    settings = settings or Settings()
    if report_format not in ('TXT','PDF'):
        raise ValueError('Report format must be TXT or PDF.')
    pymupdf = require_pymupdf() if report_format == 'PDF' else None
    # Always inspect here, even if caller has already displayed a report.
    text = inspect_file(path, metadata, settings)
    source = Path(path).expanduser().absolute()
    folder = _destination(source, None, settings)
    stem = source.stem + ('-metadata' if metadata else '-info')
    def write(dest):
        if report_format == 'TXT': dest.write_text(text, encoding='utf-8')
        else: _write_report_pdf(text, dest, settings, pymupdf)
    return _publish(folder, stem, '.'+report_format.lower(), write)
