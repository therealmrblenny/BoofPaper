# BoofPaper

A small wallpaper changer for Linux Mint / Cinnamon that gets multiple monitors right,
including a laptop that keeps getting plugged into and unplugged from a big screen.

![A panorama spanned across a laptop and a 27-inch monitor](docs/img/span.jpg)

- **Span or separate, decided per image.** A picture with enough pixels to cover every
  screen is spanned across them all. A smaller one goes on one screen and the other
  screens get their own. You can also force span, separate, or the same image everywhere.
- **Physical sizes.** When spanning, each screen gets the part of the picture its real
  size calls for, so the horizon lines up across a dense 15" laptop and a 27" monitor.
  This uses the sizes your screens report, and falls back to plain pixels if they look wrong.
- **Random from a folder** (and its subfolders), every X minutes. It won't repeat until
  half the folder has been shown. Optional panorama folder, and optional folder per screen.
- **Lock screen** shows the desktop wallpaper, a random image from another folder,
  or one image you choose.
- **Plug and unplug.** Unplug the monitor and the laptop keeps the image it had (or gets
  a fresh one, if a spanned picture was split across both). Plug back in and your previous
  two-screen arrangement comes back, if it's still within the change interval.

![Different images on each screen](docs/img/separate.jpg)
![Monitor unplugged: the laptop keeps its picture](docs/img/unplugged.jpg)

## Install

Needs Linux Mint 21 or later (Cinnamon on X11). Python 3, GTK and Pillow are already
installed on Mint. Download `boofpaper-0.1.1.tar.gz` from
[ventureindustries.au/boofpaper](https://ventureindustries.au/boofpaper/) or the
[GitHub releases](https://github.com/therealmrblenny/BoofPaper/releases), then:

    tar xf boofpaper-0.1.1.tar.gz && cd boofpaper-0.1.1
    ./install.sh
    boofpaper

That opens the settings window and starts the background service. Turn on
**Start at login** there. BoofPaper is also in the menu under Preferences,
and **Next wallpaper** is in the desktop's right-click menu.

![Settings window](docs/img/settings.png)

To remove it and get your old wallpaper back: `./uninstall.sh`.

## Commands

    boofpaper            settings window
    boofpaper next       new wallpaper now
    boofpaper status     screens, current images, time to the next change
    boofpaper restore    stop, and put back the wallpaper you had before BoofPaper

## Settings file

`~/.config/boofpaper/config.ini`. The settings window writes it, and the service picks up
changes by itself. Extras that aren't in the window:

    [general]
    max_span_upscale = 1.2     # how much a spanned image may be enlarged (1.2 = 20%)
    background = #000000       # colour behind "fit" images

    [output HDMI-0]            # a folder for one screen only (names: boofpaper status)
    folder = ~/Pictures/Wide

The service switches off Cinnamon's own slideshow. If you pick a wallpaper in Cinnamon's
settings, BoofPaper steps aside until you press **Next wallpaper**.

## How it works

Cinnamon can only show one picture. So BoofPaper paints every screen's part onto one
image the size of the whole desktop, and sets Cinnamon to "spanned" (on Cinnamon 6.8 /
Mint 27 through its new `background-mode` and `picture-uri-list` settings). The lock
screen follows the desktop, so it shows the same image. For a different lock image, BoofPaper swaps the
picture when the screen locks and swaps it back when you unlock.

Tests: `python3 -m unittest discover tests`

## Credits

The idea of compositing one desktop-sized image and spanning it, and of correcting
for physical screen size, comes from [Superpaper](https://github.com/hhannine/superpaper)
(MIT, Henri Hänninen) and [HydraPaper](https://gitlab.gnome.org/GabMus/HydraPaper).
BoofPaper's code is its own.

MIT licence. Made in Australia by Damian Macrae.
