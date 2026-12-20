"""Build the single desktop-sized image that Cinnamon shows in 'spanned' mode.

Cinnamon can only show one picture. To get a different image per screen
(or one image spanned with physical-size correction) we paint every monitor's
part onto one canvas the size of the whole X screen. HydraPaper and
Superpaper use the same approach.
"""
import math

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from .monitors import canvas_size, physical_scales

LANCZOS = Image.Resampling.LANCZOS


def load(path, hint=None):
    """Open an image upright in RGB. `hint` (pixels) lets JPEGs decode at a
    reduced scale that is still at least that big on the short side."""
    img = Image.open(path)
    if hint and img.format == 'JPEG':
        img.draft('RGB', (hint, hint))
    img = ImageOps.exif_transpose(img)
    if img.mode != 'RGB':
        if 'A' in img.getbands() or 'transparency' in img.info:
            img = img.convert('RGBA')
            bg = Image.new('RGBA', img.size, (0, 0, 0, 255))
            img = Image.alpha_composite(bg, img)
        img = img.convert('RGB')
    return img


def cover_box(iw, ih, w, h):
    """Centred source box of an iw x ih image that fills w x h when scaled."""
    s = max(w / iw, h / ih)
    bw, bh = min(iw, w / s), min(ih, h / s)    # min(): float fuzz must not leave the image
    x0, y0 = max(0.0, (iw - bw) / 2), max(0.0, (ih - bh) / 2)
    return (x0, y0, x0 + bw, y0 + bh)


def visible_fraction(iw, ih, w, h):
    """How much of the image survives a fill-and-crop into w x h."""
    a, b = iw / ih, w / h
    return min(a / b, b / a)


def fit_image(img, w, h, fit='auto', bg='#000000'):
    iw, ih = img.size
    if fit == 'auto':
        fit = 'zoom' if visible_fraction(iw, ih, w, h) >= 0.7 else 'blur'
    if fit == 'zoom':
        return img.resize((w, h), LANCZOS, box=cover_box(iw, ih, w, h))

    s = min(w / iw, h / ih)
    fw, fh = max(1, round(iw * s)), max(1, round(ih * s))
    fg = img.resize((fw, fh), LANCZOS)
    if fit == 'blur':
        small = img.resize((max(1, w // 8), max(1, h // 8)), Image.Resampling.BILINEAR,
                           box=cover_box(iw, ih, w, h))
        base = small.filter(ImageFilter.GaussianBlur(4)).resize((w, h), Image.Resampling.BICUBIC)
        base = ImageEnhance.Brightness(base.filter(ImageFilter.GaussianBlur(6))).enhance(0.6)
    else:
        base = Image.new('RGB', (w, h), bg)
    base.paste(fg, ((w - fw) // 2, (h - fh) // 2))
    return base


def compose_separate(mons, images, fit='auto', bg='#000000'):
    """images: {monitor name: path}. Same path on several monitors is loaded once."""
    canvas = Image.new('RGB', canvas_size(mons), bg)
    loaded = {}
    for m in mons:
        path = images[m.name]
        hint = max(m.w, m.h)
        if path not in loaded or loaded[path][1] < hint:
            loaded[path] = (load(path, hint), hint)
        canvas.paste(fit_image(loaded[path][0], m.w, m.h, fit, bg), (m.x, m.y))
    return canvas


def span_rects(mons, physical=True):
    """Each monitor's rectangle in 'span space', plus the bounding box.

    Pixel mode: span space = screen pixels. Physical mode (when EDID sizes are
    sane): each monitor keeps its pixel centre (scaled by the average mm/px)
    but gets its real physical size, so a picture looks continuous across a
    dense laptop panel and a big external screen."""
    scales = physical_scales(mons) if physical else None
    if scales and max(scales.values()) / min(scales.values()) < 1.05:
        scales = None  # same density everywhere: identical to pixel mode
    rects = {}
    if scales:
        avg = sum(scales.values()) / len(scales)
        for m in mons:
            cx, cy = (m.x + m.w / 2) * avg, (m.y + m.h / 2) * avg
            hw, hh = m.w * scales[m.name] / 2, m.h * scales[m.name] / 2
            rects[m.name] = (cx - hw, cy - hh, cx + hw, cy + hh)
    else:
        for m in mons:
            rects[m.name] = (m.x, m.y, m.x + m.w, m.y + m.h)
    bbox = (min(r[0] for r in rects.values()), min(r[1] for r in rects.values()),
            max(r[2] for r in rects.values()), max(r[3] for r in rects.values()))
    return rects, bbox


def span_boxes(mons, iw, ih, physical=True):
    """Source box (in image pixels) for each monitor when an iw x ih image is
    scaled to cover the whole span and centred."""
    rects, (bx0, by0, bx1, by1) = span_rects(mons, physical)
    bw, bh = bx1 - bx0, by1 - by0
    s = max(bw / iw, bh / ih)           # span units per image pixel
    ox, oy = (iw * s - bw) / 2, (ih * s - bh) / 2
    boxes = {}
    for name, (rx0, ry0, rx1, ry1) in rects.items():
        boxes[name] = (max(0.0, (rx0 - bx0 + ox) / s), max(0.0, (ry0 - by0 + oy) / s),
                       min(iw, (rx1 - bx0 + ox) / s), min(ih, (ry1 - by0 + oy) / s))
    return boxes


def span_quality(mons, iw, ih, physical=True):
    """(upscale, kept) for spanning an iw x ih image: upscale is the worst
    screen-pixels-per-image-pixel (above 1 means enlarged, softer), kept is the
    fraction of the picture that survives cropping to the span's shape."""
    boxes = span_boxes(mons, iw, ih, physical)
    upscale = max(max(m.w / (b[2] - b[0]), m.h / (b[3] - b[1]))
                  for m in mons for b in [boxes[m.name]])
    _, (x0, y0, x1, y1) = span_rects(mons, physical)
    return upscale, visible_fraction(iw, ih, x1 - x0, y1 - y0)


def compose_span(mons, path, physical=True, bg='#000000'):
    img = load(path)
    boxes = span_boxes(mons, *img.size, physical)
    canvas = Image.new('RGB', canvas_size(mons), bg)
    for m in mons:
        canvas.paste(img.resize((m.w, m.h), LANCZOS, box=boxes[m.name]), (m.x, m.y))
    return canvas


def log_dist(a, b):
    return abs(math.log(a / b))
