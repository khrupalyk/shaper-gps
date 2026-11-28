"""Coordinate validation and normalization for figure outlines."""

import math


def validate_points(points):
    if not isinstance(points, (list, tuple)) or len(points) < 3:
        raise ValueError("An outline needs at least three [x, y] points.")
    clean = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("Each point must contain exactly two coordinates.")
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not math.isfinite(v) for v in point):
            raise ValueError("Coordinates must be finite numbers.")
        clean.append([float(v) for v in point])
    return clean


def normalize(points):
    """Center the bounding box at zero; uniformly scale its longest side to 2.

    This preserves aspect ratio. Bounding-box center is not the area centroid
    or arithmetic mean of the vertices for asymmetric outlines.
    """
    points = validate_points(points)
    low = [min(p[axis] for p in points) for axis in range(2)]
    high = [max(p[axis] for p in points) for axis in range(2)]
    center = [(a + b) / 2 for a, b in zip(low, high)]
    scale = max(b - a for a, b in zip(low, high)) / 2
    if not math.isfinite(scale) or scale <= 1e-12:
        raise ValueError("The outline must have nonzero extent.")
    result = [[(p[i] - center[i]) / scale for i in range(2)] for p in points]
    # Clamp only floating-point noise at the limits.
    return [[max(-1.0, min(1.0, v)) for v in p] for p in result]

