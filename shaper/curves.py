"""Validate point counts and simple outer polygon boundaries."""
import math

EPS = 1e-10

def validate_count(count):
    if type(count) is not int or not 3 <= count <= 16384:
        raise ValueError("Point count must be an integer between 3 and 16384.")


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p):
    return (abs(_cross(a, b, p)) <= EPS
            and min(a[0], b[0]) - EPS <= p[0] <= max(a[0], b[0]) + EPS
            and min(a[1], b[1]) - EPS <= p[1] <= max(a[1], b[1]) + EPS)


def _intersects(a, b, c, d):
    x1, x2, x3, x4 = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    if ((x1 > EPS and x2 < -EPS) or (x1 < -EPS and x2 > EPS)) and (
            (x3 > EPS and x4 < -EPS) or (x3 < -EPS and x4 > EPS)):
        return True
    return (_on_segment(a, b, c) or _on_segment(a, b, d)
            or _on_segment(c, d, a) or _on_segment(c, d, b))


def validate_polygon(points):
    count = len(points)
    if count < 3:
        raise ValueError("Contour must contain at least three distinct vertices.")
    area = sum(_cross([0, 0], p, points[(i + 1) % count]) for i, p in enumerate(points)) / 2
    if abs(area) < 1e-6:
        raise ValueError("Contour has zero or negligible area.")
    edges = []
    for i, a in enumerate(points):
        b, c = points[(i + 1) % count], points[(i + 2) % count]
        if math.dist(a, b) <= EPS:
            raise ValueError("Contour has a zero-length edge.")
        if abs(_cross(a, b, c)) <= EPS and sum((a[k] - b[k]) * (c[k] - b[k]) for k in (0, 1)) > EPS:
            raise ValueError("Contour overlaps itself at an adjacent edge.")
        edges.append((min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), i, a, b))
    active = []
    for edge in sorted(edges):
        left, right, bottom, top, i, a, b = edge
        active = [e for e in active if e[1] >= left - EPS]
        for other in active:
            _, _, low, high, j, c, d = other
            if (i - j) % count in (1, count - 1) or high < bottom - EPS or top < low - EPS:
                continue
            if _intersects(a, b, c, d):
                raise ValueError("Contour self-intersects; trace only one outer perimeter.")
        active.append(edge)

