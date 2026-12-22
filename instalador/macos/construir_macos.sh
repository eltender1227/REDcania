#!/usr/bin/env bash
# Compila REDcania para macOS (Apple Silicon o Intel, segun la maquina) y crea:
#   REDcania-VERSION-macos-ARQ.dmg            la app (arrastrar a Aplicaciones). Pide VLC instalado.
#   REDcania-whisper-VERSION-macos-ARQ.zip    subtitulos con IA, OPCIONAL
# EXPERIMENTAL y sin firmar. Lo usa .github/workflows/instaladores.yml.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$RAIZ"
VERSION="$(sed -n "s/^VERSION = '\([^']*\)'.*/\1/p" REDcania.pyw | head -n1)"
[ -n "$VERSION" ] || { echo "No se pudo leer VERSION"; exit 1; }
case "$(uname -m)" in arm64) ARQ=arm64 ;; *) ARQ=intel ;; esac
TRABAJO="$RAIZ/build/macos-$ARQ"
SALIDA="$RAIZ/dist/macos"
rm -rf "$TRABAJO"; mkdir -p "$TRABAJO" "$SALIDA"
echo "== REDcania $VERSION (macOS $ARQ) =="

python3 -c "import tkinter; print('Tk', tkinter.TkVersion)"
python3 -m venv "$TRABAJO/venv"
# shellcheck disable=SC1091
source "$TRABAJO/venv/bin/activate"
pip install --upgrade pip
pip install pyinstaller pillow python-vlc olefile tkinterdnd2 imageio-ffmpeg

pyinstaller --noconfirm --clean --windowed --name REDcania \
    --icon "$RAIZ/icono.png" --osx-bundle-identifier io.github.eltender1227.redcania \
    --distpath "$TRABAJO/dist" --workpath "$TRABAJO/pyi" --specpath "$TRABAJO/pyi" \
    --add-data "$RAIZ/logo.png:." --add-data "$RAIZ/logo_nombre.png:." --add-data "$RAIZ/start.wav:." \
    --add-data "$RAIZ/icono.png:." --add-data "$RAIZ/REDcania.ico:." \
    --collect-all tkinterdnd2 --hidden-import olefile --exclude-module imageio_ffmpeg \
    "$RAIZ/REDcania.pyw"
APPB="$TRABAJO/dist/REDcania.app"
cp "$(python3 -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')" "$APPB/Contents/MacOS/ffmpeg"
chmod +x "$APPB/Contents/MacOS/ffmpeg"
# que se abran los .camrec con REDcania
/usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes array" \
    -c "Add :CFBundleDocumentTypes:0 dict" \
    -c "Add :CFBundleDocumentTypes:0:CFBundleTypeName string Grabacion de Camtasia" \
    -c "Add :CFBundleDocumentTypes:0:CFBundleTypeRole string Viewer" \
    -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions array" \
    -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions:0 string camrec" \
    -c "Set :CFBundleShortVersionString $VERSION" "$APPB/Contents/Info.plist"
# al anadir archivos hay que volver a firmar (firma local, sin certificado)
codesign --force --deep --sign - "$APPB"

# --- .dmg con acceso directo a Aplicaciones
mkdir -p "$TRABAJO/dmg"
cp -R "$APPB" "$TRABAJO/dmg/"
ln -s /Applications "$TRABAJO/dmg/Aplicaciones"
cat > "$TRABAJO/dmg/LEEME.txt" <<EOF
REDcania $VERSION para macOS ($ARQ) - EXPERIMENTAL

1. Instala VLC desde https://www.videolan.org (REDcania usa su motor de video).
2. Arrastra REDcania a la carpeta Aplicaciones.
3. La primera vez: clic derecho sobre REDcania > Abrir > Abrir
   (la app no esta firmada por Apple).

Subtitulos con IA (opcional): descarga REDcania-whisper-$VERSION-macos-$ARQ.zip
y descomprimelo en:  ~/Library/Application Support/REDcania/
EOF
DMG="$SALIDA/REDcania-$VERSION-macos-$ARQ.dmg"
# icono de la caja para el disco: se crea un dmg escribible, se marca y se comprime
mkdir -p "$TRABAJO/caja.iconset"
for t in 16 32 128 256; do
    sips -z $t $t "$RAIZ/instalador/caja.png" --out "$TRABAJO/caja.iconset/icon_${t}x${t}.png" >/dev/null
done
iconutil -c icns "$TRABAJO/caja.iconset" -o "$TRABAJO/dmg/.VolumeIcon.icns"
hdiutil create -volname "REDcania" -srcfolder "$TRABAJO/dmg" -ov -format UDRW -fs HFS+ "$TRABAJO/rw.dmg"
hdiutil attach "$TRABAJO/rw.dmg" -nobrowse -mountpoint "$TRABAJO/montado"
SetFile -a C "$TRABAJO/montado" || echo "AVISO: no se pudo poner el icono al disco"
hdiutil detach "$TRABAJO/montado"
hdiutil convert "$TRABAJO/rw.dmg" -format UDZO -ov -o "$DMG"

# --- Whisper (aparte)
bash "$RAIZ/instalador/compilar_whisper.sh" "$TRABAJO/whisper"
(cd "$TRABAJO" && zip -qry "$SALIDA/REDcania-whisper-$VERSION-macos-$ARQ.zip" whisper)

ls -la "$SALIDA"
