"""Draws the README/website pictures: a laptop and a monitor, at their real
physical sizes, showing what BoofPaper renders. Usage:

    python3 docs/make_screenshots.py SPAN_IMAGE LEFT_IMAGE RIGHT_IMAGE OUT_DIR
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from boofpaper import monitors as M  # noqa: E402
from boofpaper.compose import compose_separate, compose_span, span_rects  # noqa: E402

DUAL = M.parse_listmonitors(' 0: +*HDMI-0 1920/596x1080/335+1920+0  HDMI-0\n'
                            ' 1: +eDP-1 1920/344x1080/194+0+216  eDP-1')
LAPTOP = M.parse_listmonitors(' 0: +*eDP-1 1920/344x1080/194+0+0  eDP-1')
BEZEL, LAPTOP_BEZEL = 14, 9    # mm
TILE_AREA = (0, 170, 900, 790)  # landing tiles: keep clear of the caption at the bottom


def backdrop(w, h):
    img = Image.new('RGB', (w, h))
    top, bottom = (34, 38, 52), (12, 13, 18)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return img


def scene(mons, desktop, w, h, gap=170, area=None):
    """Draw `desktop` (the composited canvas) on the screens of a laptop and monitor."""
    rects, _ = span_rects(DUAL, physical=True)
    ax0, ay0, ax1, ay1 = area or (0, 0, w, h)       # where on the picture the devices go
    # Spread the two devices apart a little (bezels) and sit them on one desk line.
    place = {}
    for m in DUAL:
        x0, y0, x1, y1 = rects[m.name]
        dx = -gap / 2 if m.name == 'eDP-1' else gap / 2
        place[m.name] = (x0 + dx, y0, x1 + dx, y1)
    desk = max(r[3] for r in place.values()) + 60       # mm: monitor stand height
    xs = [v for r in place.values() for v in (r[0], r[2])]
    ys = [v for r in place.values() for v in (r[1], r[3])] + [desk + 10]
    sx0, sx1, sy0, sy1 = min(xs) - 40, max(xs) + 40, min(ys) - 40, max(ys) + 40
    aw, ah = ax1 - ax0, ay1 - ay0
    s = min(aw / (sx1 - sx0), ah / (sy1 - sy0))
    ox = ax0 + (aw - (sx1 - sx0) * s) / 2 - sx0 * s
    oy = ay0 + (ah - (sy1 - sy0) * s) / 2 - sy0 * s

    def px(x, y):
        return (round(x * s + ox), round(y * s + oy))

    img = backdrop(w, h)
    shadow = Image.new('L', (w, h), 0)
    sd = ImageDraw.Draw(shadow)
    d = ImageDraw.Draw(img)
    names = {m.name for m in mons}
    for name, (x0, y0, x1, y1) in place.items():
        b = LAPTOP_BEZEL if name == 'eDP-1' else BEZEL
        sd.rectangle([px(x0 - b, y0 - b), px(x1 + b, y1 + b)], fill=150)
    img.paste((0, 0, 0), mask=shadow.filter(ImageFilter.GaussianBlur(24)))
    for name, (x0, y0, x1, y1) in place.items():
        if name == 'eDP-1':
            b = LAPTOP_BEZEL
            deck = y1 + b + 18
            cx = (x0 + x1) / 2
            d.polygon([px(cx - 60, desk), px(cx + 60, desk), px(cx + 25, deck), px(cx - 25, deck)],
                      fill=(40, 41, 46))                           # laptop riser
            d.polygon([px(x0 - 30, deck), px(x1 + 30, deck), px(x1 + 6, y1 + b), px(x0 - 6, y1 + b)],
                      fill=(58, 60, 66))                           # keyboard deck
            d.rectangle([px(x0 - 30, deck), px(x1 + 30, deck + 6)], fill=(44, 45, 50))
            d.rectangle([px(cx - 90, desk - 5), px(cx + 90, desk + 4)], fill=(48, 49, 55))
        else:
            b = BEZEL
            cx = (x0 + x1) / 2
            d.rectangle([px(cx - 18, y1), px(cx + 18, desk)], fill=(40, 41, 46))   # stand
            d.rectangle([px(cx - 110, desk - 5), px(cx + 110, desk + 4)], fill=(48, 49, 55))
        d.rounded_rectangle([px(x0 - b, y0 - b), px(x1 + b, y1 + b)], radius=round(6 * s),
                            fill=(20, 20, 23), outline=(70, 72, 80), width=max(1, round(s)))
        tl, br = px(x0, y0), px(x1, y1)
        m = next((m for m in mons if m.name == name), None)
        if name in names:
            crop = desktop.crop((m.x, m.y, m.x + m.w, m.y + m.h))
            img.paste(crop.resize((br[0] - tl[0], br[1] - tl[1]), Image.Resampling.LANCZOS), tl)
        else:
            d.rectangle([tl, br], fill=(8, 8, 10))                 # unplugged: dark
    return img


def main(span_img, left_img, right_img, out):
    os.makedirs(out, exist_ok=True)
    span = compose_span(DUAL, span_img)
    sep = compose_separate(DUAL, {'eDP-1': left_img, 'HDMI-0': right_img})
    lap = compose_separate(LAPTOP, {'eDP-1': left_img})
    shots = {
        'span': scene(DUAL, span, 1600, 760),
        'separate': scene(DUAL, sep, 1600, 760),
        'unplugged': scene(LAPTOP, lap, 1600, 760),
        'tile-span': scene(DUAL, span, 900, 1200, gap=110, area=TILE_AREA),
        'tile-separate': scene(DUAL, sep, 900, 1200, gap=110, area=TILE_AREA),
    }
    for name, img in shots.items():
        img.save(os.path.join(out, f'{name}.jpg'), quality=88, optimize=True, progressive=True)
        print(os.path.join(out, f'{name}.jpg'), img.size)


if __name__ == '__main__':
    main(*sys.argv[1:5])
