"""Spherical azimuthal equidistant projection, mirrored in map_ui/geometry.js."""
import math

from shapely.geometry import LineString, Point, Polygon

EARTH_RADIUS = 6371008.8


def validate_points(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 16384:
        raise ValueError("Supply 3–16,384 coordinate pairs.")
    clean = []
    for pair in points:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Each point must be an [x, y] pair.")
        if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or abs(n) > 1.000001 for n in pair):
            raise ValueError("Coordinates must be finite numbers between -1 and 1.")
        clean.append(tuple(float(n) for n in pair))
    if clean[-1] == clean[0]:
        clean.pop()
    if len(set(clean)) < 3:
        raise ValueError("The figure needs three distinct points.")
    polygon = Polygon(clean)
    if not polygon.is_valid or polygon.area < 1e-10:
        raise ValueError("Use one nonzero-area closed outline without self-intersections.")
    return clean


def local_points(points, size_m, rotation_deg):
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    bottom, top = min(p[1] for p in points), max(p[1] for p in points)
    scale = size_m / max(right - left, top - bottom)
    cx, cy = (left + right) / 2, (bottom + top) / 2
    angle = math.radians(rotation_deg)
    c, s = math.cos(angle), math.sin(angle)
    return [((x-cx)*scale*c + (y-cy)*scale*s, -(x-cx)*scale*s + (y-cy)*scale*c) for x, y in points]


def unproject(x, y, center):
    lon0, lat0 = map(math.radians, center)
    rho = math.hypot(x, y)
    if rho < 1e-12:
        return list(center)
    c = rho / EARTH_RADIUS
    lat = math.asin(math.cos(c)*math.sin(lat0) + y*math.sin(c)*math.cos(lat0)/rho)
    lon = lon0 + math.atan2(x*math.sin(c), rho*math.cos(lat0)*math.cos(c)-y*math.sin(lat0)*math.sin(c))
    return [(math.degrees(lon) + 180) % 360 - 180, math.degrees(lat)]


def project(lon, lat, center):
    lon0, lat0 = map(math.radians, center)
    lon, lat = math.radians(lon), math.radians(lat)
    dl = lon-lon0
    c = math.acos(max(-1, min(1, math.sin(lat0)*math.sin(lat)+math.cos(lat0)*math.cos(lat)*math.cos(dl))))
    k = 1 if c < 1e-10 else c / math.sin(c)
    return (EARTH_RADIUS*k*math.cos(lat)*math.sin(dl), EARTH_RADIUS*k*(math.cos(lat0)*math.sin(lat)-math.sin(lat0)*math.cos(lat)*math.cos(dl)))


def outline_geometry(points, center, size_m, rotation_deg):
    local = local_points(points, size_m, rotation_deg)
    coords = [unproject(*p, center) for p in local]
    return local, {"type": "LineString", "coordinates": coords + [coords[0]]}


def initial_anchors(line, count=24):
    """Corners survive RDP simplification; largest perimeter gaps fill the budget."""
    budget = min(count, max(3, len(line.coords)-1))
    lo, hi = 0.0, line.length
    for _ in range(32):
        tolerance = (lo+hi)/2
        simplified = line.simplify(tolerance, preserve_topology=True)
        if len(simplified.coords)-1 > budget:
            lo = tolerance
        else:
            hi = tolerance
    distances = {0.0}
    for point in line.simplify(hi, preserve_topology=True).coords[:-1]:
        distances.add(line.project(Point(point)))
    while len(distances) < budget:
        ordered = sorted(distances) + [line.length]
        a, b = max(zip(ordered, ordered[1:]), key=lambda ab: ab[1]-ab[0])
        distances.add((a+b)/2)
    return sorted(distances)


def refine_anchors(line, distances, route, budget=49):
    """Add midpoint anchors, worst missed sections first, preserving traversal order."""
    result = set(distances)
    ranked = []
    for a, b in zip(distances, distances[1:]+[line.length]):
        samples = [(a+(b-a)*f) for f in (.25, .5, .75)]
        d = max(samples, key=lambda s: route.distance(line.interpolate(s)))
        ranked.append((route.distance(line.interpolate(d)), d))
    for _, d in sorted(ranked, reverse=True):
        if len(result) >= budget:
            break
        result.add(d)
    return sorted(result)


def fit_metrics(ideal, route, tolerance):
    # Fixed metric sampling avoids bias from unequal provider vertex density.
    distances = []
    for a, b in ((ideal, route), (route, ideal)):
        n = min(2048, max(256, math.ceil(a.length/10)))
        distances.extend(b.distance(a.interpolate(i*a.length/n)) for i in range(n))
    distances.sort()
    p95 = distances[math.ceil(.95*len(distances))-1]
    ratio = route.length / ideal.length
    return {"deviation_p95_m": round(p95, 2), "length_ratio": round(ratio, 4),
            "poor_fit": p95 > tolerance or ratio > 1.5, "tolerance_m": tolerance}
