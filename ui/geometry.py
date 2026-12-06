"""Qt-free rounded annular sectors, ported from Swift RadialGeometry.

Coordinates are relative to the hub: +x right, +y down. Public angles
are clockwise from twelve. Arc angles are radians clockwise from +x.
"""
from dataclasses import dataclass
from functools import lru_cache
from math import asin, atan2, ceil, cos, degrees, hypot, isfinite, pi, radians, sin, sqrt
from .theme import INNER_RADIUS, OUTER_RADIUS, CORNER_RADIUS, GAP, MAX_PETALS

Point = tuple[float, float]
TAU = 2 * pi
# Fine tessellation is only for pure-math hit testing; Qt paints true arcs.
_SAMPLE_STEP = radians(0.5)
_EPS = 1e-9

@dataclass(frozen=True, slots=True)
class Arc:
    center: Point
    radius: float
    start: float
    end: float

    def points(self) -> tuple[Point, ...]:
        steps = max(1, ceil(abs(self.end - self.start) / _SAMPLE_STEP))
        x, y = self.center
        return tuple((x + self.radius * cos(a), y + self.radius * sin(a))
                     for i in range(steps + 1)
                     for a in (self.start + (self.end - self.start) * i / steps,))

@dataclass(frozen=True, slots=True)
class Petal:
    index: int
    start: float
    end: float
    arcs: tuple[Arc, ...]
    polygon: tuple[Point, ...]

    @property
    def middle(self) -> float:
        return (self.start + self.end) / 2


def polar(radius: float, angle: float) -> Point:
    a = radians(angle)
    return radius * sin(a), -radius * cos(a)


def angles(index: int, count: int) -> tuple[float, float]:
    if not 1 <= count <= MAX_PETALS or not 0 <= index < count:
        raise ValueError("Petal index/count out of range (1–12).")
    step = 360 / count
    return index * step - step / 2, index * step + step / 2


def _sector(start: float, end: float, ri: float, ro: float,
            corner: float, gap: float) -> tuple[Arc, ...]:
    span = radians(end - start)
    h, s = gap / 2, sin(span / 2)
    if h >= ri * s:
        raise ValueError("Gap is too large for the sector.")
    # At 180 degrees the inner bisector bound is infinite; omit it.
    bounds = [corner, (ro - ri) / 2 - 0.0001, (ro * s - h) / (1 + s) * .999]
    if 1 - s > _EPS:
        bounds.append((ri * s - h) / (1 - s) * .999)
    c = max(0, min(bounds))
    a, b = radians(start) - pi / 2, radians(end) - pi / 2

    def center(angle: float, radius: float, side: int) -> Point:
        v = h + c
        u = sqrt(max(0, radius * radius - v * v))
        return u*cos(angle) - side*v*sin(angle), u*sin(angle) + side*v*cos(angle)

    os, oe = center(a, ro-c, 1), center(b, ro-c, -1)
    ins, ine = center(a, ri+c, 1), center(b, ri+c, -1)
    ao, bo = a + asin((h+c)/(ro-c)), b - asin((h+c)/(ro-c))
    ai, bi = a + asin((h+c)/(ri+c)), b - asin((h+c)/(ri+c))
    # Straight tangent sides connect adjacent arcs. Zero-radius fillets
    # degenerate to points; the Qt adapter handles these explicitly.
    return (Arc((0, 0), ro, ao, bo), Arc(oe, c, bo, b+pi/2),
            Arc(ine, c, b+pi/2, bi+pi), Arc((0, 0), ri, bi, ai),
            Arc(ins, c, ai+pi, a+3*pi/2), Arc(os, c, a-pi/2, ao))


@lru_cache(maxsize=64)
def petals(count: int, inner: float = INNER_RADIUS, outer: float = OUTER_RADIUS,
           corner: float = CORNER_RADIUS, gap: float = GAP) -> tuple[Petal, ...]:
    if not isinstance(count, int) or not 1 <= count <= MAX_PETALS:
        raise ValueError("Expected 1–12 petals.")
    if not all(isfinite(v) for v in (inner, outer, corner, gap)) or not (0 < inner < outer and corner >= 0 and gap >= 0):
        raise ValueError("Invalid ring dimensions.")
    result = []
    for i in range(count):
        a, b = angles(i, count)
        # One petal is a complete annulus, with no artificial seam or gap.
        arcs = ((Arc((0, 0), outer, 0, TAU), Arc((0, 0), inner, TAU, 0))
                if count == 1 else _sector(a, b, inner, outer, corner, gap))
        polygon = tuple(p for arc in arcs for p in arc.points()) if count > 1 else ()
        result.append(Petal(i, a, b, arcs, polygon))
    return tuple(result)


def _contains(point: Point, polygon: tuple[Point, ...]) -> bool:
    """Even-odd polygon containment, including the sampled boundary."""
    x, y = point
    inside = False
    ax, ay = polygon[-1]
    for bx, by in polygon:
        dx, dy = bx-ax, by-ay
        length = dx*dx + dy*dy
        if length > _EPS and abs((x-ax)*dy - (y-ay)*dx) <= _EPS:
            dot = (x-ax)*dx + (y-ay)*dy
            if -_EPS <= dot <= length + _EPS:
                return True
        if (ay > y) != (by > y) and x < ax + (y-ay)*dx/dy:
            inside = not inside
        ax, ay = bx, by
    return inside


def hit_test(point: Point, count: int, inner: float = INNER_RADIUS,
             outer: float = OUTER_RADIUS, corner: float = CORNER_RADIUS,
             gap: float = GAP) -> int | None:
    if count == 0:
        return None
    shapes = petals(count, inner, outer, corner, gap)
    x, y = point
    radius = hypot(x, y)
    if not isfinite(radius) or radius < inner or radius > outer:
        return None
    if count == 1:
        return 0
    step = 360 / count
    i = min(count-1, int(((degrees(atan2(x, -y)) + step/2) % 360) / step))
    # Test the actual rounded outline, not just the angular wedge.
    return i if _contains(point, shapes[i].polygon) else None
