"""Finding images in folders, with a persistent cache of their dimensions."""
import json
import os
import time

from PIL import Image

from .config import CACHE_DIR

EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.jxl', '.avif'}
_ROTATED = {5, 6, 7, 8}  # EXIF orientations that swap width/height


class Library:
    def __init__(self, cache_file=CACHE_DIR / 'dimensions.json'):
        self.cache_file = cache_file
        self._listings = {}
        self._dirty = False
        try:
            self._dims = json.loads(cache_file.read_text())
        except (OSError, ValueError):
            self._dims = {}

    def images(self, folder, recursive=True):
        """Image paths in folder (sorted); re-scanned at most once a minute."""
        if not folder or not os.path.isdir(folder):
            return []
        key = (folder, recursive)
        hit = self._listings.get(key)
        if hit and time.monotonic() - hit[0] < 60:
            return hit[1]
        found = []
        if recursive:
            for root, dirs, files in os.walk(folder, followlinks=True):
                dirs[:] = [d for d in dirs if not d.startswith('.')]
                found += [os.path.join(root, f) for f in files
                          if os.path.splitext(f)[1].lower() in EXTS]
        else:
            found = [e.path for e in os.scandir(folder)
                     if e.is_file() and os.path.splitext(e.name)[1].lower() in EXTS]
        found.sort()
        self._listings[key] = (time.monotonic(), found)
        return found

    def size(self, path):
        """(width, height) as displayed (EXIF rotation applied), or None if unreadable."""
        try:
            mtime = os.stat(path).st_mtime
        except OSError:
            return None
        hit = self._dims.get(path)
        if hit and hit[0] == mtime:
            return tuple(hit[1:]) if hit[1] else None
        try:
            with Image.open(path) as im:
                w, h = im.size
                if im.getexif().get(0x0112) in _ROTATED:
                    w, h = h, w
        except Exception:
            w = h = 0
        self._dims[path] = [mtime, w, h]
        self._dirty = True
        return (w, h) if w else None

    def aspect(self, path):
        s = self.size(path)
        return s[0] / s[1] if s and s[1] else None

    def save(self):
        if not self._dirty:
            return
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_file.with_suffix('.tmp')
        tmp.write_text(json.dumps(self._dims))
        os.replace(tmp, self.cache_file)
        self._dirty = False
