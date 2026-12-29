#!/usr/bin/env bash
# Instala Surco para tu usuario (Linux): sin sudo, todo dentro de tu carpeta personal.
set -e
case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in es*) say() { echo "$1"; } ;; *) say() { echo "$2"; } ;; esac
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/surco/app"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
command -v python3 >/dev/null || { say "Necesitas python3 (sudo pacman -S python)" "You need python3 (sudo pacman -S python)"; exit 1; }
mkdir -p "$DEST" "$BIN" "$APPS"
cp -r "$SRC/surco.py" "$SRC/web" "$DEST/"
cat > "$BIN/surco" <<EOS
#!/usr/bin/env bash
exec python3 "$DEST/surco.py" "\$@"
EOS
chmod +x "$BIN/surco"
cat > "$APPS/surco.desktop" <<EOS
[Desktop Entry]
Type=Application
Name=Surco
Comment=Your music, filed like a record collection
Comment[es]=Tu música, archivada como una colección de discos
Exec=$BIN/surco
Icon=$DEST/web/icon.svg
Terminal=false
Categories=Audio;Music;Player;
StartupWMClass=Surco
EOS
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" >/dev/null 2>&1 || true
say "Listo. Abre Surco desde tu lanzador de apps o escribe: surco" "Done. Open Surco from your app launcher or type: surco"
command -v ffmpeg >/dev/null || say "Opcional: instala ffmpeg para escuchar discos ALAC (sudo pacman -S ffmpeg)." \
  "Optional: install ffmpeg to play ALAC albums (sudo pacman -S ffmpeg)."
command -v chromium >/dev/null || command -v google-chrome-stable >/dev/null || command -v brave >/dev/null || command -v firefox >/dev/null || \
  say "Opcional: con Chromium, Chrome, Brave o Firefox instalado, Surco abre en su propia ventana." \
    "Optional: with Chromium, Chrome, Brave or Firefox installed, Surco opens in its own window."
