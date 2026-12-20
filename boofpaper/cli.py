"""boofpaper [prefs|daemon|next|reload|status|restore|render]"""
import argparse
import os
import signal
import subprocess
import sys
import time

USAGE = """\
boofpaper            open the settings window (starts the service if needed)
boofpaper daemon     run the background service (used by autostart)
boofpaper next       show new wallpaper now
boofpaper reload     re-read config.ini
boofpaper status     show monitors, current images, service state
boofpaper restore    stop the service and put back your old Cinnamon wallpaper
boofpaper render OUT render a new arrangement to OUT without applying it (testing)
"""


def start_daemon():
    from .daemon import running_pid
    if running_pid():
        return
    subprocess.Popen([sys.executable, '-m', 'boofpaper', 'daemon'], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, cwd=os.path.expanduser('~'),
                     env={**os.environ, 'PYTHONPATH': os.path.dirname(os.path.dirname(
                         os.path.abspath(__file__)))})


def signal_or_run(sig, fallback):
    from .daemon import running_pid
    pid = running_pid()
    if pid:
        os.kill(pid, sig)
        return 0
    return fallback()


def cmd_next():
    def oneshot():
        from .cinnamon import Desktop
        from .engine import Engine
        d = Desktop()
        ok = Engine(d).next()
        d.sync()
        return 0 if ok else 1
    return signal_or_run(signal.SIGUSR1, oneshot)


def cmd_status():
    from . import monitors as M
    from .config import CONFIG_FILE, Config
    from .daemon import running_pid
    from .engine import Engine
    cfg = Config()
    e = Engine(config=cfg)
    mons = M.query()
    pid = running_pid()
    print(f'Service : {"running (pid %d)" % pid if pid else "not running"}'
          f'{"  [PAUSED]" if e.paused else ""}')
    print(f'Config  : {CONFIG_FILE}')
    print(f'Folder  : {cfg.folder}  ({len(e.lib.images(cfg.folder, cfg.recursive))} images)')
    print(f'Mode    : {cfg.multi_mode}, fit {cfg.fit}, every {cfg.interval:g} min, '
          f'lock screen {cfg.lock_mode}')
    print('Screens :')
    for m in mons:
        print(f'   {m.name:10} {m.w}x{m.h}+{m.x}+{m.y}  {m.w_mm}x{m.h_mm}mm'
              f'{"  primary" if m.primary else ""}')
    plan = e.state.get('plan')
    if plan:
        print(f'Showing : {plan["kind"]}')
        for k, v in plan['images'].items():
            print(f'   {k:10} {v}')
    if e.state.get('changed_at') and cfg.interval:
        left = cfg.interval * 60 - (time.time() - e.state['changed_at'])
        print(f'Next in : {max(0, left) / 60:.1f} min')
    return 0


def cmd_restore():
    from .cinnamon import Desktop
    from .daemon import running_pid
    from .engine import Engine
    pid = running_pid()
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(50):
            if not running_pid():
                break
            time.sleep(0.1)
    d = Desktop()
    e = Engine(d)
    orig = e.state.get('original')
    if not orig:
        print('No saved original wallpaper settings.')
        return 1
    d.restore(orig)
    print(f'Restored {orig["picture-uri"]} ({orig["picture-options"]}, '
          f'slideshow {"on" if orig["slideshow-enabled"] else "off"})')
    return 0


def cmd_render(out):
    from . import monitors as M
    from .engine import Engine
    e = Engine()                        # no desktop: nothing is applied
    mons = M.query()
    plan = e.new_plan(mons)
    if not plan:
        print('No usable images')
        return 1
    path = e.render(plan, mons, 'render')
    e.lib.save()
    os.replace(path, out)
    print(plan['kind'])
    for k, v in plan['images'].items():
        print(f'   {k:10} {v}')
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog='boofpaper', usage=USAGE)
    p.add_argument('command', nargs='?', default='prefs',
                   choices=['prefs', 'daemon', 'next', 'reload', 'status', 'restore', 'render'])
    p.add_argument('out', nargs='?')
    a = p.parse_args(argv)

    if a.command == 'daemon':
        from .daemon import Daemon, setup_logging
        setup_logging(to_file=True)
        return Daemon().run()
    if a.command == 'next':
        return cmd_next()
    if a.command == 'reload':
        return signal_or_run(signal.SIGHUP, lambda: print('Service not running') or 1)
    if a.command == 'status':
        return cmd_status()
    if a.command == 'restore':
        return cmd_restore()
    if a.command == 'render':
        if not a.out:
            p.error('render needs an output file')
        return cmd_render(a.out)
    from .prefs import run_prefs
    return run_prefs()
