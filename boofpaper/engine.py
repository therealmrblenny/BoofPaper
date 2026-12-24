"""Choosing images, remembering what each monitor layout showed, rendering."""
import json
import logging
import math
import os
import random
import time

from . import monitors as M
from .compose import compose_separate, compose_span, log_dist, span_quality
from .config import CACHE_DIR, PICK_KEYS, RENDER_KEYS, STATE_FILE, Config
from .library import Library

log = logging.getLogger('boofpaper')

FIT_TOL = math.log(1.35)    # image counts as "fits this screen" within this aspect ratio
MIN_SPAN_KEPT = 0.5         # spanning may crop away at most half the picture
MAX_LAYOUTS = 12
MAX_RECENT = 2000

# A plan says what to show, independent of rendering details:
#   {'kind': 'separate', 'images': {'HDMI-0': path, 'eDP-1': path}}
#   {'kind': 'span',     'images': {'*': path}}
#   {'kind': 'same',     'images': {'*': path}}


class Engine:
    def __init__(self, desktop=None, config=None):
        self.cfg = config or Config()
        self.desktop = desktop          # cinnamon.Desktop, or None for a dry run
        self.lib = Library()
        self.state = self._load_state()
        self.mons = []
        self.locked = False
        self.lock_render = None         # (layout key, path) pre-rendered lock image
        self.expected_uri = None

    # ------------------------------------------------------------------ state
    @staticmethod
    def _load_state():
        try:
            s = json.loads(STATE_FILE.read_text())
        except (OSError, ValueError):
            s = {}
        s.setdefault('recent', [])
        s.setdefault('layouts', {})
        return s

    def save(self):
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.state, indent=1))
        os.replace(tmp, STATE_FILE)
        self.lib.save()

    @property
    def paused(self):
        return self.state.get('paused', False)

    def pause(self, why):
        if not self.paused:
            log.info('Pausing: %s', why)
            self.state['paused'] = True
            self.save()

    def due(self):
        iv = self.cfg.interval
        return iv > 0 and time.time() - self.state.get('changed_at', 0) >= iv * 60

    # ---------------------------------------------------------------- picking
    def _remember(self, path):
        self.state['recent'].append(path)
        del self.state['recent'][:-MAX_RECENT]
        return path

    def _pick(self, candidates, avoid=(), prefer=None):
        """Random readable image, skipping the most recently shown half of the
        pool, preferring ones where prefer(path) is true."""
        pool = [p for p in candidates if p not in avoid] or list(candidates)
        if not pool:
            return None
        n = len(pool) // 2
        recent = set(self.state['recent'][-n:]) if n else set()
        fresh = [p for p in pool if p not in recent]
        stale = [p for p in pool if p in recent]
        random.shuffle(fresh)
        random.shuffle(stale)
        fallback = None
        for p in fresh + stale:     # lazily: only reads headers until a match
            if self.lib.size(p) is None:
                continue
            if prefer is None or prefer(p):
                return self._remember(p)
            fallback = fallback or p
        return self._remember(fallback) if fallback else None

    def _fits(self, mon):
        def ok(p):
            a = self.lib.aspect(p)
            return a is not None and log_dist(a, mon.aspect) < FIT_TOL
        return ok

    def _spannable(self, mons):
        """True for images with enough pixels to cover every screen when spanned
        (allowing a little enlargement) without cropping most of the picture away."""
        limit = self.cfg.max_span_upscale

        def ok(p):
            size = self.lib.size(p)
            if not size or len(mons) < 2:
                return False
            upscale, kept = span_quality(mons, *size, self.cfg.physical)
            return upscale <= limit and kept >= MIN_SPAN_KEPT
        return ok

    def _images(self, folder):
        return self.lib.images(folder, self.cfg.recursive)

    def new_plan(self, mons, carry=None, folder=None):
        """Pick images for `mons`. `carry` maps monitor names to images to keep
        (e.g. the laptop screen's image when an external screen comes or goes).
        `folder` overrides the source (used for the lock screen)."""
        carry = {k: v for k, v in (carry or {}).items() if os.path.isfile(v)}
        for_lock = folder is not None
        pool = self._images(folder or self.cfg.folder)
        mode = self.cfg.multi_mode

        if len(mons) == 1 or mode == 'separate' or (mode == 'auto' and carry):
            return self._separate(mons, pool, carry, use_output_folders=not for_lock)

        if mode == 'same':
            img = (carry.get(mons[0].name) or next(iter(carry.values()), None)
                   or self._pick(pool, prefer=self._fits(mons[0])))
            return {'kind': 'same', 'images': {'*': img}} if img else None

        span_pool = [] if for_lock or not self.cfg.span_folder else self._images(self.cfg.span_folder)
        spannable = self._spannable(mons)
        if mode == 'span':
            # Panorama folder: always span. Otherwise span whenever some image is
            # big enough; if none is, separate images beat one blurry stretched one.
            if span_pool:
                img = self._pick(span_pool)
                return {'kind': 'span', 'images': {'*': img}} if img else None
            img = self._pick(pool, prefer=spannable)
        else:
            # auto: one random image decides. Big enough to span: spanned.
            # Otherwise it goes on its best-fitting screen and the others get
            # their own.
            img = self._pick(list(dict.fromkeys(pool + span_pool)))
        if img is None:
            return None
        if img in set(span_pool) or spannable(img):
            return {'kind': 'span', 'images': {'*': img}}
        return self._separate(mons, pool, {}, first=img, use_output_folders=not for_lock)

    def _separate(self, mons, pool, carry, first=None, use_output_folders=True):
        images = {m.name: carry[m.name] for m in mons if m.name in carry}
        free = [m for m in mons if m.name not in images]
        if first and free:
            a = self.lib.aspect(first)
            best = min(free, key=lambda m: log_dist(a, m.aspect) if a else 0)
            images[best.name] = first
        for m in mons:
            if m.name in images:
                continue
            own = self.cfg.output_folder(m.name) if use_output_folders else ''
            img = self._pick(self._images(own) if own else pool,
                             avoid=set(images.values()), prefer=self._fits(m))
            if img is None:
                return None
            images[m.name] = img
        return {'kind': 'separate', 'images': images}

    @staticmethod
    def _valid(plan, mons):
        if not plan or not plan.get('images'):
            return False
        imgs = plan['images']
        if plan['kind'] == 'separate':
            return all(m.name in imgs and os.path.isfile(imgs[m.name]) for m in mons)
        return os.path.isfile(imgs.get('*', ''))

    @staticmethod
    def _carry(prev, mons):
        """What survives a layout change: per-screen images stay on their screen."""
        if not prev:
            return {}
        if prev['kind'] == 'separate':
            return {m.name: prev['images'][m.name] for m in mons if m.name in prev['images']}
        if prev['kind'] == 'same':
            return {mons[0].name: prev['images']['*']}
        return {}   # a panorama cropped onto one screen looks odd: start fresh

    # -------------------------------------------------------------- rendering
    def render(self, plan, mons, tag='wall'):
        cfg = self.cfg
        if plan['kind'] == 'span':
            img = compose_span(mons, plan['images']['*'], cfg.physical, cfg.background)
        else:
            imgs = plan['images'] if plan['kind'] == 'separate' else \
                {m.name: plan['images']['*'] for m in mons}
            img = compose_separate(mons, imgs, cfg.fit, cfg.background)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        # A fresh file name each time, so Cinnamon notices the change.
        path = CACHE_DIR / f'{tag}-{time.time_ns() // 1_000_000}.jpg'
        img.save(path, 'JPEG', quality=94, subsampling=0)
        return str(path)

    def _cleanup(self):
        keep = {self.state.get('current'), self.lock_render and self.lock_render[1]}
        for f in CACHE_DIR.glob('*.jpg'):
            if str(f) not in keep and f.name.startswith(('wall-', 'lock-')):
                f.unlink(missing_ok=True)

    @staticmethod
    def _ours(uris):
        return all(CACHE_DIR.as_uri() in u for u in uris)

    def _show(self, path):
        if not self.desktop:
            return
        if 'original' not in self.state and not self._ours(self.desktop.uris()):
            self.state['original'] = self.desktop.snapshot()
        self.expected_uri = self.desktop.set_image(path)

    def apply(self, plan, mons, at=None):
        path = self.render(plan, mons)
        key = M.layout_key(mons)
        at = at or time.time()
        self.state.update(plan=plan, layout=key, current=path, changed_at=at)
        layouts = self.state['layouts']
        layouts[key] = {'plan': plan, 'at': at}
        for old in sorted(layouts, key=lambda k: layouts[k]['at'])[:-MAX_LAYOUTS]:
            del layouts[old]
        if self.locked and self.cfg.lock_mode != 'same':
            self._show_lock()           # desktop is hidden; it is shown on unlock
        else:
            self._show(path)
        self._cleanup()
        self.save()
        log.info('Showing %s: %s', plan['kind'], ', '.join(
            f'{k}={os.path.basename(v)}' for k, v in plan['images'].items()))

    # ---------------------------------------------------------------- actions
    def next(self):
        """Show new images now."""
        mons = M.query() or self.mons
        if not mons:
            log.warning('No monitors found')
            return False
        self.mons = mons
        for _ in range(3):
            plan = self.new_plan(mons)
            if plan is None:
                log.warning('No usable images in %s', self.cfg.folder or '(no folder set)')
                return False
            try:
                self.state['paused'] = False
                self.apply(plan, mons)
                return True
            except Exception as e:     # corrupt file etc.: try other images
                log.warning('Could not render %s: %s', plan, e)
        return False

    def on_layout(self, force=False):
        """Monitors may have changed: restore or adapt the wallpaper."""
        mons = M.query()
        if not mons:
            return
        key = M.layout_key(mons)
        same_layout = key == self.state.get('layout')
        if same_layout and self.mons and not force:
            return
        self.mons = mons
        if self.paused:
            return
        prev = None if same_layout else self.state.get('plan')
        saved = self.state['layouts'].get(key)
        iv = self.cfg.interval
        recent = saved and (iv == 0 or time.time() - saved['at'] < iv * 60)
        try:
            if recent and self._valid(saved['plan'], mons):
                if same_layout and os.path.isfile(self.state.get('current', '')):
                    self._show(self.state['current'])
                else:
                    log.info('Layout %s: restoring what it showed before', key)
                    self.apply(saved['plan'], mons, at=saved['at'])
                return
            log.info('Layout %s: new arrangement', key)
            plan = self.new_plan(mons, carry=self._carry(prev, mons))
            if plan:
                self.apply(plan, mons)
        except Exception as e:
            log.warning('Layout change handling failed (%s); picking fresh images', e)
            self.next()

    def rerender(self):
        """Same images, new settings (fit, background, physical...)."""
        plan, mons = self.state.get('plan'), M.query() or self.mons
        if plan and mons and self._valid(plan, mons):
            self.apply(plan, mons, at=self.state.get('changed_at'))
        else:
            self.next()

    def reload_config(self):
        old, new = self.cfg, Config()
        self.cfg = new

        def changed(keys, section='general'):
            return any(old.get(k, section) != new.get(k, section) for k in keys)

        if changed(('mode', 'folder', 'image'), 'lockscreen') or changed(RENDER_KEYS):
            self.lock_render = None
        if changed(PICK_KEYS) or old.output_sections() != new.output_sections():
            log.info('Image settings changed: new wallpaper')
            self.next()
        elif changed(RENDER_KEYS):
            self.rerender()

    # ------------------------------------------------------------ lock screen
    def _lock_plan(self, mons):
        mode = self.cfg.lock_mode
        if mode == 'image':
            p = self.cfg.lock_image
            if not os.path.isfile(p):
                return None
            spanned = self._spannable(mons)(p)
            return {'kind': 'span' if spanned else 'same', 'images': {'*': p}}
        if mode == 'random':
            return self.new_plan(mons, folder=self.cfg.lock_folder)
        return None

    def prepare_lock(self):
        """Pre-render the lock screen image so locking swaps instantly."""
        if self.cfg.lock_mode == 'same' or not self.mons:
            return
        key = M.layout_key(self.mons)
        if self.lock_render and self.lock_render[0] == key and os.path.isfile(self.lock_render[1]):
            return
        plan = self._lock_plan(self.mons)
        if plan:
            try:
                self.lock_render = (key, self.render(plan, self.mons, 'lock'))
                self._cleanup()
            except Exception as e:
                log.warning('Could not render lock screen image: %s', e)

    def _show_lock(self):
        self.prepare_lock()
        if self.lock_render:
            self._show(self.lock_render[1])

    def set_locked(self, active):
        """Returns True if the daemon should prepare the next lock image."""
        if active == self.locked:
            return False
        self.locked = active
        if self.cfg.lock_mode == 'same' or self.paused:
            return False
        if active:
            self._show_lock()
            return False
        if self.state.get('current'):
            self._show(self.state['current'])
        if self.cfg.lock_mode == 'random':
            self.lock_render = None     # a different one next time
        return True
