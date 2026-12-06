"""Pure math tests runnable without Qt or a display."""
from math import hypot, isfinite, nan, inf
import pytest
from localshift_py.ui.geometry import angles, hit_test, petals, polar
from localshift_py.ui import theme

@pytest.mark.parametrize("count", range(1, 13))
def test_equal_angles_and_clockwise_centers(count):
    shapes = petals(count)
    assert len(shapes) == count
    for i, p in enumerate(shapes):
        start, end = angles(i, count)
        assert end-start == pytest.approx(360/count)
        assert p.middle == pytest.approx(i*360/count)
        assert hit_test(polar(96, p.middle), count) == i
        assert all(isfinite(v) for arc in p.arcs for v in (*arc.center, arc.radius, arc.start, arc.end))
        assert all(arc.radius >= 0 for arc in p.arcs)

@pytest.mark.parametrize("count", range(2, 13))
def test_uniform_gap_and_rounded_corners(count):
    for p in petals(count):
        # The gap is measured perpendicular to the radial boundary.
        for r in (52.1, 70, 96, 120, 139.9):
            assert hit_test(polar(r, p.end), count) is None
        # Either side of the boundary, inside its 2.5-point half-gap.
        for offset in (-1, 1):
            assert hit_test(polar(96, p.end+offset), count) is None
        # Original sharp corners are cut away.
        assert hit_test(polar(139.9, p.start+1), count) is None
        assert hit_test(polar(52.1, p.start+3), count) is None

@pytest.mark.parametrize("count", range(1, 13))
def test_hub_exterior_and_wrap(count):
    for angle in (-720, -360.1, -.1, 0, .1, 359.9, 360, 720):
        assert hit_test(polar(96, angle), count) == 0
    for angle in range(0, 360, 15):
        for r in (0, 25, 51.999, 140.001, 170, 500):
            assert hit_test(polar(r, angle), count) is None

@pytest.mark.parametrize("count", (1, 2, 3, 5, 9, 12))
def test_radial_fill_is_contiguous(count):
    for angle in range(0, 360, 3):
        ended = entered = False
        for radius in range(50, 143, 2):
            hit = hit_test(polar(radius, angle), count)
            if hit is not None:
                assert not ended
                entered = True
            elif entered:
                ended = True


def test_single_annulus_has_no_artificial_gap():
    for a in range(360):
        assert hit_test(polar(96, a), 1) == 0
    assert hit_test((0, -52), 1) == 0
    assert hit_test((0, -140), 1) == 0


def test_two_petals_are_top_and_bottom():
    assert hit_test((0, -96), 2) == 0
    assert hit_test((0, 96), 2) == 1
    assert hit_test((96, 0), 2) is None
    assert hit_test((-96, 0), 2) is None

@pytest.mark.parametrize("count", (-1, 0, 13, 100))
def test_invalid_count(count):
    with pytest.raises(ValueError):
        petals(count)

@pytest.mark.parametrize("kwargs", ({"inner": 0}, {"outer": 50}, {"corner": -1}, {"gap": -1}, {"gap": 200}, {"inner": nan}))
def test_invalid_dimensions(kwargs):
    with pytest.raises(ValueError):
        petals(5, **kwargs)

@pytest.mark.parametrize("point", ((nan, 0), (inf, 0), (0, -inf)))
def test_nonfinite_points(point):
    assert hit_test(point, 5) is None


def test_empty_menu_and_zero_corner():
    assert hit_test((0, -96), 0) is None
    assert hit_test((0, -96), 5, corner=0) == 0


def test_theme_dimensions():
    assert (theme.WINDOW_SIZE, theme.OUTER_RADIUS, theme.INNER_RADIUS, theme.GAP, theme.CORNER_RADIUS) == (340, 140, 52, 5, 15)
