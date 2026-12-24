"""Run with:  python3 -m unittest discover tests"""
import json
import os
import sys
import tempfile
import unittest

# Isolate all config/cache/state before importing boofpaper.
_TMP = tempfile.mkdtemp(prefix='boofpaper-test-')
for var in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME', 'XDG_RUNTIME_DIR'):
    os.environ[var] = os.path.join(_TMP, var.lower())
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402
gi.require_version('Gio', '2.0')
from gi.repository import Gio  # noqa: E402
from PIL import Image  # noqa: E402

from boofpaper import monitors as M  # noqa: E402
from boofpaper.cinnamon import BG, SLIDESHOW, Desktop  # noqa: E402
from boofpaper.compose import compose_separate, compose_span, span_rects  # noqa: E402
from boofpaper.config import Config  # noqa: E402
from boofpaper.engine import Engine  # noqa: E402

# This machine's real layout: laptop left (lower), 27" external right & primary.
DUAL = ' 0: +*HDMI-0 1920/596x1080/335+1920+0  HDMI-0; 1: +eDP-1-1 1920/344x1080/194+0+216  eDP-1-1'
LAPTOP = ' 0: +*eDP-1-1 1920/344x1080/194+0+0  eDP-1-1'


def mons(spec):
    os.environ['BOOFPAPER_FAKE_MONITORS'] = spec
    return M.query()


def gradient(path, w, h):
    """Horizontal red ramp, vertical green ramp: position is readable from colour."""
    img = Image.new('RGB', (w, h))
    px = img.load()
    for x in range(w):
        for y in range(h):
            px[x, y] = (x * 255 // (w - 1), y * 255 // (h - 1), 128)
    img.save(path)
    return path


class TestMonitors(unittest.TestCase):
    def test_parse(self):
        ms = mons(DUAL)
        self.assertEqual([m.name for m in ms], ['HDMI-0', 'eDP-1-1'])   # primary first
        h = ms[0]
        self.assertEqual((h.x, h.y, h.w, h.h, h.w_mm, h.h_mm, h.primary),
                         (1920, 0, 1920, 1080, 596, 335, True))
        self.assertEqual(M.canvas_size(ms), (3840, 1296))

    def test_bogus_mm_falls_back_to_pixels(self):
        ms = mons(' 0: +*HDMI-0 1920/160x1080/90+0+0  HDMI-0; 1: +DP-1 1920/0x1080/0+1920+0  DP-1')
        self.assertIsNone(M.physical_scales(ms))
        rects, _ = span_rects(ms, physical=True)
        self.assertEqual(rects['DP-1'], (1920, 0, 3840, 1080))


class TestCompose(unittest.TestCase):
    def test_physical_rects_abut(self):
        rects, _ = span_rects(mons(DUAL), physical=True)
        self.assertAlmostEqual(rects['eDP-1-1'][2], rects['HDMI-0'][0], places=6)
        # the laptop's 344mm panel should cover far less of the picture than the 596mm one
        w = {k: r[2] - r[0] for k, r in rects.items()}
        self.assertAlmostEqual(w['eDP-1-1'] / w['HDMI-0'], 344 / 596, places=2)

    def test_span_is_continuous(self):
        src = gradient(os.path.join(_TMP, 'grad.png'), 1200, 400)
        ms = mons(DUAL)
        for physical in (False, True):
            out = compose_span(ms, src, physical=physical)
            self.assertEqual(out.size, (3840, 1296))
            # colour just left and just right of the seam (row centred on both)
            l, r = out.getpixel((1919, 700)), out.getpixel((1920, 700))
            self.assertLess(abs(l[0] - r[0]), 4, (physical, l, r))

    def test_separate_fills_each_screen(self):
        ms = mons(DUAL)
        a = os.path.join(_TMP, 'red.png')
        b = os.path.join(_TMP, 'blue.png')
        Image.new('RGB', (1600, 900), 'red').save(a)
        Image.new('RGB', (900, 1600), 'blue').save(b)   # portrait -> blurred backdrop
        out = compose_separate(ms, {'eDP-1-1': a, 'HDMI-0': b})
        self.assertEqual(out.getpixel((10, 300)), (255, 0, 0))
        self.assertEqual(out.getpixel((10, 100)), (0, 0, 0))    # above laptop: unused
        self.assertEqual(out.getpixel((2880, 540)), (0, 0, 255))


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=_TMP)
        for i in range(6):
            Image.new('RGB', (1920, 1080), (i * 40, 0, 0)).save(f'{self.dir}/wide{i}.jpg')
        Image.new('RGB', (5760, 1944), 'green').save(f'{self.dir}/pano.jpg')
        Image.new('RGB', (1080, 1920), 'blue').save(f'{self.dir}/portrait.jpg')
        cfg = Config(os.path.join(self.dir, 'config.ini'))
        cfg.set('folder', self.dir)
        cfg.set('interval', 15)
        self.cfg = cfg
        self.e = Engine(config=cfg)
        self.e.state = {'recent': [], 'layouts': {}}

    def test_span_mode_picks_panorama(self):
        self.cfg.set('multi_mode', 'span')
        plan = self.e.new_plan(mons(DUAL))
        self.assertEqual(plan, {'kind': 'span', 'images': {'*': f'{self.dir}/pano.jpg'}})

    def test_big_ordinary_image_spans_small_panorama_does_not(self):
        big = f'{self.dir}/big.jpg'
        Image.new('RGB', (8000, 4500), 'white').save(big)
        small_pano = f'{self.dir}/smallpano.jpg'
        Image.new('RGB', (2400, 810), 'white').save(small_pano)
        ok = self.e._spannable(mons(DUAL))
        self.assertTrue(ok(big))
        self.assertTrue(ok(f'{self.dir}/pano.jpg'))
        self.assertFalse(ok(small_pano))
        self.assertFalse(ok(f'{self.dir}/wide0.jpg'))
        self.assertFalse(self.e._spannable(mons(LAPTOP))(big))   # nothing to span on one screen

    def test_span_mode_without_big_images_falls_back_to_separate(self):
        os.remove(f'{self.dir}/pano.jpg')
        self.cfg.set('multi_mode', 'span')
        self.assertEqual(self.e.new_plan(mons(DUAL))['kind'], 'separate')

    def test_span_folder_always_spans(self):
        pano_dir = tempfile.mkdtemp(dir=_TMP)
        Image.new('RGB', (2400, 810), 'white').save(f'{pano_dir}/smallpano.jpg')
        self.cfg.set('multi_mode', 'span')
        self.cfg.set('span_folder', pano_dir)
        self.assertEqual(self.e.new_plan(mons(DUAL)),
                         {'kind': 'span', 'images': {'*': f'{pano_dir}/smallpano.jpg'}})

    def test_separate_prefers_fitting_distinct_images(self):
        self.cfg.set('multi_mode', 'separate')
        for _ in range(10):
            plan = self.e.new_plan(mons(DUAL))
            imgs = list(plan['images'].values())
            self.assertEqual(len(set(imgs)), 2)
            self.assertTrue(all('wide' in p for p in imgs), imgs)

    def test_auto_spans_only_big_enough_images(self):
        for _ in range(30):
            plan = self.e.new_plan(mons(DUAL))
            if plan['kind'] == 'span':
                self.assertIn('pano', plan['images']['*'])
            else:
                self.assertNotIn(f'{self.dir}/pano.jpg', plan['images'].values())

    def test_unplug_keeps_laptop_image_and_replug_restores(self):
        self.cfg.set('multi_mode', 'separate')
        mons(DUAL)
        self.e.on_layout(force=True)
        dual_plan = self.e.state['plan']
        laptop_img = dual_plan['images']['eDP-1-1']

        mons(LAPTOP)
        self.e.on_layout()
        self.assertEqual(self.e.state['plan']['images'], {'eDP-1-1': laptop_img})
        with Image.open(self.e.state['current']) as im:
            self.assertEqual(im.size, (1920, 1080))

        mons(DUAL)
        self.e.on_layout()
        self.assertEqual(self.e.state['plan'], dual_plan)

    def test_unplug_from_span_gives_fresh_single_image(self):
        self.cfg.set('multi_mode', 'span')
        mons(DUAL)
        self.e.on_layout(force=True)
        self.assertEqual(self.e.state['plan']['kind'], 'span')
        mons(LAPTOP)
        self.e.on_layout()
        plan = self.e.state['plan']
        self.assertEqual(plan['kind'], 'separate')
        self.assertIn('wide', plan['images']['eDP-1-1'])

    def test_stale_layout_is_not_restored(self):
        self.cfg.set('multi_mode', 'separate')
        mons(DUAL)
        self.e.on_layout(force=True)
        self.e.state['layouts'][self.e.state['layout']]['at'] -= 3600   # an hour ago
        mons(LAPTOP)
        self.e.on_layout()
        mons(DUAL)
        self.e.on_layout()
        self.assertGreater(self.e.state['changed_at'],
                           self.e.state['layouts'][self.e.state['layout']]['at'] - 1)
        self.assertFalse(self.e.due())

    def test_lock_screen_image(self):
        self.cfg.set('mode', 'image', 'lockscreen')
        self.cfg.set('image', f'{self.dir}/pano.jpg', 'lockscreen')
        mons(DUAL)
        self.e.on_layout(force=True)
        self.e.set_locked(True)
        key, path = self.e.lock_render
        with Image.open(path) as im:
            r, g, b = im.getpixel((100, 600))
        self.assertTrue(r < 5 and 120 < g < 136 and b < 5, (r, g, b))
        self.assertTrue(os.path.exists(self.e.state['current']))


@unittest.skipUnless(Gio.SettingsSchemaSource.get_default()
                     and Gio.SettingsSchemaSource.get_default().lookup(BG, True),
                     'needs the Cinnamon settings schema')
class TestDesktop(unittest.TestCase):
    """Against an in-memory backend: never touches the real wallpaper."""

    def setUp(self):
        backend = Gio.memory_settings_backend_new()
        self.bg = Gio.Settings.new_with_backend(BG, backend)
        self.d = Desktop(self.bg, Gio.Settings.new_with_backend(SLIDESHOW, backend))

    def test_shows_one_spanned_image(self):
        uri = self.d.set_image('/tmp/a b.jpg')
        self.assertEqual(self.d.uris(), [uri])
        if self.d.has_list:         # Cinnamon 6.8+
            self.assertEqual(self.bg.get_string('background-mode'), 'spanned')
            self.assertIsNone(self.bg.get_user_value('picture-uri'))
        else:
            self.assertEqual(self.bg.get_string('picture-options'), 'spanned')

    def test_snapshot_survives_json_and_restores(self):
        self.d.set_image('/tmp/original.jpg')
        if self.d.has_list:
            self.bg.set_string('background-mode', 'mirror')
        before = self.d.snapshot()
        self.d.set_image('/tmp/ours.jpg')
        self.d.restore(json.loads(json.dumps(before)))
        self.assertEqual(self.d.snapshot(), before)

    def test_restores_snapshot_from_before_cinnamon_6_8(self):
        self.d.set_image('/tmp/ours.jpg')
        self.d.restore({'picture-uri': 'file:///tmp/old.jpg', 'picture-options': 'scaled',
                        'slideshow-enabled': True})
        self.assertEqual(self.d.uris(), ['file:///tmp/old.jpg'])
        snap = self.d.snapshot()
        self.assertEqual(snap['picture-options'], 'scaled')
        self.assertTrue(snap['slideshow-enabled'])


if __name__ == '__main__':
    unittest.main()
