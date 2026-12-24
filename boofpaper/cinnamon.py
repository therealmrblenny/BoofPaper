"""Talking to Cinnamon's background settings (org.cinnamon.desktop.background).

Up to Cinnamon 6.6 the wallpaper is picture-uri + picture-options, and the lock
screen (cinnamon-screensaver) reads the very same keys.

Cinnamon 6.8 (Mint 27) draws from background-mode + picture-uri-list instead.
There picture-uri is only an inbox for "set as wallpaper" requests: Cinnamon
moves the image into the list, forces it to 'zoom' on every monitor and blanks
the key. So on 6.8 we must write the new keys ourselves. Its built-in lock
screen shows whatever is on the desktop.

Either way our image is composited to the full desktop and shown 'spanned'."""
from gi.repository import Gio, GLib

BG = 'org.cinnamon.desktop.background'
SLIDESHOW = 'org.cinnamon.desktop.background.slideshow'
LIST_TYPE = GLib.VariantType('aa{sv}')


class Desktop:
    def __init__(self, bg=None, slideshow=None):
        self.bg = bg or Gio.Settings.new(BG)
        self.slideshow = slideshow or Gio.Settings.new(SLIDESHOW)
        self.has_list = self.bg.props.settings_schema.has_key('picture-uri-list')
        # Changes to these mean the wallpaper may have been changed.
        self.watch_key = 'picture-uri-list' if self.has_list else 'picture-uri'

    def _entries(self):
        return self.bg.get_value('picture-uri-list').unpack()

    def _write_list(self, mode, entries):
        """Set mode and list in one go, so no half-changed state is drawn."""
        w = Gio.Settings.new_full(self.bg.props.settings_schema,
                                  self.bg.props.backend, None)
        w.delay()
        w.set_string('background-mode', mode)
        w.set_value('picture-uri-list', entries)
        w.apply()

    def snapshot(self):
        snap = {'picture-uri': self.bg.get_string('picture-uri'),
                'picture-options': self.bg.get_string('picture-options'),
                'slideshow-enabled': self.slideshow_enabled()}
        entries = self._entries() if self.has_list else []
        if entries:
            snap['picture-uri'] = entries[0].get('picture-uri', '')
            snap['picture-options'] = entries[0].get('picture-options', 'zoom')
            snap['slideshow-enabled'] = any(e.get('slideshow') for e in entries)
            snap['background-mode'] = self.bg.get_string('background-mode')
            snap['picture-uri-list'] = self.bg.get_value('picture-uri-list').print_(True)
        return snap

    def restore(self, snap):
        if not self.has_list:
            self.slideshow.set_boolean('slideshow-enabled', snap.get('slideshow-enabled', False))
            self.bg.set_string('picture-options', snap.get('picture-options', 'zoom'))
            self.bg.set_string('picture-uri', snap.get('picture-uri', ''))
        elif snap.get('picture-uri-list'):
            self._write_list(snap['background-mode'],
                             GLib.Variant.parse(LIST_TYPE, snap['picture-uri-list'], None, None))
        else:       # saved before the upgrade to Cinnamon 6.8
            options = snap.get('picture-options', 'zoom')
            spanned = options == 'spanned'
            entry = {'picture-uri': GLib.Variant('s', snap.get('picture-uri', '')),
                     'picture-options': GLib.Variant('s', 'zoom' if spanned else options)}
            if snap.get('slideshow-enabled'):
                entry['slideshow'] = GLib.Variant('b', True)
                entry['slideshow-source'] = GLib.Variant(
                    's', self.slideshow.get_string('image-source'))
            self._write_list('spanned' if spanned else 'mirror',
                             GLib.Variant(LIST_TYPE.dup_string(), [entry]))
        Gio.Settings.sync()

    def uris(self):
        """Every wallpaper Cinnamon is set to show (one, or one per monitor)."""
        if self.has_list:
            uris = [e.get('picture-uri', '') for e in self._entries()]
            if uris:
                return uris
        return [self.bg.get_string('picture-uri')]

    def slideshow_enabled(self):
        return self.slideshow.get_boolean('slideshow-enabled')

    def set_image(self, path):
        """Show `path` (already composited to the full screen) and return its URI."""
        if self.slideshow_enabled():
            self.slideshow.set_boolean('slideshow-enabled', False)  # it would fight us
        uri = Gio.File.new_for_path(str(path)).get_uri()
        if self.has_list:
            # No 'slideshow' in the entry: that switches the 6.8 slideshow off.
            self._write_list('spanned', GLib.Variant(LIST_TYPE.dup_string(), [{
                'picture-uri': GLib.Variant('s', uri),
                'picture-options': GLib.Variant('s', 'zoom'),
                'color-shading-type': GLib.Variant('s', 'solid'),
                'primary-color': GLib.Variant('s', '#000000'),
                'secondary-color': GLib.Variant('s', '#000000')}]))
            return uri
        if self.bg.get_string('picture-options') != 'spanned':
            self.bg.set_string('picture-options', 'spanned')
        self.bg.set_string('picture-uri', uri)
        return uri

    @staticmethod
    def sync():
        Gio.Settings.sync()
