"""Offline quick conversion. All results are new files; no UI imports.

convert() handles one source and returns a list of paths (one per PDF page
when rasterizing). Batch callers invoke it separately for each source.
"""
from __future__ import annotations

import base64
import errno
import logging
import math
import os
import stat
import shutil
import tempfile
import warnings
from io import BytesIO
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from .errors import (CodecUnavailableError, ConversionError, CorruptFileError,
                     FileAccessError, InvalidInputError, OutputError,
                     SafetyLimitError, UnsupportedFormatError)
from .formats import (EXTENSIONS, PIL_FORMATS, capabilities, input_format,
                      normalize_format, targets_for_input, validate_image_format)
from .settings import Settings

log = logging.getLogger(__name__)


_SYSTEM_SYMLINK_PARENTS = frozenset({"/tmp", "/var", "/etc"})


def _reject_symlink_ancestors(target: Path, error_cls: type[ConversionError], message: str) -> None:
    for parent in target.parents:
        if parent == Path("/") or str(parent) in _SYSTEM_SYMLINK_PARENTS:
            continue
        if parent.is_symlink():
            raise error_cls(message)


def _input_path(path: str | Path, settings: Settings) -> Path:
    """Reject links, directories, special files and excessive input size."""
    if isinstance(path, str) and "://" in path:
        raise InvalidInputError("Use a local filesystem path, not a URL.")
    source = Path(path).expanduser().absolute()
    _reject_symlink_ancestors(source, InvalidInputError, "Choose a regular file without symbolic link parent folders.")
    try:
        info = source.lstat()
    except FileNotFoundError as exc:
        raise InvalidInputError("Input file does not exist.") from exc
    except OSError as exc:
        raise FileAccessError(f"Cannot access input: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise InvalidInputError("Choose a regular file, not a folder or symbolic link.")
    # macOS may report dataless files using SF_DATALESS, when available.
    if getattr(info, "st_flags", 0) & getattr(stat, "SF_DATALESS", 0x40000000):
        raise InvalidInputError("Download the cloud placeholder locally first.")
    if info.st_size > settings.max_input_bytes:
        raise SafetyLimitError("Input exceeds the configured file-size limit.")
    if not info.st_size:
        raise CorruptFileError("Input file is empty.")
    return source


def _destination(source: Path, out_dir: str | Path | None, settings: Settings) -> Path:
    selected = out_dir if out_dir is not None else settings.output_dir
    if isinstance(selected, str) and "://" in selected:
        raise OutputError("Choose a local output directory, not a URL.")
    folder = Path(selected).expanduser().absolute() if selected is not None else source.parent
    _reject_symlink_ancestors(folder, OutputError, "Output directory must not contain symbolic link parent folders.")
    try:
        if not stat.S_ISDIR(folder.lstat().st_mode):
            raise OutputError("Output must be an existing directory, not a symbolic link.")
    except OSError as exc:
        log.exception("Output directory unavailable")
        raise OutputError("The save folder is unavailable. Choose an existing writable folder in Settings.") from exc
    return folder


def _pixel_limit(width: int, height: int, settings: Settings) -> None:
    if width <= 0 or height <= 0 or width * height > settings.max_image_pixels:
        raise SafetyLimitError("Image or PDF page exceeds the configured pixel limit.")


def _read_image(source: Path, source_format: str, settings: Settings) -> Image.Image:
    """Decode once, validate content and apply EXIF orientation."""
    try:
        # Avoid changing Pillow's global decompression settings in worker threads.
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(source) as image:
                validate_image_format(image, source, source_format)
                _pixel_limit(*image.size, settings)
                if image.format != "MPO" and getattr(image, "n_frames", 1) != 1:
                    raise UnsupportedFormatError("Animated or multi-frame inputs are not supported in quick conversion.")
                if image.format == "MPO":
                    image.seek(0)
                image.load()
                oriented = ImageOps.exif_transpose(image)
                # Normalize modes while retaining transparency; don't copy private metadata.
                alpha = "A" in oriented.getbands() or "transparency" in oriented.info
                result = oriented.convert("RGBA" if alpha else "RGB")
                result.info.clear()
                oriented.close()
                return result
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise SafetyLimitError("Image exceeds Pillow's decompression safety limit.") from exc
    except PermissionError as exc:
        raise FileAccessError(f"Cannot read image: {exc}") from exc
    except ConversionError:
        raise
    except Exception as exc:
        raise CorruptFileError(f"Cannot decode image: {exc}") from exc


def _flatten(image: Image.Image) -> Image.Image:
    """Use white for formats without transparency."""
    if image.mode != "RGBA":
        return image.convert("RGB")
    result = Image.new("RGB", image.size, "white")
    result.paste(image, mask=image.getchannel("A"))
    return result


def _write_image(image: Image.Image, target: str, dest: Path, settings: Settings) -> None:
    codec = PIL_FORMATS[target]
    # Pillow BMP alpha is not consistently portable; deliberately flatten it.
    prepared = _flatten(image) if target in ("JPG", "JPEG", "BMP") else image.copy()
    try:
        options = {}
        if target in ("JPG", "JPEG", "WEBP", "HEIC", "HEIF", "AVIF"):
            options["quality"] = settings.image_quality
        if target == "TIFF":
            options["compression"] = "tiff_deflate"
        prepared.save(dest, format=codec, **options)
        with Image.open(dest) as check:
            check.load()
            if check.format != codec or check.size != image.size:
                raise OutputError("Image output failed integrity verification.")
    finally:
        prepared.close()


def _write_svg(image: Image.Image, dest: Path) -> None:
    """Embed PNG bytes only; no external references or vectorization."""
    with BytesIO() as data:
        image.save(data, format="PNG")
        payload = base64.b64encode(data.getvalue()).decode("ascii")
    width, height = image.size
    dest.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<image width="{width}" height="{height}" xlink:href="data:image/png;base64,{payload}"/>'
        '</svg>', encoding="utf-8")


def _write_pdf(image: Image.Image, dest: Path) -> None:
    import pymupdf
    # 96 pixels/inch nominal page sizing, with a PDF-safe maximum page dimension.
    scale = min(72 / 96, 14_400 / max(image.size))
    width, height = (max(1, dim * scale) for dim in image.size)
    with BytesIO() as data, pymupdf.open() as document:
        image.save(data, format="PNG")
        page = document.new_page(width=width, height=height)
        page.insert_image(page.rect, stream=data.getvalue())
        document.save(str(dest), deflate=True)
    with pymupdf.open(str(dest)) as check:
        if not check.is_pdf or check.page_count != 1 or not check[0].get_images():
            raise OutputError("PDF output failed integrity verification.")


def _publish(folder: Path, stem: str, extension: str, writer: Callable[[Path], None]) -> Path:
    """Encode privately; copy only into a new, exclusively created file.

    O_EXCL arbitrates concurrent writers and never follows existing symlinks.
    No hard link or replacement of an existing pathname is required. The final
    file can be visible during copying; ordinary failures roll back our inode.
    """
    temporary = None
    reserved = None
    identity = None
    try:
        fd, name = tempfile.mkstemp(prefix=".localshift-", suffix=extension, dir=folder)
        temporary = Path(name)
        os.close(fd)
        writer(temporary)
        with temporary.open("rb") as stream:
            if not os.fstat(stream.fileno()).st_size:
                raise OutputError("Encoder returned an empty output.")
            os.fsync(stream.fileno())
            for number in range(1, 100_001):
                suffix = "" if number == 1 else f" {number}"
                candidate = folder / f"{stem}{suffix}{extension}"
                try:
                    fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    continue
                reserved = candidate
                try:
                    info = os.fstat(fd)
                    identity = (info.st_dev, info.st_ino)
                    with os.fdopen(fd, "wb", closefd=False) as output:
                        shutil.copyfileobj(stream, output, length=1024 * 1024)
                        output.flush()
                        os.fsync(output.fileno())
                finally:
                    os.close(fd)
                reserved = None
                return candidate
        raise OutputError("Too many filename collisions in the output directory.")
    except ConversionError:
        raise
    except OSError as exc:
        log.exception("Output publication failed")
        if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise FileAccessError("Cannot save to this folder. Choose a writable folder in Settings and try again.") from exc
        if exc.errno == errno.ENOSPC:
            raise OutputError("The output drive is full. Free some space or choose another folder.") from exc
        raise OutputError("Could not save the output safely. Check available space or choose another writable folder.") from exc
    except Exception as exc:
        log.exception("Conversion encoder failed")
        raise OutputError("Could not create the output. Check the input and try again.") from exc
    finally:
        if reserved is not None and identity is not None:
            _rollback([(reserved, identity)])
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                log.warning("Could not remove temporary conversion file", exc_info=True)


def _rollback(paths: list[tuple[Path, tuple[int, int]]]) -> None:
    """Remove only our own outputs if a multi-page conversion fails."""
    for path, identity in paths:
        try:
            info = path.lstat()
            if (info.st_dev, info.st_ino) == identity:
                path.unlink()
        except OSError:
            log.warning("Could not roll back output %s", path.name, exc_info=True)


_INVALID_PDF_DIM_MSG = (
    "This PDF contains invalid or excessively large page dimensions "
    "and cannot be safely converted into an image."
)


def _parse_pdf_box(doc, raw_kind: str, raw_val: str) -> tuple[float, float, float, float]:
    text = raw_val
    if raw_kind == "xref":
        try:
            obj_xref = int(raw_val.split()[0])
            text = doc.xref_object(obj_xref, compressed=False)
        except (ValueError, IndexError, RuntimeError) as exc:
            raise CorruptFileError(_INVALID_PDF_DIM_MSG) from exc
    elif raw_kind != "array":
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    stripped = text.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        stripped = stripped[1:-1]
    parts = stripped.split()
    if len(parts) != 4:
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    try:
        coords = tuple(float(tok) for tok in parts)
    except ValueError as exc:
        raise CorruptFileError(_INVALID_PDF_DIM_MSG) from exc
    if not all(math.isfinite(v) for v in coords):
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    if abs(coords[2] - coords[0]) <= 0 or abs(coords[3] - coords[1]) <= 0:
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    return coords


def _validate_pdf_box(doc, page_xref: int, key: str, *, required: bool) -> None:
    xref = page_xref
    seen: set[int] = set()
    while xref and xref not in seen:
        seen.add(xref)
        kind, val = doc.xref_get_key(xref, key)
        if kind not in ("null", "none"):
            _parse_pdf_box(doc, kind, val)
            return
        p_kind, p_val = doc.xref_get_key(xref, "Parent")
        if p_kind != "xref":
            break
        try:
            xref = int(p_val.split()[0])
        except (ValueError, IndexError):
            break
    if required:
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)


def _preflight_pdf_page(page, matrix, settings: Settings) -> int:
    rect = page.rect
    if rect.is_empty or rect.is_infinite:
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    width_pt = float(rect.width)
    height_pt = float(rect.height)
    if not (math.isfinite(width_pt) and math.isfinite(height_pt) and width_pt > 0 and height_pt > 0):
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    scaled_w = width_pt * abs(float(matrix.a)) + height_pt * abs(float(matrix.c))
    scaled_h = width_pt * abs(float(matrix.b)) + height_pt * abs(float(matrix.d))
    if not (math.isfinite(scaled_w) and math.isfinite(scaled_h) and scaled_w > 0 and scaled_h > 0):
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    # Guard before .irect (32-bit int) and get_pixmap() raster allocation.
    if max(scaled_w, scaled_h) > 1_000_000 or scaled_w * scaled_h > settings.max_image_pixels:
        raise SafetyLimitError(_INVALID_PDF_DIM_MSG)
    bounds = (rect * matrix).irect
    if bounds.width <= 0 or bounds.height <= 0:
        raise CorruptFileError(_INVALID_PDF_DIM_MSG)
    page_pixels = bounds.width * bounds.height
    est_raster_bytes = page_pixels * 3
    max_raster_bytes = settings.max_image_pixels * 3
    if page_pixels > settings.max_image_pixels or est_raster_bytes > max_raster_bytes:
        raise SafetyLimitError(_INVALID_PDF_DIM_MSG)
    return page_pixels


def _pdf_to_images(source: Path, target: str, folder: Path, settings: Settings) -> list[Path]:
    import pymupdf
    outputs: list[tuple[Path, tuple[int, int]]] = []
    try:
        with pymupdf.open(str(source)) as doc:
            if not doc.is_pdf or doc.is_repaired:
                raise CorruptFileError("Input is not an intact PDF.")
            if doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get("encryption"):
                raise UnsupportedFormatError("Unlock the PDF before converting it.")
            if not 1 <= doc.page_count <= settings.max_pdf_pages:
                raise SafetyLimitError("PDF exceeds the configured page-count limit or has no pages.")
            # Preflight all page sizes before producing any files.
            matrix = pymupdf.Matrix(settings.pdf_dpi / 72, settings.pdf_dpi / 72)
            total = 0
            for page in doc:
                _validate_pdf_box(doc, page.xref, "MediaBox", required=True)
                _validate_pdf_box(doc, page.xref, "CropBox", required=False)
                total += _preflight_pdf_page(page, matrix, settings)
                if total > settings.max_total_pdf_pixels:
                    raise SafetyLimitError(_INVALID_PDF_DIM_MSG)
            for index, page in enumerate(doc, 1):
                pixmap = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False)
                _pixel_limit(pixmap.width, pixmap.height, settings)
                with Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples) as image:
                    stem = source.stem if doc.page_count == 1 else f"{source.stem} page {index}"
                    path = _publish(folder, stem, EXTENSIONS[target],
                                    lambda dest: _write_image(image, target, dest, settings))
                    info = path.lstat()
                    outputs.append((path, (info.st_dev, info.st_ino)))
        return [path for path, _ in outputs]
    except BaseException as exc:
        _rollback(outputs)
        if isinstance(exc, ConversionError) or not isinstance(exc, Exception):
            raise
        if isinstance(exc, PermissionError):
            raise FileAccessError(f"Cannot read PDF: {exc}") from exc
        raise CorruptFileError(f"Cannot decode or render PDF: {exc}") from exc


def convert(path: str | Path, target_format: str, out_dir: str | Path | None = None,
            *, settings: Settings | None = None) -> list[Path]:
    """Convert a single local file, returning new output path(s).

    Raises ConversionError subclasses for expected failures. No network calls,
    subprocesses, GUI imports or writes to the original file are performed.
    """
    settings = settings or Settings()
    source = _input_path(path, settings)
    target = normalize_format(target_format)
    source_format = input_format(source)
    caps = capabilities()
    if not caps[source_format].can_read:
        raise CodecUnavailableError(f"{source_format} decoder unavailable: {caps[source_format].detail}")
    if not caps[target].can_write:
        raise CodecUnavailableError(f"{target} encoder unavailable: {caps[target].detail}")
    if target not in targets_for_input(source_format,
                                       same_extension=source.suffix.lower() == EXTENSIONS[source_format]):
        raise UnsupportedFormatError(f"Conversion from {source_format} to {target} is not supported.")
    folder = _destination(source, out_dir, settings)
    log.debug("Converting %s to %s", source_format, target)
    if source_format == "PDF":
        return _pdf_to_images(source, target, folder, settings)
    with _read_image(source, source_format, settings) as image:
        def writer(dest: Path) -> None:
            if target == "PDF":
                _write_pdf(image, dest)
            elif target == "SVG":
                _write_svg(image, dest)
            else:
                _write_image(image, target, dest, settings)
        return [_publish(folder, source.stem, EXTENSIONS[target], writer)]
