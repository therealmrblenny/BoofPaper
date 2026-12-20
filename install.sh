#!/bin/sh
# Installs BoofPaper for the current user: ~/.local/share/boofpaper + ~/.local/bin/boofpaper
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/boofpaper"
mkdir -p "$DEST" "$HOME/.local/bin" "$HOME/.local/share/applications"
rm -rf "$DEST/boofpaper" && cp -r "$SRC/boofpaper" "$DEST/"
cat > "$HOME/.local/bin/boofpaper" <<EOS
#!/bin/sh
PYTHONPATH="$DEST" exec python3 -m boofpaper "\$@"
EOS
chmod +x "$HOME/.local/bin/boofpaper"
cat > "$HOME/.local/share/applications/boofpaper.desktop" <<EOS
[Desktop Entry]
Type=Application
Name=BoofPaper
Comment=Multi-monitor wallpaper changer
Exec=$HOME/.local/bin/boofpaper
Icon=preferences-desktop-wallpaper
Categories=Settings;DesktopSettings;
EOS
echo "Installed. Run 'boofpaper' (or find BoofPaper in the menu) and switch on 'Start at login'."
