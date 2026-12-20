"""Settings (~/.config/boofpaper/config.ini) and standard paths."""
import configparser
import os
from pathlib import Path
from urllib.parse import unquote

HOME = Path.home()
CONFIG_DIR = Path(os.environ.get('XDG_CONFIG_HOME', HOME / '.config')) / 'boofpaper'
CONFIG_FILE = CONFIG_DIR / 'config.ini'
CACHE_DIR = Path(os.environ.get('XDG_CACHE_HOME', HOME / '.cache')) / 'boofpaper'
STATE_DIR = Path(os.environ.get('XDG_STATE_HOME', HOME / '.local' / 'state')) / 'boofpaper'
STATE_FILE = STATE_DIR / 'state.json'
PID_FILE = Path(os.environ.get('XDG_RUNTIME_DIR', CACHE_DIR)) / 'boofpaper.pid'
AUTOSTART_FILE = Path(os.environ.get('XDG_CONFIG_HOME', HOME / '.config')) / 'autostart' / 'boofpaper.desktop'

MULTI_MODES = ('auto', 'separate', 'span', 'same')
FITS = ('auto', 'zoom', 'fit', 'blur')
LOCK_MODES = ('same', 'random', 'image')

PICK_KEYS = ('folder', 'recursive', 'multi_mode', 'span_folder', 'max_span_upscale')
RENDER_KEYS = ('fit', 'physical', 'background')


def _pictures_dir():
    try:
        from gi.repository import GLib
        d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if d:
            return d
    except Exception:
        pass
    return str(HOME / 'Pictures')


def _defaults():
    """Defaults, seeded from Cinnamon's own slideshow settings if it had one."""
    folder, interval = _pictures_dir(), '15'
    try:
        from gi.repository import Gio
        ss = Gio.Settings.new('org.cinnamon.desktop.background.slideshow')
        src = ss.get_string('image-source')
        if src.startswith('directory://'):
            path = src[len('directory://'):]
            path = unquote(path) if '%' in path else path
            if os.path.isdir(path):
                folder = path
        interval = str(ss.get_int('delay'))
    except Exception:
        pass
    return {
        'general': {'folder': folder, 'recursive': 'true', 'interval': interval,
                    'multi_mode': 'auto', 'span_folder': '', 'fit': 'auto',
                    'physical': 'true', 'background': '#000000',
                    'max_span_upscale': '1.2'},
        'lockscreen': {'mode': 'same', 'folder': '', 'image': ''},
    }


class Config:
    def __init__(self, path=CONFIG_FILE):
        self.path = Path(path)
        self.cp = configparser.ConfigParser(interpolation=None)
        self.cp.read_dict(_defaults())
        if self.path.exists():
            self.cp.read(self.path)
        else:
            self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        with open(tmp, 'w') as f:
            self.cp.write(f)
        os.replace(tmp, self.path)

    # --- typed accessors -------------------------------------------------
    def get(self, key, section='general'):
        return self.cp.get(section, key, fallback='')

    def set(self, key, value, section='general'):
        if not self.cp.has_section(section):
            self.cp.add_section(section)
        if isinstance(value, bool):
            value = 'true' if value else 'false'
        self.cp.set(section, key, str(value))

    def _bool(self, key, section='general'):
        return self.cp.getboolean(section, key, fallback=False)

    @staticmethod
    def _path(p):
        return os.path.expanduser(p.strip()) if p and p.strip() else ''

    @property
    def folder(self): return self._path(self.get('folder'))
    @property
    def recursive(self): return self._bool('recursive')
    @property
    def span_folder(self): return self._path(self.get('span_folder'))
    @property
    def physical(self): return self._bool('physical')
    @property
    def background(self): return self.get('background') or '#000000'

    @property
    def interval(self):
        """Minutes between changes; 0 = never."""
        try:
            return max(0.0, float(self.get('interval')))
        except ValueError:
            return 15.0

    @property
    def max_span_upscale(self):
        """How much a spanned image may be enlarged (1.2 = 20%) before it is
        considered too small to span."""
        try:
            return max(0.1, float(self.get('max_span_upscale')))
        except ValueError:
            return 1.2

    @property
    def multi_mode(self):
        v = self.get('multi_mode')
        return v if v in MULTI_MODES else 'auto'

    @property
    def fit(self):
        v = self.get('fit')
        return v if v in FITS else 'auto'

    @property
    def lock_mode(self):
        v = self.get('mode', 'lockscreen')
        return v if v in LOCK_MODES else 'same'

    @property
    def lock_folder(self): return self._path(self.get('folder', 'lockscreen')) or self.folder
    @property
    def lock_image(self): return self._path(self.get('image', 'lockscreen'))

    def output_folder(self, name):
        """Optional per-screen folder: a [output HDMI-0] section with folder = ..."""
        return self._path(self.cp.get(f'output {name}', 'folder', fallback=''))

    def output_sections(self):
        return {s: dict(self.cp[s]) for s in self.cp.sections() if s.startswith('output ')}
