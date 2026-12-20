"""Monitor discovery via `xrandr --listmonitors` (works on Cinnamon/X11)."""
import os
import re
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Monitor:
    name: str
    x: int
    y: int
    w: int
    h: int
    w_mm: int = 0
    h_mm: int = 0
    primary: bool = False

    @property
    def aspect(self):
        return self.w / self.h


#  0: +*HDMI-0 1920/596x1080/335+1920+0  HDMI-0
_LINE = re.compile(r'^\s*\d+:\s+\+?(\*?)(\S+)\s+(\d+)/(\d+)x(\d+)/(\d+)([+-]\d+)([+-]\d+)')


def parse_listmonitors(text):
    mons = []
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            star, name, w, wmm, h, hmm, x, y = m.groups()
            mons.append(Monitor(name, int(x), int(y), int(w), int(h),
                                int(wmm), int(hmm), star == '*'))
    return mons


def query():
    """Connected monitors, primary first. Empty list if xrandr fails.

    BOOFPAPER_FAKE_MONITORS can hold `xrandr --listmonitors` lines separated
    by ';' to simulate a layout (handy for testing)."""
    fake = os.environ.get('BOOFPAPER_FAKE_MONITORS')
    if fake:
        text = fake.replace(';', '\n')
    else:
        try:
            text = subprocess.run(['xrandr', '--listmonitors'], capture_output=True,
                                  text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    mons = parse_listmonitors(text)
    return sorted(mons, key=lambda m: (not m.primary, m.x, m.y))


def layout_key(mons):
    return ' '.join(sorted(f'{m.name}={m.w}x{m.h}+{m.x}+{m.y}' for m in mons))


def canvas_size(mons):
    return max(m.x + m.w for m in mons), max(m.y + m.h for m in mons)


def physical_scales(mons):
    """Millimetres per pixel for each monitor, or None if the EDID sizes
    look unreliable (missing, wrong aspect, implausible density)."""
    scales = {}
    for m in mons:
        if m.w_mm <= 0 or m.h_mm <= 0:
            return None
        sx, sy = m.w_mm / m.w, m.h_mm / m.h
        if abs(sx / sy - 1) > 0.1 or not 0.03 <= sx <= 1.0:
            return None
        scales[m.name] = (sx + sy) / 2
    return scales
