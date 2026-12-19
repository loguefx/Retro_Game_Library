#!/bin/sh
# Installs the card helper for this user: the program in ~/.local, the watcher
# started with the desktop (autostart), and "Copy game saves to the NAS" in the
# app menu. Needs Cachy Console (its NAS settings and save code), PySide6 and
# python-gobject. ./install.sh --remove takes it all away again.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
lib="$HOME/.local/lib/retro-game-library"
bin="$HOME/.local/bin/rgl-card"
auto="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/rgl-card-watch.desktop"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications/rgl-card.desktop"

if [ "${1:-}" = "--remove" ]; then
    pkill -u "$(id -u)" -f "$lib/../../bin/rgl-card watch|$bin watch" 2>/dev/null || true
    rm -rf "$lib/rgl_card"
    rm -f "$bin" "$auto" "$apps"
    echo "Removed the card helper."
    exit 0
fi

python3 -c "import PySide6, gi" || { echo "Needs PySide6 and python-gobject (pacman -S pyside6 python-gobject)."; exit 1; }
mkdir -p "$lib" "$(dirname "$bin")" "$(dirname "$auto")" "$(dirname "$apps")"
rm -rf "$lib/rgl_card.new"
cp -r "$here/rgl_card" "$lib/rgl_card.new"
find "$lib/rgl_card.new" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$lib/rgl_card"
mv "$lib/rgl_card.new" "$lib/rgl_card"
install -m 755 "$here/bin/rgl-card" "$bin"

cat > "$auto" <<EOF
[Desktop Entry]
Type=Application
Name=Game saves from SD cards
Comment=Offers to copy game saves to the NAS when a handheld's SD card goes in
Exec=$bin watch
Icon=media-flash-sd-mmc
X-KDE-autostart-phase=2
NoDisplay=true
EOF

cat > "$apps" <<EOF
[Desktop Entry]
Type=Application
Name=Copy game saves to the NAS
Comment=Copy game saves from a handheld's SD card or a folder to the NAS
Exec=$bin open
Icon=media-flash-sd-mmc
Categories=Game;Utility;
EOF

echo "Installed. The watcher starts with the desktop; to start it now: $bin watch &"
