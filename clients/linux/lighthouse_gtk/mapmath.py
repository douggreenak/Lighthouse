"""Web Mercator tiles (OpenStreetMap's scheme), free of GTK so it can be tested without a display."""
import math

TILE = 256
MAX_LAT = 85.0511287798


def world_px(lat, lon, zoom):
    """Pixel position of a point on the whole world map at `zoom` (x east, y south)."""
    lat = min(max(lat, -MAX_LAT), MAX_LAT)
    n = TILE * (2 ** zoom)
    x = (lon + 180.0) / 360.0 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def latlon(x, y, zoom):
    """The point at a world pixel position."""
    n = TILE * (2 ** zoom)
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, ((lon + 180.0) % 360.0) - 180.0


def visible_tiles(cx, cy, zoom, width, height):
    """[(tx, ty, screen_x, screen_y)] covering a view of width x height centred on world pixel (cx, cy)."""
    n = 2 ** zoom
    left, top = cx - width / 2, cy - height / 2
    out = []
    for ty in range(max(0, math.floor(top / TILE)), min(n - 1, math.floor((top + height - 1e-6) / TILE)) + 1):
        for tx in range(math.floor(left / TILE), math.floor((left + width - 1e-6) / TILE) + 1):
            out.append((tx % n, ty, tx * TILE - left, ty * TILE - top))
    return out


def fit(points, width, height, max_zoom=15, pad=60):
    """(lat, lon, zoom) that shows every point in a view of width x height."""
    if not points:
        return 20.0, 0.0, 2
    lats, lons = [p[0] for p in points], [p[1] for p in points]
    for z in range(max_zoom, 0, -1):
        xs = [world_px(la, lo, z) for la, lo in points]
        w = max(x for x, _ in xs) - min(x for x, _ in xs)
        h = max(y for _, y in xs) - min(y for _, y in xs)
        if w <= width - 2 * pad and h <= height - 2 * pad:
            break
    else:
        z = 1
    xs = [world_px(la, lo, z) for la, lo in points]
    cx = (max(x for x, _ in xs) + min(x for x, _ in xs)) / 2
    cy = (max(y for _, y in xs) + min(y for _, y in xs)) / 2
    lat, lon = latlon(cx, cy, z)
    return lat, lon, z


def cluster(points, zoom, radius=24):
    """Group (key, lat, lon) points that fall within `radius` pixels at `zoom`: [(lat, lon, [keys])]."""
    groups = []
    for key, la, lo in points:
        x, y = world_px(la, lo, zoom)
        for g in groups:
            if abs(g[0] - x) <= radius and abs(g[1] - y) <= radius:
                g[2].append(key)
                break
        else:
            groups.append([x, y, [key], la, lo])
    return [(g[3], g[4], g[2]) for g in groups]
