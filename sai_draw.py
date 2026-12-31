"""Raster drawing helpers. Coordinates are in document canvas pixels."""
import math
import os

from PIL import Image, ImageColor, ImageDraw, ImageFont


def _color(value):
    try:
        return ImageColor.getcolor(value, "RGBA")
    except (ValueError, TypeError) as exc:
        raise ValueError("Use a color name, #RRGGBB or #RRGGBBAA") from exc


def _number(value):
    value = float(value)
    if not math.isfinite(value) or abs(value) > 10_000_000:
        raise ValueError("Coordinates must be finite and within +/- 10000000")
    return value


def _points(points, minimum=1):
    if not minimum <= len(points) <= 10000:
        raise ValueError(f"Expected {minimum} to 10000 points")
    if any(len(p) != 2 for p in points):
        raise ValueError("Each point must contain [x, y]")
    return [(_number(p[0]), _number(p[1])) for p in points]


def _width(width):
    width = _number(width)
    if not 0 < width <= 2048:
        raise ValueError("Width must be greater than 0 and at most 2048")
    return width


def _paint(image, origin, bounds, painter):
    """Render only the intersecting rectangle; return image and canvas bbox."""
    ox, oy = origin
    l = max(0, math.floor(bounds[0] - ox))
    t = max(0, math.floor(bounds[1] - oy))
    r = min(image.width, math.ceil(bounds[2] - ox))
    b = min(image.height, math.ceil(bounds[3] - oy))
    if l >= r or t >= b:
        raise ValueError("Drawing does not intersect the layer")
    area = (r - l) * (b - t)
    if area > 32_000_000:
        raise ValueError("Drawing area exceeds 32 million pixels")
    scale = 3 if area <= 4_000_000 else 2 if area <= 12_000_000 else 1
    overlay = Image.new("RGBA", ((r - l) * scale, (b - t) * scale))
    draw = ImageDraw.Draw(overlay)

    def point(x, y):
        return (x - ox - l) * scale, (y - oy - t) * scale

    painter(draw, point, scale)
    if scale != 1:
        overlay = overlay.resize((r - l, b - t), Image.Resampling.LANCZOS)
    box = overlay.getbbox()
    if box is None:
        return image, None
    image.alpha_composite(overlay, (l, t))
    return image, [ox + l + box[0], oy + t + box[1],
                   ox + l + box[2], oy + t + box[3]]


def paste(image, origin, png_path, x, y, opacity):
    """Composite the intersection of a PNG and a layer, in canvas coordinates."""
    if not 0 <= opacity <= 100:
        raise ValueError("opacity must be 0..100")
    ox, oy = origin
    with Image.open(png_path, formats=("PNG",)) as src:
        left, top = max(x, ox), max(y, oy)
        right = min(x + src.width, ox + image.width)
        bottom = min(y + src.height, oy + image.height)
        if left >= right or top >= bottom or opacity == 0:
            return image, None
        patch = src.crop((left - x, top - y, right - x, bottom - y)).convert("RGBA")
    if opacity < 100:
        patch.putalpha(patch.getchannel("A").point(lambda a: a * opacity // 100))
    box = patch.getchannel("A").getbbox()
    if box is None:
        return image, None
    image.alpha_composite(patch, (left - ox, top - oy))
    return image, [left + box[0], top + box[1], left + box[2], top + box[3]]


def brush(image, origin, points, color, width, pressures=None):
    pts = _points(points)
    width = _width(width)
    col = _color(color)
    if pressures is None:
        pressures = [1.0] * len(pts)
    if len(pressures) != len(pts) or any(not math.isfinite(p) or not 0 <= p <= 1 for p in pressures):
        raise ValueError("pressures must match points and be between 0 and 1")
    radii = [width * p / 2 for p in pressures]
    pad = width / 2 + 3
    bounds = (min(x for x, _ in pts) - pad, min(y for _, y in pts) - pad,
              max(x for x, _ in pts) + pad, max(y for _, y in pts) + pad)

    def paint(d, point, s):
        for i in range(1, len(pts)):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            length = math.hypot(x1 - x0, y1 - y0)
            if length:
                nx, ny = -(y1 - y0) / length, (x1 - x0) / length
                a, b = radii[i - 1], radii[i]
                d.polygon([point(x0 + nx*a, y0 + ny*a), point(x1 + nx*b, y1 + ny*b),
                           point(x1 - nx*b, y1 - ny*b), point(x0 - nx*a, y0 - ny*a)], fill=col)
        for (x, y), rad in zip(pts, radii):
            if rad > 0:
                d.ellipse([point(x-rad, y-rad), point(x+rad, y+rad)], fill=col)
    return _paint(image, origin, bounds, paint)


def shape(image, origin, box, kind, fill_color, outline_color, width):
    if len(box) != 4:
        raise ValueError("box must be [x0, y0, x1, y1]")
    x0, y0, x1, y1 = map(_number, box)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("box must have positive width and height")
    width = _width(width)
    fill = _color(fill_color) if fill_color else None
    outline = _color(outline_color) if outline_color else None
    if fill is None and outline is None:
        raise ValueError("Provide a fill or outline color")

    def paint(d, point, s):
        method = d.ellipse if kind == "ellipse" else d.rectangle
        method([point(x0, y0), point(x1, y1)], fill=fill, outline=outline,
               width=max(1, round(width * s)))
    return _paint(image, origin, (x0-3, y0-3, x1+3, y1+3), paint)


def bezier(image, origin, points, color, width):
    pts = _points(points, 4)
    if len(pts) != 4:
        raise ValueError("A cubic Bezier requires exactly four points")
    length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    count = max(12, min(4096, math.ceil(length / 2)))
    curve = []
    for i in range(count + 1):
        t = i / count
        u = 1 - t
        curve.append([u**3*pts[0][j] + 3*u*u*t*pts[1][j] +
                      3*u*t*t*pts[2][j] + t**3*pts[3][j] for j in range(2)])
    return brush(image, origin, curve, color, width)


def text(image, origin, x, y, value, color, size, font_path=""):
    x, y = _number(x), _number(y)
    if not value or len(value) > 2000 or not 1 <= size <= 512:
        raise ValueError("Text must have 1 to 2000 characters; size must be 1 to 512")
    col = _color(color)
    if font_path:
        font = ImageFont.truetype(font_path, size)
    else:
        candidates = [os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", "msyh.ttc"),
                      "DejaVuSans.ttf"]
        for path in candidates:
            try:
                font = ImageFont.truetype(path, size)
                break
            except OSError:
                pass
        else:
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:
                font = ImageFont.load_default()
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    spacing = max(1, size // 5)
    bbox = probe.multiline_textbbox((0, 0), value, font=font, spacing=spacing)
    width, height = max(1, bbox[2]-bbox[0]), max(1, bbox[3]-bbox[1])

    def paint(d, point, s):
        # Render the font at the same scale as the drawing surface.
        scaled = font.font_variant(size=size*s) if hasattr(font, "font_variant") else font
        bb = d.multiline_textbbox((0, 0), value, font=scaled, spacing=spacing*s)
        px, py = point(x, y)
        d.multiline_text((px-bb[0], py-bb[1]), value, font=scaled, fill=col, spacing=spacing*s)
    return _paint(image, origin, (x-3, y-3, x+width+6, y+height+6), paint)


def fill(image, origin, x, y, color, tolerance):
    x, y = _number(x), _number(y)
    px, py = math.floor(x-origin[0]), math.floor(y-origin[1])
    if not (0 <= px < image.width and 0 <= py < image.height):
        raise ValueError("Fill seed is outside the layer")
    if not 0 <= tolerance <= 1020:
        raise ValueError("Tolerance must be between 0 and 1020")
    col = _color(color)
    old = image.getpixel((px, py))
    if sum(abs(a-b) for a, b in zip(old, col)) <= tolerance:
        return image, None
    if image.readonly:
        image = image.copy()
    ImageDraw.floodfill(image, (px, py), col, thresh=tolerance)
    # Flood fill can reach any edge; report the layer bounds.
    return image, [origin[0], origin[1], origin[0]+image.width, origin[1]+image.height]
