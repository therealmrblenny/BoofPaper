"""The background service: timer, monitor hotplug, lock screen, config reload.

Control it with signals (the CLI does this for you):
  SIGUSR1 = next wallpaper, SIGHUP = reload config, SIGTERM = quit.
"""
import logging
import logging.handlers
import os
import signal
import sys

import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .cinnamon import Desktop  # noqa: E402
from .config import CACHE_DIR, CONFIG_FILE, PID_FILE  # noqa: E402
from .engine import Engine  # noqa: E402

log = logging.getLogger('boofpaper')

TICK_SECONDS = 20       # wall-clock check, so suspend/resume doesn't stall the timer
HOTPLUG_SETTLE_MS = 1500


def running_pid():
    """PID of a live daemon, or None."""
    try:
        pid = int(PID_FILE.read_text().strip())
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            cmd = f.read()
        if b'boofpaper' in cmd and b'daemon' in cmd:
            return pid
    except (OSError, ValueError):
        pass
    return None


def setup_logging(to_file):
    handlers = [logging.StreamHandler(sys.stderr)]
    if to_file:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            CACHE_DIR / 'boofpaper.log', maxBytes=256_000, backupCount=1))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format='%(asctime)s %(levelname)s %(message)s')


class Daemon:
    def __init__(self):
        self.desktop = Desktop()
        self.engine = Engine(self.desktop)
        self._timers = {}

    def _debounce(self, name, ms, fn):
        if name in self._timers:
            GLib.source_remove(self._timers[name])

        def fire():
            del self._timers[name]
            self._safe(fn)
            return False
        self._timers[name] = GLib.timeout_add(ms, fire)

    @staticmethod
    def _safe(fn):
        try:
            fn()
        except Exception:
            log.exception('Error in %s', getattr(fn, '__name__', fn))

    # --------------------------------------------------------------- handlers
    def _tick(self):
        e = self.engine
        if not e.paused and e.due():
            self._safe(e.next)
            self._prepare_lock_soon()
        return True

    def _next(self):
        self._safe(self.engine.next)
        self._prepare_lock_soon()
        return True

    def _reload(self):
        log.info('Reloading config')
        self._safe(self.engine.reload_config)
        self._prepare_lock_soon()
        return True

    def _prepare_lock_soon(self):
        self._debounce('lock', 3000, self.engine.prepare_lock)

    def _monitors_changed(self, *_):
        def handle():
            self.engine.on_layout()
            self._prepare_lock_soon()
        self._debounce('layout', HOTPLUG_SETTLE_MS, handle)

    def _screensaver(self, conn, sender, path, iface, signal_name, params):
        active = params.unpack()[0]
        if self.engine.set_locked(active):
            self._prepare_lock_soon()

    def _uri_changed(self, settings, key):
        e = self.engine
        uri = settings.get_string('picture-uri')
        if uri != e.expected_uri and CACHE_DIR.as_uri() not in uri:
            e.pause('wallpaper was changed outside BoofPaper (run "boofpaper next" to resume)')

    def _slideshow_changed(self, settings, key):
        if settings.get_boolean('slideshow-enabled'):
            self.engine.pause('Cinnamon slideshow was switched on')

    def _quit(self):
        Gtk.main_quit()
        return False

    # -------------------------------------------------------------------- run
    def run(self):
        if running_pid():
            print('boofpaper daemon is already running', file=sys.stderr)
            return 1
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()))
        log.info('BoofPaper daemon started (pid %d)', os.getpid())
        try:
            screen = Gdk.Screen.get_default()
            screen.connect('monitors-changed', self._monitors_changed)
            screen.connect('size-changed', self._monitors_changed)

            for sig, fn in ((signal.SIGUSR1, self._next), (signal.SIGHUP, self._reload),
                            (signal.SIGTERM, self._quit), (signal.SIGINT, self._quit)):
                GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, fn)

            self._cfg_monitor = Gio.File.new_for_path(str(CONFIG_FILE)).monitor_file(
                Gio.FileMonitorFlags.NONE, None)
            self._cfg_monitor.connect(
                'changed', lambda *a: self._debounce('config', 800, self._reload))

            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.signal_subscribe('org.cinnamon.ScreenSaver', 'org.cinnamon.ScreenSaver',
                                 'ActiveChanged', '/org/cinnamon/ScreenSaver', None,
                                 Gio.DBusSignalFlags.NONE, self._screensaver)

            self.desktop.bg.connect('changed::picture-uri', self._uri_changed)
            self.desktop.slideshow.connect('changed::slideshow-enabled', self._slideshow_changed)

            self._safe(lambda: self.engine.on_layout(force=True))
            self._tick()
            self._prepare_lock_soon()
            GLib.timeout_add_seconds(TICK_SECONDS, self._tick)
            Gtk.main()
        finally:
            if running_pid() == os.getpid():
                PID_FILE.unlink(missing_ok=True)
            self.engine.save()
            log.info('BoofPaper daemon stopped')
        return 0
