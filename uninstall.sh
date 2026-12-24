#!/bin/sh
# Puts back your previous Cinnamon wallpaper and removes BoofPaper.
# Your settings (~/.config/boofpaper) are kept; delete them by hand if you like.
"$HOME/.local/bin/boofpaper" restore 2>/dev/null || true
rm -rf "$HOME/.local/share/boofpaper" "$HOME/.cache/boofpaper" "$HOME/.local/state/boofpaper"
rm -f "$HOME/.local/bin/boofpaper" "$HOME/.local/share/applications/boofpaper.desktop" \
      "$HOME/.config/autostart/boofpaper.desktop" \
      "$HOME/.local/share/nemo/actions/boofpaper-next.nemo_action"
echo "BoofPaper removed."
