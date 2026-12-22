# REDcania

**Reproductor de grabaciones `.camrec`**: abre, mira y convierte las grabaciones de pantalla viejas de Camtasia Studio sin tener Camtasia instalado.

Si tienes un disco o una carpeta llena de archivos `.camrec` de hace años y ya no puedes abrirlos, REDcania es para eso.

> REDcania no está afiliado a TechSmith ni a Camtasia. "Camtasia" es una marca de TechSmith Corporation y se menciona solo para indicar con qué archivos es compatible.

---

## Qué hace

- **Abre archivos `.camrec`** de Camtasia Studio 8 y anteriores, en sus dos formatos internos: el contenedor de Microsoft (OLE) y el ZIP.
- **Reproduce sin extraer nada al disco.** Lee el video por partes directamente del archivo y guarda solo unos **7 segundos en la memoria RAM**. Sirve incluso para grabaciones grandes o guardadas en discos viejos.
- **Junta la imagen y la voz.** Si la grabación guarda el sonido aparte, REDcania lo combina al vuelo para que todo vaya sincronizado.
- **Interfaz parecida a VLC**: barra de tiempo, volumen hasta 125 %, velocidad, pantalla completa, captura de imagen y los mismos atajos de teclado.
- **Lista de reproducción**: arrastra uno o varios archivos a la ventana y se añaden a la lista.
- **Convierte a otros formatos** con FFmpeg:
  - Video: MP4 (H.264 o H.265), MKV, WebM (VP9), AVI y GIF.
  - Solo audio: MP3 y WAV.
  - **CAMREC** (experimental): se abre en REDcania; no está probado en Camtasia.
  - Tres calidades: alta, normal y pequeña.
  - Ventana de renderizado con vista previa y barra de progreso.
- **Música con visualizador "Ámbito"**: al reproducir audio se ve la onda en verde; al convertir una canción a video, esa onda es la imagen.
- **Log de error**: si un archivo no se puede cargar, muestra los detalles y permite copiarlos.
- **Subtítulos automáticos con IA (Whisper)**, *opcional*:
  - Transcribe la voz de la grabación **sin internet**, en tu propio equipo.
  - Puede traducir al inglés.
  - Guarda los subtítulos en `.srt` y los vuelve a cargar solos la próxima vez que abras ese video.
- **También abre videos y audio normales** (MP4, MKV, AVI, WEBM, FLV, MPG, TS, MP3, FLAC, OGG y más) y puedes cargar tus propios subtítulos `.srt`.

**Privacidad:** todo pasa en tu computadora. REDcania no sube tus grabaciones a ningún sitio.

## Descargas

Todo está en [Releases](https://github.com/eltender1227/REDcania/releases/latest).

| Sistema | Archivo | Notas |
|---|---|---|
| **Windows** (64 bits) | `REDcania-1.1-windows-x64-instalador.exe` | Trae VLC incluido. Whisper (subtítulos) es una casilla opcional del instalador. |
| **Linux** (64 bits, Debian/Ubuntu/Mint…) | `redcania_1.1_amd64.deb` | Necesita VLC (`sudo apt install vlc`). Subtítulos: instala también `redcania-whisper_1.1_amd64.deb` (opcional). |
| **Linux** (otras distribuciones) | `REDcania-1.1-linux-x64.tar.gz` | Portable: descomprime y ejecuta `REDcania`. Subtítulos: descomprime `REDcania-whisper-…tar.gz` en `~/.local/share/REDcania/`. |
| **Linux** (32 bits, Debian 12 o más nuevo) | `redcania_1.1_i386.deb` | Instala con `sudo apt install ./redcania_1.1_i386.deb` para que traiga VLC y FFmpeg. Sin arrastrar y soltar. |
| **macOS** (Apple Silicon o Intel) | `REDcania-1.1-macos-arm64.dmg` / `…-intel.dmg` | **Experimental**. Necesita VLC instalado. Subtítulos: descomprime `REDcania-whisper-…zip` en `~/Library/Application Support/REDcania/`. |

Para Windows de 32 bits: `REDcania-1.1-windows-x86-instalador.exe`.

Los instaladores **no están firmados**:
- En **Windows** aparece el aviso azul de SmartScreen: pulsa *Más información* → *Ejecutar de todas formas*.
- En **macOS**, la primera vez abre REDcania con *clic derecho → Abrir*.

## Cómo se usa

1. Abre REDcania.
2. Arrastra un `.camrec` a la ventana, o usa **Medio → Abrir archivo** (`Ctrl+O`).
3. Para convertirlo: **Medio → Convertir / Guardar…** (`Ctrl+R`), elige el formato y la calidad.
4. Para generar subtítulos: **Video → Subtítulos → Generar con Whisper (recomendado)**. Puedes seguir viendo el video mientras se generan.

### Atajos de teclado

| Tecla | Acción |
|---|---|
| `Espacio` | Reproducir / pausa |
| `S` | Detener |
| `F`, `F11` o doble clic | Pantalla completa |
| `Esc` | Salir de pantalla completa |
| `←` / `→` | Retroceder / avanzar 10 segundos |
| `Shift` + `←` / `→` | 3 segundos |
| `Ctrl` + `←` / `→` | 1 minuto |
| `↑` / `↓` o rueda del ratón | Subir / bajar volumen |
| `M` | Silencio |
| `]` / `[` | Más rápido / más lento |
| `=` | Velocidad normal |
| `N` / `P` | Siguiente / anterior de la lista |
| `L` | Repetir |
| `Shift+S` | Captura de imagen |
| `Ctrl+T` | Ir a un momento |
| `Ctrl+O` / `Ctrl+F` | Abrir archivo / abrir carpeta |
| `Ctrl+R` | Convertir / guardar |
| `Ctrl+L` | Mostrar / ocultar la lista |

## Limitaciones conocidas

- **No abre `.trec`**, el formato de Camtasia 9 y posteriores.
- **Todavía no abre proyectos `.camproj`** (está en camino).
- Los subtítulos dependen de cómo se grabó la voz: con micrófono malo o voz muy baja habrá errores, sobre todo en los números.
- Si un `.camrec` está en un disco dañado, REDcania sigue reproduciendo y rellena con silencio o imagen congelada las partes que no se pueden leer.

## Ejecutar desde el código

Necesitas **Python 3.10 o superior** y **VLC** instalado (64 bits en Windows).

```
pip install python-vlc olefile pillow tkinterdnd2 imageio-ffmpeg
python REDcania.pyw
```

Para los subtítulos, pon `whisper-cli` ([whisper.cpp](https://github.com/ggml-org/whisper.cpp)) y un modelo `ggml-small-q5_1.bin` en una carpeta `whisper` junto a `REDcania.pyw`.

## Compilar los instaladores

- **Windows:** PyInstaller (`--windowed`), luego se copian al lado del `.exe` la carpeta `vlc` (`libvlc.dll`, `libvlccore.dll` y `plugins` de VLC 64 bits), `ffmpeg.exe` y, aparte, la carpeta `whisper`. El instalador se crea con [Inno Setup 6](https://jrsoftware.org/isinfo.php) a partir de [`instalador/REDcania.iss`](instalador/REDcania.iss).
- **Linux y macOS:** se compilan en GitHub Actions con el flujo [*Instaladores Linux y macOS*](.github/workflows/instaladores.yml) (se lanza a mano desde la pestaña *Actions*). Usa [`instalador/linux/construir_linux.sh`](instalador/linux/construir_linux.sh), [`instalador/macos/construir_macos.sh`](instalador/macos/construir_macos.sh) y [`instalador/compilar_whisper.sh`](instalador/compilar_whisper.sh), que compila whisper.cpp y descarga los modelos.

## Hecho con

- [VLC / libVLC](https://www.videolan.org/) y [python-vlc](https://github.com/oaubert/python-vlc) para reproducir.
- [FFmpeg](https://ffmpeg.org/) para convertir.
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp) para los subtítulos.
- [olefile](https://github.com/decalage2/olefile) para leer los `.camrec`.
- [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) para arrastrar y soltar.

---

Hecho por [eltender1227](https://github.com/eltender1227), con ayuda de Claude (Anthropic).
