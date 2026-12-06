import pytest

from localshift_py.core import formats
from localshift_py.core.errors import UnsupportedFormatError


def test_capabilities_are_independent_copies():
    first = formats.capabilities()
    assert first["PNG"].can_read and first["PNG"].can_write
    first.clear()
    assert formats.capabilities()["PNG"].can_write


@pytest.mark.parametrize("alias,expected", [(".jpg", "JPG"), ("jpeg", "JPEG"), (" tif ", "TIFF"), ("avif", "AVIF")])
def test_normalization(alias, expected):
    assert formats.normalize_format(alias) == expected


@pytest.mark.parametrize("value", ["", "EXE", "../../PNG", None])
def test_invalid_targets(value):
    with pytest.raises(UnsupportedFormatError):
        formats.normalize_format(value)


def test_intersection_and_no_same_extension():
    png = formats.available_targets(["photo.PNG"])
    jpg = formats.available_targets(["photo.jpg"])
    assert "PNG" not in png and "JPG" not in jpg and "JPEG" in jpg
    assert set(formats.available_targets(["photo.PNG", "photo.jpg"])) == set(png) & set(jpg)
    assert "PDF" in png


def test_pdf_targets():
    assert set(formats.available_targets(["document.pdf"])) == {"JPG", "JPEG", "PNG"}
    assert set(formats.available_targets(["document.pdf", "photo.png"])) == {"JPG", "JPEG"}


def test_tif_alias_allows_extension_conversion():
    assert "TIFF" in formats.available_targets(["photo.tif"])
    assert "TIFF" not in formats.available_targets(["photo.tiff"])


def test_invalid_selections(tmp_path):
    folder = tmp_path / "folder.png"
    folder.mkdir()
    link = tmp_path / "link.png"
    link.symlink_to(tmp_path / "missing.png")
    for paths in ([], [folder], [link], ["a.png", "b.exe"], ["a.svg"]):
        assert formats.available_targets(paths) == ()


def test_missing_codec_not_advertised(monkeypatch):
    caps = formats.capabilities()
    caps["HEIC"] = formats.Capability(False, False, "test", "not installed")
    monkeypatch.setattr(formats, "capabilities", lambda: caps)
    assert "HEIC" not in formats.available_targets(["a.png"])
    assert not formats.available_targets(["a.heic"])


def test_all_advertised_targets_writable():
    caps = formats.capabilities()
    for target in formats.available_targets(["a.png"]):
        assert caps[target].can_write
