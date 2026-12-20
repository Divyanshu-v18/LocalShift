import base64
import errno
import hashlib
import socket
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from xml.etree import ElementTree

import pymupdf
import pytest
from PIL import Image

from localshift_py.core import converter, formats
from localshift_py.core.converter import convert
from localshift_py.core.errors import (CodecUnavailableError, CorruptFileError,
    FileAccessError, InvalidInputError, OutputError, SafetyLimitError, UnsupportedFormatError)
from localshift_py.core.settings import Settings


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "photo.png"
    with Image.new("RGBA", (32, 24), (12, 100, 200, 128)) as image:
        image.save(path)
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_no_temps(folder):
    assert not list(folder.glob(".localshift-*"))


@pytest.mark.parametrize("target", [x for x in formats.IMAGE_FORMATS if x != "PNG"])
def test_png_to_raster(photo, target):
    cap = formats.capabilities()[target]
    if not cap.can_write:
        pytest.skip(cap.detail)
    before = digest(photo)
    output, = convert(photo, target)
    assert output.name == f"photo.{target.lower()}"
    with Image.open(output) as im:
        im.load()
        assert im.size == (32, 24)
        assert im.format == formats.PIL_FORMATS[target]
    assert digest(photo) == before
    assert_no_temps(photo.parent)


@pytest.mark.parametrize("source_format", [x for x in formats.IMAGE_FORMATS if x != "PNG"])
def test_raster_to_png(tmp_path, source_format):
    cap = formats.capabilities()[source_format]
    if not cap.can_read:
        pytest.skip(cap.detail)
    source = tmp_path / ("source" + formats.EXTENSIONS[source_format])
    with Image.new("RGB", (19, 13), (32, 64, 128)) as im:
        im.save(source, format=formats.PIL_FORMATS[source_format])
    before = digest(source)
    output, = convert(source, "PNG")
    with Image.open(output) as result:
        result.load()
        assert result.format == "PNG" and result.size == (19, 13)
    assert digest(source) == before


# Every advertised raster-to-raster pair, not only conversions to/from PNG.
PAIRS = [(a, b) for a in formats.IMAGE_FORMATS for b in formats.IMAGE_FORMATS
         if a != b and a != "PNG" and b != "PNG"]


@pytest.mark.parametrize("source_format,target", PAIRS)
def test_raster_matrix(tmp_path, source_format, target):
    caps = formats.capabilities()
    if not caps[source_format].can_read or not caps[target].can_write:
        pytest.skip("Optional codec unavailable")
    source = tmp_path / ("matrix" + formats.EXTENSIONS[source_format])
    with Image.new("RGB", (16, 16), (60, 120, 180)) as im:
        im.save(source, format=formats.PIL_FORMATS[source_format])
    before = digest(source)
    output, = convert(source, target)
    with Image.open(output) as result:
        result.load()
        assert result.size == (16, 16) and result.format == formats.PIL_FORMATS[target]
    assert digest(source) == before


def test_default_and_collision(photo):
    first = photo.with_suffix(".jpg")
    first.write_bytes(b"do not overwrite")
    second, = convert(photo, "jpg")
    third, = convert(photo, "JPG")
    assert second.name == "photo 2.jpg" and third.name == "photo 3.jpg"
    assert first.read_bytes() == b"do not overwrite"
    assert_no_temps(photo.parent)


def test_concurrent_names(photo):
    before = digest(photo)
    with ThreadPoolExecutor(max_workers=8) as pool:
        files = list(pool.map(lambda _: convert(photo, "JPG")[0], range(16)))
    assert len(set(files)) == 16
    assert {p.name for p in files} == {"photo.jpg", *(f"photo {i}.jpg" for i in range(2, 17))}
    assert digest(photo) == before
    for file in files:
        with Image.open(file) as image:
            image.load()
    assert_no_temps(photo.parent)


def test_existing_dangling_symlink_not_overwritten(photo):
    target = photo.with_suffix(".jpg")
    target.symlink_to(photo.parent / "missing.jpg")
    output, = convert(photo, "jpg")
    assert target.is_symlink() and output.name == "photo 2.jpg"


def test_configured_output_and_explicit_override(photo, tmp_path):
    configured = tmp_path / "configured"
    override = tmp_path / "override"
    configured.mkdir()
    override.mkdir()
    settings = Settings(output_dir=configured)
    assert convert(photo, "jpg", settings=settings)[0].parent == configured
    assert convert(photo, "jpg", override, settings=settings)[0].parent == override


def test_alpha_and_exif(tmp_path):
    source = tmp_path / "transparent.png"
    with Image.new("RGBA", (32, 24), (0, 0, 0, 0)) as image:
        image.save(source)
    jpg, = convert(source, "jpg")
    with Image.open(jpg) as result:
        assert result.getpixel((5, 5)) == (255, 255, 255)
    webp, = convert(source, "webp")
    with Image.open(webp) as result:
        assert result.getpixel((5, 5))[-1] == 0
    rotated = tmp_path / "rotated.jpg"
    with Image.new("RGB", (12, 20)) as image:
        exif = image.getexif()
        exif[274] = 6
        image.save(rotated, exif=exif)
    out, = convert(rotated, "PNG")
    with Image.open(out) as result:
        assert result.size == (20, 12) and not result.getexif()


def test_svg_self_contained(photo):
    result, = convert(photo, "SVG")
    root = ElementTree.parse(result).getroot()
    node = root.find("{http://www.w3.org/2000/svg}image")
    uri = node.attrib["{http://www.w3.org/1999/xlink}href"]
    assert uri.startswith("data:image/png;base64,")
    with Image.open(BytesIO(base64.b64decode(uri.split(",", 1)[1]))) as image:
        image.load()
        assert image.size == (32, 24)


def test_image_to_pdf(photo):
    result, = convert(photo, "PDF")
    with pymupdf.open(result) as document:
        assert document.is_pdf and document.page_count == 1
        assert document[0].get_images()
        pix = document[0].get_pixmap()
        assert (pix.width, pix.height) == (24, 18)


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "report.pdf"
    with pymupdf.open() as doc:
        for color in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
            page = doc.new_page(width=72, height=36)
            page.draw_rect(page.rect, color=color, fill=color)
        doc.save(path)
    return path


@pytest.mark.parametrize("target", ["PNG", "JPG", "JPEG"])
def test_pdf_all_pages(pdf, target):
    before = digest(pdf)
    first = pdf.parent / f"report page 1.{target.lower()}"
    first.write_bytes(b"existing")
    outputs = convert(pdf, target)
    assert len(outputs) == 3 and outputs[0].stem == "report page 1 2"
    for index, path in enumerate(outputs):
        with Image.open(path) as im:
            im.load()
            assert im.size == (144, 72)
            pixel = im.getpixel((72, 36))
            assert pixel[index] > 240 and all(pixel[j] < 15 for j in range(3) if j != index)
    assert first.read_bytes() == b"existing" and digest(pdf) == before
    assert_no_temps(pdf.parent)


def test_pdf_single_page_name(photo):
    pdf, = convert(photo, "PDF")
    out, = convert(pdf, "PNG")
    assert out.name == "photo 2.png"


def test_pdf_limits(pdf):
    for settings in (Settings(max_pdf_pages=2), Settings(max_image_pixels=100), Settings(max_total_pdf_pixels=20_000)):
        with pytest.raises(SafetyLimitError):
            convert(pdf, "PNG", settings=settings)
    assert list(pdf.parent.iterdir()) == [pdf]


def test_pdf_rollback(pdf, monkeypatch):
    existing = pdf.parent / "report page 1.png"
    existing.write_bytes(b"existing")
    original = converter._write_image
    calls = 0
    def fail_second(*args):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError(errno.ENOSPC, "disk full")
        original(*args)
    monkeypatch.setattr(converter, "_write_image", fail_second)
    with pytest.raises(OutputError):
        convert(pdf, "PNG")
    assert set(pdf.parent.iterdir()) == {pdf, existing}
    assert existing.read_bytes() == b"existing"


def test_encrypted_pdf(tmp_path):
    path = tmp_path / "locked.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    with pytest.raises(UnsupportedFormatError, match="Unlock"):
        convert(path, "PNG")


@pytest.mark.parametrize("payload,extension", [(b"not an image", ".png"), (b"not a pdf", ".pdf"), (b"", ".png")])
def test_corrupt_files(tmp_path, payload, extension):
    path = tmp_path / ("broken" + extension)
    path.write_bytes(payload)
    with pytest.raises(CorruptFileError):
        convert(path, "JPG")
    assert list(tmp_path.iterdir()) == [path]


def test_content_mismatch(tmp_path):
    path = tmp_path / "fake.png"
    with Image.new("RGB", (8, 8)) as im:
        im.save(path, format="JPEG")
    with pytest.raises(CorruptFileError, match="named .png but is really a JPEG"):
        convert(path, "WEBP")


def test_truncated_png(photo):
    photo.write_bytes(photo.read_bytes()[:40])
    with pytest.raises(CorruptFileError):
        convert(photo, "JPG")


def test_invalid_inputs(photo):
    folder = photo.parent / "folder.png"
    folder.mkdir()
    link = photo.parent / "link.png"
    link.symlink_to(photo)
    for path in (folder, link, photo.parent / "missing.png", "https://example.invalid/file.png"):
        with pytest.raises(InvalidInputError):
            convert(path, "JPG")
    unknown = photo.parent / "unknown.exe"
    unknown.write_bytes(b"test")
    with pytest.raises(UnsupportedFormatError):
        convert(unknown, "PNG")
    with pytest.raises(UnsupportedFormatError):
        convert(photo, "PNG")
    with pytest.raises(UnsupportedFormatError):
        convert(photo, "EXE")


def test_invalid_output_dir(photo):
    for path in (photo, photo.parent / "missing", "https://example.invalid/output"):
        with pytest.raises(OutputError):
            convert(photo, "JPG", path)


def test_safety_limits(photo):
    for settings in (Settings(max_input_bytes=1), Settings(max_image_pixels=20)):
        with pytest.raises(SafetyLimitError):
            convert(photo, "JPG", settings=settings)


@pytest.mark.parametrize("kind", ["GIF", "TIFF"])
def test_multiframe_rejected(tmp_path, kind):
    path = tmp_path / f"animated.{kind.lower()}"
    with Image.new("RGB", (12, 12), "red") as a, Image.new("RGB", (12, 12), "blue") as b:
        a.save(path, save_all=True, append_images=[b])
    with pytest.raises(UnsupportedFormatError, match="multi-frame"):
        convert(path, "PNG")


def test_missing_codec_error(photo, monkeypatch):
    caps = formats.capabilities()
    caps["HEIC"] = formats.Capability(False, False, "test", "missing codec")
    monkeypatch.setattr(converter, "capabilities", lambda: caps)
    with pytest.raises(CodecUnavailableError, match="missing codec"):
        convert(photo, "HEIC")
    fake = photo.with_suffix(".heic")
    fake.write_bytes(photo.read_bytes())
    with pytest.raises(CodecUnavailableError, match="decoder unavailable"):
        convert(fake, "PNG")


def test_permission_denied(photo, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError(errno.EACCES, "denied")
    if converter.windows_paths.is_windows():
        monkeypatch.setattr(converter.windows_paths, 'create_output_staging', denied)
    else:
        monkeypatch.setattr(converter.tempfile, "mkstemp", denied)
    with pytest.raises(FileAccessError):
        convert(photo, "JPG")
    assert list(photo.parent.iterdir()) == [photo]


@pytest.mark.parametrize("code", [errno.EPERM, errno.ENOTSUP])
def test_publication_without_hard_links(photo, monkeypatch, code):
    def fail(*args, **kwargs):
        raise OSError(code, "filesystem has no hard links")
    monkeypatch.setattr(converter.os, "link", fail)
    output, = convert(photo, "JPG")
    assert output.is_file() and set(photo.parent.iterdir()) == {photo, output}


def test_publication_copy_failure(photo, monkeypatch):
    def fail(source, output, **kwargs):
        output.write(b"partial")
        raise OSError(errno.ENOSPC, "disk full")
    monkeypatch.setattr(converter.shutil, "copyfileobj", fail)
    with pytest.raises(OutputError, match="drive is full"):
        convert(photo, "JPG")
    assert list(photo.parent.iterdir()) == [photo]


def test_encoder_failure_cleanup(photo, monkeypatch):
    def fail(image, target, dest, settings):
        dest.write_bytes(b"partial")
        raise RuntimeError("encoder crashed")
    monkeypatch.setattr(converter, "_write_image", fail)
    with pytest.raises(OutputError):
        convert(photo, "JPG")
    assert list(photo.parent.iterdir()) == [photo]


def test_no_python_socket_calls(photo, monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("Unexpected Python socket call")
    monkeypatch.setattr(socket, "socket", denied)
    for target in ("JPG", "PDF", "SVG", "AVIF"):
        if formats.capabilities()[target].can_write:
            assert convert(photo, target)[0].exists()


@pytest.mark.parametrize("kwargs", [{"image_quality": 0}, {"pdf_dpi": 301}, {"max_pdf_pages": 0}])
def test_settings_validation(kwargs):
    with pytest.raises(ValueError):
        Settings(**kwargs)


def test_tif_alias(tmp_path):
    source = tmp_path / "sample.tif"
    with Image.new("RGB", (16, 16), "blue") as im:
        im.save(source, format="TIFF")
    before = digest(source)
    out, = convert(source, "TIFF")
    assert out.name == "sample.tiff" and digest(source) == before


def test_locked_pdf_with_empty_user_password(tmp_path):
    path = tmp_path / "owner-locked.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="owner")
    with pytest.raises(UnsupportedFormatError, match="Unlock"):
        convert(path, "PNG")


def test_input_permission_denied(photo, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError(errno.EACCES, "denied")
    monkeypatch.setattr(converter.Image, "open", denied)
    # Isolate the input read from the independent capability probes.
    caps = {key: formats.Capability(True, True, "test") for key in formats.FORMATS}
    monkeypatch.setattr(converter, "capabilities", lambda: caps)
    monkeypatch.setattr(formats, "capabilities", lambda: caps)
    with pytest.raises(FileAccessError):
        convert(photo, "JPG")
    assert list(photo.parent.iterdir()) == [photo]
