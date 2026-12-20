"""Conversion matrix and real, in-memory runtime codec probes.

Menu choices are provisional: before drop, only names may be readable.
The converter independently validates actual contents after drop.
"""
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import Iterable

from PIL import Image

from .errors import UnsupportedFormatError, CorruptFileError, PdfDependencyError
from .pdf_runtime import require_pymupdf

IMAGE_FORMATS = ("JPG", "JPEG", "PNG", "WEBP", "HEIC", "HEIF", "AVIF", "TIFF", "BMP", "GIF")
FORMATS = (*IMAGE_FORMATS, "PDF", "SVG")
PIL_FORMATS = {name: name for name in IMAGE_FORMATS}
PIL_FORMATS.update(JPG="JPEG", HEIC="HEIF", TIFF="TIFF")
EXTENSIONS = {name: "." + name.lower() for name in FORMATS}
INPUT_EXTENSIONS = {EXTENSIONS[name]: name for name in (*IMAGE_FORMATS, "PDF")}
INPUT_EXTENSIONS.update({".tif": "TIFF", ".jpe": "JPG", ".mpo": "JPG"})
PDF_TARGETS = ("JPG", "JPEG", "PNG")
_probe_lock = Lock()


@dataclass(frozen=True, slots=True)
class Capability:
    can_read: bool
    can_write: bool
    backend: str
    detail: str = ""


def normalize_format(target: str) -> str:
    if not isinstance(target, str):
        raise UnsupportedFormatError("Target format must be a format name.")
    name = target.strip().upper().removeprefix(".")
    if name == "TIF":
        name = "TIFF"
    if name not in FORMATS:
        raise UnsupportedFormatError(f"Unsupported target format: {target!r}.")
    return name


def input_format(path: str | Path) -> str:
    extension = Path(path).suffix.lower()
    if extension not in INPUT_EXTENSIONS:
        raise UnsupportedFormatError(f"Unsupported input extension: {extension or '(none)' }.")
    return INPUT_EXTENSIONS[extension]


def validate_image_format(image, path, expected):
    """Validate the decoder's actual type, not just its filename."""
    codec = PIL_FORMATS[expected]
    actual = image.format
    family = {"JPEG": {"JPEG", "MPO"}, "HEIF": {"HEIF", "HEIC"}, "TIFF": {"TIFF"}}.get(codec, {codec})
    if actual not in family:
        raise CorruptFileError(f"This file is named {Path(path).suffix} but is really a {actual or 'unknown image format'}.")


@lru_cache(maxsize=1)
def _register_codecs() -> tuple[str, str]:
    """Initialize optional plugins once; prefer Pillow's built-in AVIF."""
    Image.init()
    heif_note = ""
    avif_note = ""
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except (ImportError, OSError, RuntimeError) as exc:
        heif_note = f"pillow-heif unavailable: {exc}"
    if "AVIF" not in Image.OPEN or "AVIF" not in Image.SAVE:
        try:
            import pillow_avif  # noqa: F401 — import registers the codec
        except (ImportError, OSError, RuntimeError) as exc:
            avif_note = f"AVIF plugin unavailable: {exc}"
    return heif_note, avif_note


def _probe_image(name: str) -> Capability:
    codec = PIL_FORMATS[name]
    backend = "pillow-heif" if codec == "HEIF" else "Pillow"
    notes = _register_codecs()
    note = notes[0] if codec == "HEIF" else notes[1] if codec == "AVIF" else ""
    try:
        with BytesIO() as data, Image.new("RGB", (16, 16), (50, 100, 150)) as sample:
            sample.save(data, format=codec)
            data.seek(0)
            with Image.open(data) as decoded:
                decoded.load()
                if decoded.size != sample.size or decoded.format != codec:
                    raise ValueError("Codec round trip returned unexpected content.")
        return Capability(True, True, backend)
    except Exception as exc:
        # Fail closed: registration alone is not proof of a usable codec.
        return Capability(False, False, backend, note or f"{type(exc).__name__}: {exc}")


def _probe_pdf() -> Capability:
    try:
        pymupdf = require_pymupdf()
    except PdfDependencyError as exc:
        return Capability(False, False, "PyMuPDF", str(exc))
    try:
        with pymupdf.open() as doc:
            doc.new_page(width=20, height=20)
            data = doc.tobytes()
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pix = doc[0].get_pixmap()
            if doc.page_count != 1 or pix.width != 20:
                raise ValueError("PDF round trip failed.")
        return Capability(True, True, "PyMuPDF")
    except Exception as exc:
        return Capability(False, False, "PyMuPDF", f"{type(exc).__name__}: {exc}")


@lru_cache(maxsize=1)
def _capabilities() -> tuple[tuple[str, Capability], ...]:
    _register_codecs()
    probes = {}
    result = []
    for name in IMAGE_FORMATS:
        codec = PIL_FORMATS[name]
        if codec not in probes:
            probes[codec] = _probe_image(name)
        result.append((name, probes[codec]))
    result.append(("PDF", _probe_pdf()))
    # SVG output is a self-contained PNG data URI, not a vectorization engine.
    png = probes["PNG"]
    result.append(("SVG", Capability(False, png.can_write, "PNG + XML",
                                     "Raster embedding only; SVG input disabled.")))
    return tuple(result)


def capabilities() -> dict[str, Capability]:
    """Return cached operational capabilities, not just codec registrations."""
    # functools.lru_cache can otherwise execute a cold probe in multiple threads.
    with _probe_lock:
        return dict(_capabilities())


def targets_for_input(source: str, *, same_extension: bool = True) -> tuple[str, ...]:
    """Allowed and available target names for one known input format."""
    caps = capabilities()
    if source not in caps or not caps[source].can_read:
        return ()
    candidates = PDF_TARGETS if source == "PDF" else FORMATS
    return tuple(name for name in candidates
                 if caps[name].can_write and (name != source or not same_extension))


def available_targets(paths: Iterable[str | Path]) -> tuple[str, ...]:
    """Intersection for multiple files; reject folders and unknown extensions.

    This is a menu hint, not a content-validation or permission check.
    """
    common = set(FORMATS)
    seen = False
    for item in paths:
        seen = True
        path = Path(item)
        if path.is_dir() or path.is_symlink():
            return ()
        try:
            source = input_format(path)
        except UnsupportedFormatError:
            return ()
        common.intersection_update(targets_for_input(
            source, same_extension=path.suffix.lower() == EXTENSIONS[source]))
    return tuple(name for name in FORMATS if name in common) if seen else ()


if __name__ == "__main__":
    print(f"{'FORMAT':<8} {'READ':<6} {'WRITE':<6} BACKEND / NOTE")
    for name, cap in capabilities().items():
        print(f"{name:<8} {'yes' if cap.can_read else 'no':<6} "
              f"{'yes' if cap.can_write else 'no':<6} {cap.backend} {cap.detail}")
