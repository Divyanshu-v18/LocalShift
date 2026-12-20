"""Regression tests for security audit fixes (P07-1, P07-2, P10-1, P10-2, P10-3)."""
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
from PIL import Image
import pymupdf
import pytest

from localshift_py.core.converter import convert
from localshift_py.core.errors import CorruptFileError, InvalidInputError, OutputError, SafetyLimitError
from localshift_py.core.info import inspect_file
from localshift_py.core.pdf_advanced import merge_pdfs, organize_pdf
from localshift_py.core.settings import Settings
from localshift_py.core.workspace_convert import convert_image


def _make_png(path: Path, size=(20, 20)) -> Path:
    with Image.new("RGB", size, "teal") as img:
        img.save(path, format="PNG")
    return path


def _make_pdf(path: Path, width: float = 595, height: float = 842, *, rotate: int = 0) -> Path:
    with pymupdf.open() as doc:
        page = doc.new_page(width=width, height=height)
        if rotate:
            page.set_rotation(rotate)
        page.insert_text((20, min(40, max(12, height / 2))), "Test", fontsize=12)
        doc.save(path)
    return path


def test_pdf_valid_page_geometries_convert(tmp_path):
    """P10-3: A4, landscape, rotated, custom-sized, and inherited-MediaBox PDFs convert."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    for name, dims in (
        ("a4.pdf", dict(width=595, height=842)),
        ("landscape.pdf", dict(width=842, height=595)),
        ("rotated.pdf", dict(width=595, height=842, rotate=90)),
        ("custom.pdf", dict(width=320, height=480)),
    ):
        pdf_path = _make_pdf(tmp_path / name, **dims)
        outputs = convert(pdf_path, "PNG", out_dir=out_dir)
        assert len(outputs) == 1 and outputs[0].is_file()

    inherited = tmp_path / "inherited.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=500)
        page.insert_text((20, 40), "Inherited", fontsize=12)
        parent_kind, parent_val = doc.xref_get_key(page.xref, "Parent")
        assert parent_kind == "xref"
        parent_xref = int(parent_val.split()[0])
        doc.xref_set_key(parent_xref, "MediaBox", "[0 0 400 500]")
        doc.xref_set_key(page.xref, "MediaBox", "null")
        doc.save(inherited)

    outputs = convert(inherited, "PNG", out_dir=out_dir)
    assert len(outputs) == 1 and outputs[0].is_file()


@pytest.mark.parametrize("mediabox", ["[0 0 0 0]", "[0 0 0 100]", "[0 0 100 0]"])
def test_pdf_invalid_mediabox_rejected(tmp_path, mediabox):
    """P10-3: Zero/empty MediaBox variants are rejected before rasterization with no leftover files."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    pdf_path = tmp_path / "empty_box.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=100, height=100)
        doc.xref_set_key(page.xref, "MediaBox", mediabox)
        doc.save(pdf_path)

    with pytest.raises(CorruptFileError, match="invalid or excessively large page dimensions"):
        convert(pdf_path, "PNG", out_dir=out_dir)
    assert list(out_dir.iterdir()) == []


def test_pdf_fractional_dimensions_convert(tmp_path):
    """P10-3: Valid fractional dimensions rounding outward to >=1 px convert cleanly."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    pdf_path = tmp_path / "fractional.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=0.1, height=0.1)
        doc.save(pdf_path)

    outputs = convert(pdf_path, "PNG", out_dir=out_dir, settings=Settings(pdf_dpi=72))
    assert len(outputs) == 1 and outputs[0].is_file()
    with Image.open(outputs[0]) as img:
        assert img.size == (1, 1)


@pytest.mark.parametrize(
    "bad_rect",
    [
        pymupdf.Rect(0, 0, 0, 0),
        pymupdf.Rect(0, 0, float("inf"), 100),
        pymupdf.Rect(0, 0, float("nan"), 100),
    ],
)
def test_pdf_invalid_effective_rendering_dimensions_rejected(tmp_path, monkeypatch, bad_rect):
    """P10-3: Empty, infinite, or non-finite effective page.rect is rejected before get_pixmap()."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    pdf_path = _make_pdf(tmp_path / "valid_box.pdf", width=100, height=100)

    monkeypatch.setattr(pymupdf.Page, "rect", property(lambda self: bad_rect))
    with pytest.raises(CorruptFileError, match="invalid or excessively large page dimensions"):
        convert(pdf_path, "PNG", out_dir=out_dir, settings=Settings(pdf_dpi=72))
    assert list(out_dir.iterdir()) == []


def test_pdf_zero_scaled_matrix_rejected(tmp_path, monkeypatch):
    """P10-3: Zero-scaled rendering matrix producing 0-width/height bounds is rejected."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    pdf_path = _make_pdf(tmp_path / "valid_box.pdf", width=100, height=100)

    orig_matrix = pymupdf.Matrix
    monkeypatch.setattr(pymupdf, "Matrix", lambda *args, **kwargs: orig_matrix(0, 0))
    with pytest.raises(CorruptFileError, match="invalid or excessively large page dimensions"):
        convert(pdf_path, "PNG", out_dir=out_dir, settings=Settings(pdf_dpi=72))
    assert list(out_dir.iterdir()) == []


def test_pdf_oversized_and_scale_exceeded_rejected_before_pixmap(tmp_path, monkeypatch):
    """P10-3: Oversized finite boxes and DPI-scaled pixel excesses fail before get_pixmap()."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    called = False

    def fail_if_pixmap(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("get_pixmap must not be called for oversized pages")

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", fail_if_pixmap)

    huge_pdf = tmp_path / "huge.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=100, height=100)
        doc.xref_set_key(page.xref, "MediaBox", "[0 0 1000000 1000000]")
        doc.save(huge_pdf)

    with pytest.raises(SafetyLimitError, match="invalid or excessively large page dimensions"):
        convert(huge_pdf, "PNG", out_dir=out_dir)
    assert not called
    assert list(out_dir.iterdir()) == []

    scale_pdf = tmp_path / "scale_bomb.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=4000, height=4000)
        doc.save(scale_pdf)

    with pytest.raises(SafetyLimitError, match="invalid or excessively large page dimensions"):
        convert(scale_pdf, "PNG", out_dir=out_dir, settings=Settings(pdf_dpi=300))
    assert not called
    assert list(out_dir.iterdir()) == []


def test_decompression_bomb_warning_raises_safety_limit(tmp_path, monkeypatch):
    """P10-2: DecompressionBombWarning is treated as an error and raises SafetyLimitError."""
    # 120x120 = 14,400 px: between MAX_IMAGE_PIXELS (10,000) and 2*MAX (20,000),
    # which triggers DecompressionBombWarning rather than DecompressionBombError.
    img_path = _make_png(tmp_path / "bomb.png", size=(120, 120))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10_000)
    settings = Settings(output_dir=tmp_path, max_image_pixels=50_000_000)

    with pytest.raises(SafetyLimitError, match="decompression|pixel safety limit"):
        convert(img_path, "JPG", settings=settings)

    with pytest.raises(SafetyLimitError, match="pixel safety limit"):
        convert_image(img_path, "JPG", settings=settings)

    with pytest.raises(SafetyLimitError, match="pixel safety limit"):
        inspect_file(img_path, settings=settings)


def test_ancestor_symlink_rejected_for_input_and_output(tmp_path):
    """P07-1: Symlinked parent directories are rejected for both input and output."""
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    photo = _make_png(real_dir / "photo.png")
    link_dir = tmp_path / "link_dir"
    link_dir.symlink_to(real_dir)

    with pytest.raises(InvalidInputError, match="symbolic link"):
        convert(link_dir / "photo.png", "JPG", out_dir=real_dir)

    with pytest.raises(OutputError, match="symbolic link"):
        convert(photo, "JPG", out_dir=link_dir)


def test_pdf_actions_stripped_on_merge_and_organize(tmp_path):
    """P10-1: /JavaScript, /JS, /OpenAction, /AA, and /Launch are stripped before saving."""
    src = tmp_path / "active.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=200)
        page.insert_text((20, 40), "Hello", fontsize=12)
        cat = doc.pdf_catalog()
        doc.xref_set_key(cat, "OpenAction", "<</S /JavaScript /JS (app.alert('x'))>>")
        doc.xref_set_key(cat, "AA", "<</WC <</S /Launch /F (calc.exe)>>>>")
        doc.save(src)

    settings = Settings(output_dir=tmp_path)
    merged = merge_pdfs([src], settings=settings)
    split_out, = organize_pdf(src, "split", {"every_page": True}, settings=settings)
    extracted, = organize_pdf(src, "extract", {"pages": "1"}, settings=settings)
    reordered, = organize_pdf(src, "reorder", {"pages": "1"}, settings=settings)

    for out_path in (merged, split_out, extracted, reordered):
        with pymupdf.open(out_path) as out_doc:
            cat = out_doc.pdf_catalog()
            assert out_doc.xref_get_key(cat, "OpenAction")[0] == "null"
            assert out_doc.xref_get_key(cat, "AA")[0] == "null"
            for xref in range(1, out_doc.xref_length()):
                try:
                    keys = out_doc.xref_get_keys(xref)
                except Exception:
                    continue
                assert "JavaScript" not in keys
                assert "JS" not in keys
                assert "OpenAction" not in keys
                assert "AA" not in keys


@pytest.mark.skipif(sys.platform == 'win32', reason='Tests POSIX permission modes')
def test_workspace_window_ini_permissions(tmp_path):
    """P07-2: workspace-window.ini is 0o600 and its parent directory is 0o700."""
    PySide6 = pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from localshift_py.preferences import Preferences
    from localshift_py.ui.workspace.window import WorkspaceWindow

    app = QApplication.instance() or QApplication([])
    pref_path = tmp_path / "config" / "settings.json"

    class DummyController:
        adapter = SimpleNamespace(workspace_quit_action=False)
        workspace_only = False
        preference_path = pref_path
        prefs = Preferences()
        def quit(self): pass
        def edit_settings(self): pass

    win = WorkspaceWindow(DummyController())
    try:
        win.persist_geometry()
        ini_path = pref_path.with_name("workspace-window.ini")
        assert stat.S_IMODE(pref_path.parent.stat().st_mode) == 0o700
        if ini_path.exists():
            assert stat.S_IMODE(ini_path.stat().st_mode) == 0o600
    finally:
        win.close()
