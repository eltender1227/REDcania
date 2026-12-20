#!/usr/bin/env bash
# Compila REDcania para Linux (x86_64) y crea:
#   redcania_VERSION_amd64.deb                 instalador (pide VLC del sistema)
#   redcania-whisper_VERSION_amd64.deb         subtitulos con IA, OPCIONAL
#   REDcania-VERSION-linux-x64.tar.gz          version portable
#   REDcania-whisper-VERSION-linux-x64.tar.gz  Whisper portable (descomprimir en ~/.local/share/REDcania)
# Lo usa .github/workflows/instaladores.yml. Uso: bash instalador/linux/construir_linux.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$RAIZ"
VERSION="$(sed -n "s/^VERSION = '\([^']*\)'.*/\1/p" REDcania.pyw | head -n1)"
[ -n "$VERSION" ] || { echo "No se pudo leer VERSION"; exit 1; }
TRABAJO="$RAIZ/build/linux"
SALIDA="$RAIZ/dist/linux"
rm -rf "$TRABAJO"; mkdir -p "$TRABAJO" "$SALIDA"
echo "== REDcania $VERSION (Linux x64) =="

python3 -c "import tkinter" || { echo "Falta tkinter"; exit 1; }
python3 -m venv "$TRABAJO/venv"
# shellcheck disable=SC1091
source "$TRABAJO/venv/bin/activate"
pip install --upgrade pip
pip install pyinstaller pillow python-vlc olefile tkinterdnd2 imageio-ffmpeg

pyinstaller --noconfirm --clean --windowed --name REDcania \
    --distpath "$TRABAJO/dist" --workpath "$TRABAJO/pyi" --specpath "$TRABAJO/pyi" \
    --add-data "$RAIZ/logo.png:." --add-data "$RAIZ/logo_nombre.png:." \
    --add-data "$RAIZ/icono.png:." --add-data "$RAIZ/REDcania.ico:." \
    --collect-all tkinterdnd2 --hidden-import olefile --exclude-module imageio_ffmpeg \
    "$RAIZ/REDcania.pyw"
APP="$TRABAJO/dist/REDcania"
cp "$(python3 -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')" "$APP/ffmpeg"
chmod +x "$APP/ffmpeg" "$APP/REDcania"
"$APP/ffmpeg" -hide_banner -decoders | grep -q tscc || echo "AVISO: este ffmpeg no trae el decodificador TSCC de los camrec"

# --- Whisper (aparte)
bash "$RAIZ/instalador/compilar_whisper.sh" "$TRABAJO/whisper"

# --- portables
tar -C "$TRABAJO/dist" -czf "$SALIDA/REDcania-$VERSION-linux-x64.tar.gz" REDcania
tar -C "$TRABAJO" -czf "$SALIDA/REDcania-whisper-$VERSION-linux-x64.tar.gz" whisper

# --- .deb del programa: /opt/redcania + lanzador + icono + tipo de archivo .camrec
D="$TRABAJO/deb-redcania"
mkdir -p "$D/DEBIAN" "$D/opt" "$D/usr/bin" "$D/usr/share/applications" \
         "$D/usr/share/icons/hicolor/256x256/apps" "$D/usr/share/mime/packages"
cp -r "$APP" "$D/opt/redcania"
ln -s /opt/redcania/REDcania "$D/usr/bin/redcania"
cp "$RAIZ/icono.png" "$D/usr/share/icons/hicolor/256x256/apps/redcania.png"
cat > "$D/usr/share/applications/redcania.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=REDcania
Comment=Reproductor de grabaciones .camrec
Exec=redcania %F
Icon=redcania
Terminal=false
Categories=AudioVideo;Video;Player;
MimeType=video/x-camrec;
EOF
cat > "$D/usr/share/mime/packages/redcania.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="video/x-camrec">
    <comment>Grabacion de Camtasia</comment>
    <glob pattern="*.camrec"/>
  </mime-type>
</mime-info>
EOF
TAM=$(du -sk "$D" | cut -f1)
cat > "$D/DEBIAN/control" <<EOF
Package: redcania
Version: $VERSION
Section: video
Priority: optional
Architecture: amd64
Depends: vlc | libvlc5
Installed-Size: $TAM
Maintainer: eltender1227 <eltender1227@users.noreply.github.com>
Homepage: https://eltender1227.github.io/REDcania/
Description: Reproductor de grabaciones .camrec de Camtasia
 Abre, reproduce y convierte las grabaciones .camrec de Camtasia Studio 8
 y anteriores sin tener Camtasia. Para subtitulos con IA instala ademas
 el paquete opcional redcania-whisper.
EOF
cat > "$D/DEBIAN/postinst" <<'EOF'
#!/bin/sh
command -v update-mime-database >/dev/null && update-mime-database /usr/share/mime || true
command -v update-desktop-database >/dev/null && update-desktop-database -q || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
EOF
chmod 755 "$D/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$D" "$SALIDA/redcania_${VERSION}_amd64.deb"

# --- .deb opcional de Whisper
W="$TRABAJO/deb-whisper"
mkdir -p "$W/DEBIAN" "$W/opt/redcania"
cp -r "$TRABAJO/whisper" "$W/opt/redcania/whisper"
TAM=$(du -sk "$W" | cut -f1)
cat > "$W/DEBIAN/control" <<EOF
Package: redcania-whisper
Version: $VERSION
Section: video
Priority: optional
Architecture: amd64
Depends: redcania (= $VERSION)
Installed-Size: $TAM
Maintainer: eltender1227 <eltender1227@users.noreply.github.com>
Homepage: https://eltender1227.github.io/REDcania/
Description: Subtitulos con IA para REDcania (opcional)
 whisper.cpp y los modelos base y small para generar subtitulos de las
 grabaciones sin internet.
EOF
dpkg-deb --root-owner-group --build "$W" "$SALIDA/redcania-whisper_${VERSION}_amd64.deb"

ls -la "$SALIDA"
