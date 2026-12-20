"""Talking to Cinnamon's background settings.

The lock screen (cinnamon-screensaver) reads the very same
org.cinnamon.desktop.background keys, and in 'spanned' mode it stretches one
window over the whole screen - so our composited image works there too."""
from gi.repository import Gio

BG = 'org.cinnamon.desktop.background'
SLIDESHOW = 'org.cinnamon.desktop.background.slideshow'


class Desktop:
    def __init__(self):
        self.bg = Gio.Settings.new(BG)
        self.slideshow = Gio.Settings.new(SLIDESHOW)

    def snapshot(self):
        return {'picture-uri': self.bg.get_string('picture-uri'),
                'picture-options': self.bg.get_string('picture-options'),
                'slideshow-enabled': self.slideshow.get_boolean('slideshow-enabled')}

    def restore(self, snap):
        self.slideshow.set_boolean('slideshow-enabled', snap.get('slideshow-enabled', False))
        self.bg.set_string('picture-options', snap.get('picture-options', 'zoom'))
        self.bg.set_string('picture-uri', snap.get('picture-uri', ''))
        Gio.Settings.sync()

    def current_uri(self):
        return self.bg.get_string('picture-uri')

    def slideshow_enabled(self):
        return self.slideshow.get_boolean('slideshow-enabled')

    def set_image(self, path):
        """Show `path` (already composited to the full screen) and return its URI."""
        if self.slideshow.get_boolean('slideshow-enabled'):
            self.slideshow.set_boolean('slideshow-enabled', False)  # it would fight us
        if self.bg.get_string('picture-options') != 'spanned':
            self.bg.set_string('picture-options', 'spanned')
        uri = Gio.File.new_for_path(str(path)).get_uri()
        self.bg.set_string('picture-uri', uri)
        return uri

    @staticmethod
    def sync():
        Gio.Settings.sync()
