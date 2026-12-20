"""Settings window. Every change is saved straight to config.ini; the running
service notices and reloads by itself."""
import os
import signal
import sys

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import GLib, Gtk  # noqa: E402

from . import monitors as M  # noqa: E402
from .cli import start_daemon  # noqa: E402
from .config import AUTOSTART_FILE, Config  # noqa: E402
from .daemon import running_pid  # noqa: E402

MULTI = [('auto', 'Automatic: span big images, otherwise one per screen'),
         ('separate', 'A different image on each screen'),
         ('span', 'Span whenever an image is big enough'),
         ('same', 'The same image on every screen')]
FIT = [('auto', 'Automatic'), ('zoom', 'Fill the screen (crop)'),
       ('fit', 'Show whole image (bars)'), ('blur', 'Show whole image (blurred backdrop)')]
LOCK = [('same', 'Same as the desktop'), ('random', 'Random image from a folder'),
        ('image', 'One specific image')]

AUTOSTART = """[Desktop Entry]
Type=Application
Name=BoofPaper
Comment=Wallpaper changer
Exec={exec} daemon
Icon=preferences-desktop-wallpaper
X-GNOME-Autostart-enabled=true
NoDisplay=true
"""


def _exec_path():
    """The installed launcher, or else this copy of the code run directly."""
    local = os.path.expanduser('~/.local/bin/boofpaper')
    if os.path.exists(local):
        return local
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return f'env PYTHONPATH="{here}" {sys.executable} -m boofpaper'


class Prefs(Gtk.Window):
    def __init__(self):
        super().__init__(title='BoofPaper')
        self.set_icon_name('preferences-desktop-wallpaper')
        self.set_default_size(560, -1)
        self.set_border_width(18)
        self.cfg = Config()
        self.connect('destroy', Gtk.main_quit)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        self.add(grid)
        self.row = 0

        def add(label, widget, tip=None):
            lab = Gtk.Label(label=label, xalign=1)
            grid.attach(lab, 0, self.row, 1, 1)
            grid.attach(widget, 1, self.row, 1, 1)
            widget.set_hexpand(True)
            if tip:
                widget.set_tooltip_text(tip)
                lab.set_tooltip_text(tip)
            self.row += 1
            return widget

        def heading(text):
            lab = Gtk.Label(xalign=0)
            lab.set_markup(f'<b>{text}</b>')
            if self.row:
                lab.set_margin_top(8)
            grid.attach(lab, 0, self.row, 2, 1)
            self.row += 1

        heading('Desktop')
        self.folder = add('Wallpaper folder', self._folder_button(
            self.cfg.folder, lambda p: self._save('folder', p)))
        self.recursive = add('Include subfolders', self._switch(
            self.cfg.recursive, lambda v: self._save('recursive', v)))

        spin = Gtk.SpinButton.new_with_range(0, 24 * 60, 1)
        spin.set_value(self.cfg.interval)
        spin.connect('value-changed', lambda s: self._save('interval', int(s.get_value())))
        box = Gtk.Box(spacing=8)
        box.pack_start(spin, False, False, 0)
        box.pack_start(Gtk.Label(label='minutes  (0 = never)', xalign=0), False, False, 0)
        add('Change every', box)

        self.multi = add('Multiple screens', self._combo(
            MULTI, self.cfg.multi_mode, lambda v: self._save('multi_mode', v)))
        add('Panorama folder', self._clearable_folder(
            self.cfg.span_folder, lambda p: self._save('span_folder', p)),
            'Optional. Images here are always spanned. Without it, any image in the '
            'wallpaper folder with enough pixels to cover all screens is spanned.')
        add('Image fit', self._combo(FIT, self.cfg.fit, lambda v: self._save('fit', v)),
            'Automatic fills the screen unless that would crop away more than 30% '
            'of the picture (e.g. a portrait photo), then uses a blurred backdrop.')
        add('Match physical screen sizes', self._switch(
            self.cfg.physical, lambda v: self._save('physical', v)),
            'When spanning, scale each screen\'s part by its real size so the picture '
            'lines up across a small laptop panel and a big monitor.')

        heading('Lock screen')
        self.lock_mode = add('Show', self._combo(
            LOCK, self.cfg.lock_mode, self._lock_mode_changed))
        self.lock_folder = add('Folder', self._clearable_folder(
            self.cfg.get('folder', 'lockscreen'),
            lambda p: self._save('folder', p, 'lockscreen'), 'Same as desktop'))
        img = Gtk.FileChooserButton(title='Lock screen image', action=Gtk.FileChooserAction.OPEN)
        flt = Gtk.FileFilter()
        flt.set_name('Images')
        flt.add_mime_type('image/*')
        img.add_filter(flt)
        if os.path.isfile(self.cfg.lock_image):
            img.set_filename(self.cfg.lock_image)
        img.connect('file-set', lambda b: self._save('image', b.get_filename() or '', 'lockscreen'))
        self.lock_image = add('Image', img)
        self._lock_mode_changed(self.cfg.lock_mode, save=False)

        heading('Service')
        self.autostart = add('Start at login', self._switch(
            AUTOSTART_FILE.exists(), self._set_autostart))
        self.status = Gtk.Label(xalign=0, wrap=True)
        add('Status', self.status)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        buttons.set_margin_top(10)
        self.start_btn = Gtk.Button(label='Start service')
        self.start_btn.connect('clicked', lambda b: (start_daemon(), self._later_refresh()))
        nxt = Gtk.Button(label='Next wallpaper')
        nxt.get_style_context().add_class('suggested-action')
        nxt.connect('clicked', self._next)
        close = Gtk.Button(label='Close')
        close.connect('clicked', lambda b: self.destroy())
        for b in (self.start_btn, nxt, close):
            buttons.pack_start(b, False, False, 0)
        grid.attach(buttons, 0, self.row, 2, 1)

        self._refresh()
        GLib.timeout_add_seconds(2, self._refresh)

    # ------------------------------------------------------------- widgets
    @staticmethod
    def _folder_button(path, on_set):
        b = Gtk.FileChooserButton(title='Choose a folder', action=Gtk.FileChooserAction.SELECT_FOLDER)
        if path and os.path.isdir(path):
            b.set_filename(path)
        b.connect('file-set', lambda w: on_set(w.get_filename() or ''))
        return b

    def _clearable_folder(self, path, on_set, placeholder='None'):
        box = Gtk.Box(spacing=6)
        b = self._folder_button(path, on_set)
        clear = Gtk.Button.new_from_icon_name('edit-clear-symbolic', Gtk.IconSize.BUTTON)
        clear.set_tooltip_text(f'Clear ({placeholder})')

        def do_clear(_):
            b.unselect_all()
            on_set('')
        clear.connect('clicked', do_clear)
        box.pack_start(b, True, True, 0)
        box.pack_start(clear, False, False, 0)
        return box

    @staticmethod
    def _switch(value, on_change):
        s = Gtk.Switch(active=value, halign=Gtk.Align.START)
        s.connect('notify::active', lambda w, _: on_change(w.get_active()))
        return s

    @staticmethod
    def _combo(options, value, on_change):
        c = Gtk.ComboBoxText()
        for key, label in options:
            c.append(key, label)
        c.set_active_id(value)
        c.connect('changed', lambda w: on_change(w.get_active_id()))
        return c

    # ------------------------------------------------------------- actions
    def _save(self, key, value, section='general'):
        self.cfg.set(key, value, section)
        self.cfg.save()

    def _lock_mode_changed(self, mode, save=True):
        if save:
            self._save('mode', mode, 'lockscreen')
        self.lock_folder.set_sensitive(mode == 'random')
        self.lock_image.set_sensitive(mode == 'image')

    def _set_autostart(self, on):
        if on:
            AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
            AUTOSTART_FILE.write_text(AUTOSTART.format(exec=_exec_path()))
            start_daemon()
            self._later_refresh()
        else:
            AUTOSTART_FILE.unlink(missing_ok=True)

    def _next(self, _):
        pid = running_pid()
        if pid:
            os.kill(pid, signal.SIGUSR1)
        else:
            from .cli import cmd_next
            cmd_next()
        self._later_refresh()

    def _later_refresh(self):
        GLib.timeout_add(1500, lambda: self._refresh() and False)

    def _refresh(self):
        import json
        from .config import STATE_FILE
        mons = M.query()
        pid = running_pid()
        try:
            paused = json.loads(STATE_FILE.read_text()).get('paused', False)
        except (OSError, ValueError):
            paused = False
        screens = ', '.join(f'{m.name} {m.w}×{m.h}' for m in mons) or 'none found'
        if not pid:
            state = 'Service not running.'
        elif paused:
            state = ('Paused: the wallpaper was changed in Cinnamon\'s settings. '
                     'Press "Next wallpaper" to resume.')
        else:
            state = 'Running.'
        self.status.set_text(f'{state}\nScreens: {screens}')
        self.start_btn.set_visible(not pid)
        return True


def run_prefs():
    start_daemon()
    w = Prefs()
    w.show_all()
    w._refresh()
    Gtk.main()
    return 0
