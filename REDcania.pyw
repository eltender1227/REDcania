"""REDcania - reproductor de grabaciones .camrec de Camtasia.

Un .camrec es un contenedor compuesto de Microsoft (o un ZIP, en versiones
mas nuevas) con la pantalla (Screen_Stream.avi) y el sonido (SysAudio.wav)
por separado. REDcania lee esos flujos a trozos, directo del archivo y sin
modificarlo nunca: VLC solo guarda en RAM unos segundos por delante. Video
y sonido van en dos reproductores sincronizados. Puede convertir a MP4, MKV,
WebM, AVI, GIF, MP3 o WAV.

Uso: doble clic, o  pythonw REDcania.pyw [archivo_o_carpeta ...]
"""
import bisect
import http.server
import os
import re
import shutil
import time
import uuid
import subprocess
import sys
import tempfile
import threading
import queue
import pathlib
import zipfile
import zlib
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox, simpledialog

APP = 'REDcania'
VERSION = '1.1'
ROJO = '#d91f26'
ROJO_OSC = '#a3161b'
GRIS_FONDO = '#f0f0f0'
GRIS_BORDE = '#c8c8c8'
CONGELADO = getattr(sys, 'frozen', False)          # compilado con PyInstaller
# carpeta del programa (donde estan whisper/, vlc/, ffmpeg) y de los recursos (logos)
CARPETA_APP = os.path.dirname(sys.executable) if CONGELADO else os.path.dirname(os.path.abspath(__file__))
RECURSOS = getattr(sys, '_MEIPASS', CARPETA_APP)
WINDOWS, MAC = os.name == 'nt', sys.platform == 'darwin'
EXE = '.exe' if WINDOWS else ''
CACHE_RAIZ = os.path.join(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir(), APP, 'cache')
# cada ventana usa su propia subcarpeta: asi una no le borra los videos a otra
CACHE = os.path.join(CACHE_RAIZ, str(os.getpid()))


def proceso_vivo(pid):
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        codigo = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(codigo))
        k.CloseHandle(h)
        return codigo.value == 259             # STILL_ACTIVE
    except Exception:
        return True                            # ante la duda, no borrar


def limpiar_huerfanos():
    """Borra lo que dejaron ventanas de REDcania que ya no estan abiertas."""
    try:
        entradas = os.listdir(CACHE_RAIZ)
    except OSError:
        return
    for n in entradas:
        p = os.path.join(CACHE_RAIZ, n)
        if os.path.isfile(p):                  # restos de versiones anteriores
            try:
                os.remove(p)
            except OSError:
                pass
        elif n.isdigit() and int(n) != os.getpid() and not proceso_vivo(int(n)):
            shutil.rmtree(p, ignore_errors=True)
EXT_VIDEO = ('.avi', '.mp4', '.m4v', '.mov', '.wmv', '.asf', '.mkv', '.webm', '.flv', '.f4v', '.mpg', '.mpeg',
             '.mpe', '.m1v', '.m2v', '.vob', '.ts', '.mts', '.m2ts', '.3gp', '.3g2', '.ogv', '.ogm', '.rm',
             '.rmvb', '.divx', '.dv', '.mxf', '.nsv', '.nuv', '.amv', '.wtv', '.dvr-ms', '.gif', '.y4m')
EXT_AUDIO = ('.wav', '.mp3', '.m4a', '.aac', '.ogg', '.oga', '.opus', '.flac', '.wma', '.aiff', '.aif', '.ac3',
             '.dts', '.amr', '.ape', '.mka', '.mid', '.midi', '.ra', '.au')
EXT_LISTA = ('.camrec', '.trec') + EXT_VIDEO + EXT_AUDIO
TIPOS = [('Grabaciones, videos y audio', ' '.join('*' + e for e in EXT_LISTA)),
         ('Grabaciones Camtasia', '*.camrec *.trec'),
         ('Videos', ' '.join('*' + e for e in EXT_VIDEO)),
         ('Audio', ' '.join('*' + e for e in EXT_AUDIO)),
         ('Todos los archivos', '*.*')]
SIN_VENTANA = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW (solo Windows)
PAR = 'scale=trunc(iw/2)*2:trunc(ih/2)*2'
CALIDADES = ['Alta', 'Normal', 'Pequena']


def _q(c, alta, normal, peq):
    return str({'Alta': alta, 'Normal': normal, 'Pequena': peq}[c])


def _x264(c):
    return ['-vf', PAR, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', _q(c, 18, 23, 28),
            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k']


def _gif(c):
    fps, ancho = {'Alta': (15, 1280), 'Normal': (10, 960), 'Pequena': (8, 640)}[c]
    return ['-vf', f"fps={fps},scale='min(iw,{ancho})':-2:flags=lanczos,"
                   "split[a][b];[a]palettegen[p];[b][p]paletteuse", '-an']


PERFILES = {
    'Video - H.264 + AAC (MP4)': ('.mp4', lambda c: _x264(c) + ['-movflags', '+faststart']),
    'Video - H.265 + AAC (MP4)': ('.mp4', lambda c: [
        '-vf', PAR, '-c:v', 'libx265', '-preset', 'fast', '-crf', _q(c, 20, 26, 30),
        '-pix_fmt', 'yuv420p', '-tag:v', 'hvc1', '-c:a', 'aac', '-b:a', '160k',
        '-movflags', '+faststart']),
    'Video - H.264 + AAC (MKV)': ('.mkv', _x264),
    'Video - VP9 + Opus (WebM)': ('.webm', lambda c: [
        '-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', _q(c, 24, 32, 40), '-row-mt', '1',
        '-deadline', 'good', '-cpu-used', '4', '-pix_fmt', 'yuv420p',
        '-c:a', 'libopus', '-b:a', '128k']),
    'Video - MPEG-4 + MP3 (AVI)': ('.avi', lambda c: [
        '-c:v', 'mpeg4', '-q:v', _q(c, 2, 4, 7), '-c:a', 'libmp3lame', '-q:a', '2']),
    # el AVI que sale de aqui se mete despues dentro del contenedor .camrec (escribir_camrec)
    'Grabacion CAMREC (experimental)': ('.camrec', lambda c: [
        '-vf', PAR, '-c:v', 'mpeg4', '-q:v', _q(c, 2, 4, 7), '-pix_fmt', 'yuv420p',
        '-c:a', 'pcm_s16le', '-f', 'avi']),
    'Animacion - GIF': ('.gif', _gif),
    'Audio - MP3': ('.mp3', lambda c: ['-vn', '-c:a', 'libmp3lame', '-q:a', _q(c, 0, 2, 5)]),
    'Audio - WAV': ('.wav', lambda c: ['-vn', '-c:a', 'pcm_s16le']),
}

try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES  # arrastrar y soltar archivos
except Exception:
    TkinterDnD = DND_FILES = None

try:
    import olefile  # camrec antiguos: contenedor de Microsoft en vez de ZIP
except Exception:
    olefile = None

def _preparar_vlc():
    """Usa el VLC que viene con REDcania (carpeta vlc/ junto al programa) si existe;
    si no, el VLC instalado en el sistema."""
    d = os.path.join(CARPETA_APP, 'vlc')
    if WINDOWS and os.path.exists(os.path.join(d, 'libvlc.dll')):
        os.environ['PYTHON_VLC_MODULE_PATH'] = d
        os.environ['PYTHON_VLC_LIB_PATH'] = os.path.join(d, 'libvlc.dll')
        os.environ['VLC_PLUGIN_PATH'] = os.path.join(d, 'plugins')
        try:
            os.add_dll_directory(d)
        except Exception:
            pass


_preparar_vlc()
try:
    import vlc
    vlc.Instance  # falla si no encontro libvlc
except Exception as e:  # sin VLC no hay reproductor
    r = tk.Tk(); r.withdraw()
    if WINDOWS:
        consejo = 'Reinstala REDcania, o instala VLC de 64 bits desde videolan.org.'
    elif MAC:
        consejo = 'Instala VLC desde videolan.org y ponlo en la carpeta Aplicaciones.'
    else:
        consejo = 'Instala VLC con el gestor de paquetes (por ejemplo: sudo apt install vlc).'
    messagebox.showerror(APP, 'No se pudo cargar el motor de VLC.\n\n' + consejo + '\n\n' + str(e))
    sys.exit(1)


def abrir_carpeta(ruta):
    os.makedirs(ruta, exist_ok=True)
    if WINDOWS:
        os.startfile(ruta)
    else:
        subprocess.Popen(['open' if MAC else 'xdg-open', ruta])


def fmt(ms):
    s = max(0, int((ms or 0) // 1000))
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def gb(n):
    if n >= 1024**3:
        return f'{n / 1024**3:.2f} GB'
    return f'{n / 1024**2:.1f} MB'


def ffmpeg_exe():
    propio = os.path.join(CARPETA_APP, 'ffmpeg' + EXE)
    if os.path.exists(propio):
        return propio
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which('ffmpeg')


def tipo(ruta):
    with open(ruta, 'rb') as f:
        c = f.read(12)
    if c[:2] == b'PK':
        return 'zip'
    if c[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        return 'ole'
    if c[:4] == b'RIFF':
        return 'avi'
    return 'otro'


def escribir_camrec(avi, destino):
    """Mete un AVI en un .camrec: contenedor compuesto de Microsoft (version 4, sectores
    de 4 KB) con el flujo Screen_Stream.avi. Copia por bloques, sin cargarlo en memoria."""
    import struct
    SEC, FIN, FATSECT, DIFSECT, LIBRE = 4096, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFC, 0xFFFFFFFF
    real = os.path.getsize(avi)
    tam = max(real, SEC)                         # menos de 4 KB iria al "mini flujo"
    n = (tam + SEC - 1) // SEC                   # sectores de datos
    nfat = ndif = 0
    while True:                                  # la FAT tambien ocupa sectores que ella describe
        f = (n + 1 + nfat + ndif + 1023) // 1024
        d = (max(0, f - 109) + 1022) // 1023
        if (f, d) == (nfat, ndif):
            break
        nfat, ndif = f, d
    primer_fat, primer_dif = n + 1, n + 1 + nfat
    sectores_fat = list(range(primer_fat, primer_fat + nfat))

    cab = struct.pack('<8s16sHHHHH6sIIIIIIIII', bytes.fromhex('D0CF11E0A1B11AE1'), b'', 0x3E, 4, 0xFFFE,
                      12, 6, b'', 1, nfat, n, 0, 4096, FIN, 0, primer_dif if ndif else FIN, ndif)
    cab += struct.pack('<109I', *(sectores_fat[:109] + [LIBRE] * (109 - len(sectores_fat[:109]))))

    def entrada(nombre, clase, hijo, inicio, largo):
        u = (nombre + '\0').encode('utf-16-le') if nombre else b''
        return struct.pack('<64sHBBIII16sIQQIQ', u, len(u), clase, 1 if clase else 0, LIBRE, LIBRE, hijo,
                           b'', 0, 0, 0, inicio, largo)

    directorio = (entrada('Root Entry', 5, 1, FIN, 0) + entrada('Screen_Stream.avi', 2, LIBRE, 0, tam)
                  + entrada('', 0, LIBRE, 0, 0) * 30)
    fat = list(range(1, n)) + [FIN, FIN] + [FATSECT] * nfat + [DIFSECT] * ndif
    fat += [LIBRE] * (nfat * 1024 - len(fat))

    parte = destino + '.parte'
    try:
        with open(avi, 'rb') as e, open(parte, 'wb') as o:
            o.write(cab.ljust(SEC, b'\0'))
            shutil.copyfileobj(e, o, 1 << 20)
            o.write(b'\0' * (n * SEC - real))
            o.write(directorio)
            o.write(struct.pack(f'<{len(fat)}I', *fat))
            resto = sectores_fat[109:]
            for i in range(ndif):
                trozo = resto[i * 1023:(i + 1) * 1023]
                sig = primer_dif + i + 1 if i + 1 < ndif else FIN
                o.write(struct.pack('<1024I', *(trozo + [LIBRE] * (1023 - len(trozo)) + [sig])))
        os.replace(parte, destino)
    finally:
        if os.path.exists(parte):
            os.remove(parte)


def muestras_ambito(fuente, segundos, n=1100):
    """Unas pocas muestras del sonido (mono, 22 kHz) a partir de 'segundos', para el visualizador."""
    import array
    # al saltar, el decodificador (MP3 sobre todo) arranca en silencio: se empieza antes y se usa el final
    desde = max(0, segundos - 0.25)
    largo = segundos - desde + n / 22050
    r = subprocess.run([ffmpeg_exe(), '-v', 'error', '-nostdin', '-ss', f'{desde:.3f}', '-i', fuente,
                        '-map', '0:a:0', '-t', f'{largo:.3f}', '-ac', '1', '-ar', '22050', '-f', 's16le', '-'],
                       capture_output=True, timeout=10, creationflags=SIN_VENTANA)
    m = array.array('h')
    m.frombytes(r.stdout[:len(r.stdout) // 2 * 2])
    return m[-n:]


def dibujar_ambito(lienzo, muestras, ancho, alto):
    """Visualizador "Ambito": la onda del sonido como una linea verde sobre negro."""
    medio, n = alto / 2, len(muestras)
    if n < 2:
        muestras, n = [0, 0], 2
    puntos = []
    for i, v in enumerate(muestras):
        puntos += (i * ancho / (n - 1), medio - v / 32768 * alto * 0.45)
    if lienzo.find_withtag('onda'):
        lienzo.coords('onda', *puntos)
    else:
        lienzo.delete('all')
        lienzo.create_line(*puntos, fill='#99cc00', width=1, tags='onda')


def unidad(ruta):
    return os.path.splitdrive(os.path.abspath(ruta))[0].upper()


def carpeta_datos():
    """Carpeta de datos del usuario (ahi puede ir el paquete opcional de Whisper en Linux/Mac)."""
    if WINDOWS:
        return os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), APP)
    if MAC:
        return os.path.expanduser('~/Library/Application Support/REDcania')
    return os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'REDcania')


CARPETA_SUBS = os.path.join(os.path.expanduser('~'), 'Documents', 'REDcania - Subtitulos')


def carpeta_whisper():
    """whisper.cpp: primero el que venga con REDcania, si no el que instalo YTLoader."""
    candidatas = [os.path.join(CARPETA_APP, 'whisper'), os.path.join(carpeta_datos(), 'whisper')]
    if WINDOWS:
        candidatas.append(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'YTLoader', 'whisper'))
    for d in candidatas:
        if os.path.exists(os.path.join(d, 'whisper-cli' + EXE)):
            return d
    return None


def ruta_srt(original):
    """Donde se guardan los subtitulos de un video (nunca junto al original)."""
    import hashlib
    base = os.path.splitext(os.path.basename(original))[0]
    h = hashlib.sha1(os.path.normcase(os.path.abspath(original)).encode('utf-8')).hexdigest()[:8]
    return os.path.join(CARPETA_SUBS, f'{base} [{h}].srt')


SEG_BUFFER = 7       # segundos que VLC guarda en RAM por delante
BLOQUE_RED = 256 * 1024


class FlujoOLE:
    """Un video o audio dentro de un .camrec (contenedor compuesto de Microsoft),
    leido a trozos directamente del disco: nunca se copia entero.

    Al abrir se recorre la tabla de sectores (FAT) una sola vez y se guarda como
    tramos contiguos (posicion en el flujo -> posicion en el archivo). Leer un
    trozo es entonces un seek + read. Un sector ilegible se devuelve como ceros
    (negro o silencio) en vez de romper la reproduccion."""

    def __init__(self, ruta, o, nombre):
        self.ruta, self.nombre = ruta, nombre
        e = o.direntries[o._find(nombre)]
        self.size = e.size
        self.fallos = 0
        self.lock = threading.Lock()
        self.memoria = None
        self.inicios, self.pos_archivo, self.largos = [], [], []
        if e.size < o.minisectorcutoff:            # flujo pequeno: va en el mini-stream
            with o.openstream(nombre) as f:
                self.memoria = f.read()
            return
        ss, sect, hecho = o.sectorsize, e.isectStart, 0
        while hecho < e.size and sect < 0xFFFFFFFA:
            inicio, n = sect, 1
            sect = o.fat[sect]
            while sect == inicio + n:
                n += 1
                sect = o.fat[sect]
            largo = min(n * ss, e.size - hecho)
            self.inicios.append(hecho)
            self.pos_archivo.append((inicio + 1) * ss)
            self.largos.append(largo)
            hecho += largo
        if hecho < e.size:                          # cadena rota: el resto, en ceros
            self.inicios.append(hecho)
            self.pos_archivo.append(None)
            self.largos.append(e.size - hecho)
        self.fp = open(ruta, 'rb')

    def _leer_disco(self, pos, n):
        try:
            with self.lock:
                self.fp.seek(pos)
                b = self.fp.read(n)
            return b + bytes(n - len(b))
        except OSError:
            if n > 65536:                           # reintentar en trozos pequenos
                return b''.join(self._leer_disco(pos + i, min(65536, n - i)) for i in range(0, n, 65536))
            self.fallos += 1
            return bytes(n)

    def leer(self, off, n):
        if self.memoria is not None:
            return self.memoria[off:off + n]
        n = max(0, min(n, self.size - off))
        partes = []
        while n > 0:
            i = bisect.bisect_right(self.inicios, off) - 1
            dentro = off - self.inicios[i]
            k = min(n, self.largos[i] - dentro)
            p = self.pos_archivo[i]
            partes.append(bytes(k) if p is None else self._leer_disco(p + dentro, k))
            off += k
            n -= k
        return b''.join(partes)

    def cerrar(self):
        fp = getattr(self, 'fp', None)
        if fp:
            with self.lock:
                fp.close()


class YaTraeSonido(ValueError):
    """El video del camrec ya lleva el sonido dentro (normalmente el micro)."""


def _u32(b, i=0):
    return int.from_bytes(b[i:i + 4], 'little')


def _chunk(fourcc, datos):
    return fourcc + len(datos).to_bytes(4, 'little') + datos + b'\0' * (len(datos) & 1)


class AVIVirtual:
    """Un AVI con video Y sonido que no existe en disco: se arma al vuelo.

    Toma los fotogramas de Screen_Stream.avi y el sonido de SysAudio.wav (los dos
    leidos a trozos del camrec) y los presenta como un unico AVI entrelazado
    (fotograma, sonido de ese fotograma, fotograma, ...) con su indice. Asi VLC
    reproduce un solo archivo: sonido sincronizado y saltos que funcionan.
    Solo se guardan en memoria las cabeceras y el indice; los datos se leen del
    camrec cuando VLC los pide."""

    nombre = 'camrec.avi'

    def __init__(self, video, audio):
        self.video, self.audio = video, audio
        hdrl, movi_pos, idx_off, idx_size = self._estructura_avi(video)
        avih, strh_v, strf_v = self._cabeceras_video(hdrl)
        fmt, data_off, data_size = self._wav(audio)
        block = max(1, int.from_bytes(fmt[12:14], 'little'))
        bytes_seg = _u32(fmt, 8)
        scale, rate = _u32(strh_v, 20), _u32(strh_v, 24)
        if not (scale and rate and bytes_seg):
            raise ValueError('cabeceras sin datos de tiempo')

        # fotogramas del video segun su indice idx1: (id, flags, pos_en_fuente, tamano)
        idx = video.leer(idx_off, idx_size)
        crudos = [(idx[i:i + 4], _u32(idx, i + 4), _u32(idx, i + 8), _u32(idx, i + 12))
                  for i in range(0, len(idx) - 15, 16)]
        crudos = [c for c in crudos if c[0][:2] == b'00' and c[0][2:] in (b'dc', b'db')]
        if not crudos:
            raise ValueError('el AVI no tiene indice de fotogramas')
        base = movi_pos if crudos[0][2] < movi_pos else 0   # offsets relativos a 'movi' o absolutos
        frames = [(c[0], c[1], base + c[2] + 8, c[3]) for c in crudos]

        # tramos del archivo virtual: (inicio, largo, fuente, pos) donde fuente es
        # 'b' (bytes en memoria), 'v' (video) o 'a' (audio)
        self.inicios, self.tramos = [], []
        self.size = 0

        def poner(largo, fuente, pos):
            if largo:
                self.inicios.append(self.size)
                self.tramos.append((largo, fuente, pos))
                self.size += largo

        def bytes_hasta(n_frames):   # sonido que corresponde a los primeros n fotogramas
            return min(data_size, (n_frames * scale * bytes_seg // rate) // block * block)

        indice, movi, max_v, max_a = [], [], 0, 0
        movi_rel = 4                                    # offsets del indice: desde 'movi'
        hecho_a = 0
        n = len(frames)
        for i, (cid, flags, pos, tam) in enumerate(frames):
            movi.append((cid + tam.to_bytes(4, 'little'), 'v', pos, tam))
            indice.append((cid, flags, movi_rel, tam))
            movi_rel += 8 + tam + (tam & 1)
            max_v = max(max_v, tam)
            hasta = bytes_hasta(i + 1) if i < n - 1 else data_size    # el resto, al final
            k = hasta - hecho_a
            if k > 0:
                movi.append((b'01wb' + k.to_bytes(4, 'little'), 'a', data_off + hecho_a, k))
                indice.append((b'01wb', 0x10, movi_rel, k))
                movi_rel += 8 + k + (k & 1)
                max_a = max(max_a, k)
                hecho_a = hasta

        # --- cabeceras
        avih = bytearray(avih[:56].ljust(56, b'\0'))
        avih[12:16] = (0x10 | 0x100).to_bytes(4, 'little')       # HASINDEX | ISINTERLEAVED
        avih[16:20] = n.to_bytes(4, 'little')
        avih[24:28] = (2).to_bytes(4, 'little')                  # 2 flujos
        avih[28:32] = (max(max_v, max_a) + 16).to_bytes(4, 'little')
        strh_a = (b'auds' + b'\0' * 4 + (0).to_bytes(4, 'little') + b'\0' * 4 + (0).to_bytes(4, 'little')
                  + block.to_bytes(4, 'little') + bytes_seg.to_bytes(4, 'little') + (0).to_bytes(4, 'little')
                  + (hecho_a // block).to_bytes(4, 'little') + (max_a + 16).to_bytes(4, 'little')
                  + (0xFFFFFFFF).to_bytes(4, 'little') + block.to_bytes(4, 'little') + b'\0' * 8)
        strf_a = fmt if len(fmt) >= 18 else fmt[:16] + b'\0\0'
        hdrl_nuevo = b'hdrl' + _chunk(b'avih', bytes(avih)) \
            + _chunk(b'LIST', b'strl' + _chunk(b'strh', strh_v) + _chunk(b'strf', strf_v)) \
            + _chunk(b'LIST', b'strl' + _chunk(b'strh', strh_a) + _chunk(b'strf', strf_a))
        idx1 = b''.join(c + f.to_bytes(4, 'little') + o.to_bytes(4, 'little') + t.to_bytes(4, 'little')
                        for c, f, o, t in indice)
        movi_size = 4 + sum(8 + t + (t & 1) for _, _, _, t in movi)
        riff_size = 4 + (8 + len(hdrl_nuevo)) + (8 + movi_size) + (8 + len(idx1))

        poner(12, 'b', b'RIFF' + riff_size.to_bytes(4, 'little') + b'AVI ')
        poner(8 + len(hdrl_nuevo), 'b', _chunk(b'LIST', hdrl_nuevo))
        poner(12, 'b', b'LIST' + movi_size.to_bytes(4, 'little') + b'movi')
        for cab, fuente, pos, tam in movi:
            poner(8, 'b', cab)
            poner(tam, fuente, pos)
            if tam & 1:
                poner(1, 'b', b'\0')
        poner(8 + len(idx1), 'b', b'idx1' + len(idx1).to_bytes(4, 'little') + idx1)
        self.duracion_ms = n * scale * 1000 // rate

    @staticmethod
    def _estructura_avi(f):
        cab = f.leer(0, 12)
        if cab[:4] != b'RIFF' or cab[8:12] != b'AVI ':
            raise ValueError('no es un AVI')
        fin = min(f.size, 8 + _u32(cab, 4))
        off, hdrl, movi_pos, idx = 12, None, None, None
        while off + 8 <= fin:
            h = f.leer(off, 12)
            cid, tam = h[:4], _u32(h, 4)
            if cid == b'LIST' and h[8:12] == b'hdrl':
                hdrl = f.leer(off + 12, tam - 4)
            elif cid == b'LIST' and h[8:12] == b'movi':
                movi_pos = off + 8
            elif cid == b'idx1':
                idx = (off + 8, tam)
            off += 8 + tam + (tam & 1)
        if off + 12 <= f.size and f.leer(off, 4) == b'RIFF':
            raise ValueError('AVI OpenDML (mas de 1 GB): no soportado en modo virtual')
        if hdrl is None or movi_pos is None or idx is None:
            raise ValueError('al AVI le falta cabecera, datos o indice')
        return hdrl, movi_pos, idx[0], idx[1]

    @staticmethod
    def _cabeceras_video(hdrl):
        avih, video, i = None, None, 0
        while i + 8 <= len(hdrl):
            cid, tam = hdrl[i:i + 4], _u32(hdrl, i + 4)
            datos = hdrl[i + 8:i + 8 + tam]
            if cid == b'avih':
                avih = datos
            elif cid == b'LIST' and datos[:4] == b'strl':
                strh = strf = None
                j = 4
                while j + 8 <= len(datos):
                    c2, t2 = datos[j:j + 4], _u32(datos, j + 4)
                    if c2 == b'strh':
                        strh = datos[j + 8:j + 8 + t2]
                    elif c2 == b'strf':
                        strf = datos[j + 8:j + 8 + t2]
                    j += 8 + t2 + (t2 & 1)
                if strh and strh[:4] == b'auds':
                    raise YaTraeSonido('el AVI ya trae sonido (micro)')
                if strh and strh[:4] == b'vids' and video is None:
                    video = (strh, strf)
            i += 8 + tam + (tam & 1)
        if not avih or not video or not video[1]:
            raise ValueError('cabecera de video incompleta')
        return avih, video[0][:56].ljust(56, b'\0'), video[1]

    @staticmethod
    def _wav(f):
        cab = f.leer(0, 12)
        if cab[:4] != b'RIFF' or cab[8:12] != b'WAVE':
            raise ValueError('el sonido no es WAV')
        off, fmt = 12, None
        while off + 8 <= f.size:
            h = f.leer(off, 8)
            cid, tam = h[:4], _u32(h, 4)
            if cid == b'fmt ':
                fmt = f.leer(off + 8, tam)
            elif cid == b'data':
                if fmt is None:
                    raise ValueError('WAV sin formato')
                # si la grabacion se corto, el tamano puede ser falso: se limita al real
                return fmt, off + 8, min(tam, f.size - off - 8) if tam else f.size - off - 8
            off += 8 + tam + (tam & 1)
        raise ValueError('WAV sin datos')

    def leer(self, off, n):
        n = max(0, min(n, self.size - off))
        partes = []
        while n > 0:
            i = bisect.bisect_right(self.inicios, off) - 1
            largo, fuente, pos = self.tramos[i]
            dentro = off - self.inicios[i]
            k = min(n, largo - dentro)
            if fuente == 'b':
                partes.append(pos[dentro:dentro + k])
            else:
                partes.append((self.video if fuente == 'v' else self.audio).leer(pos + dentro, k))
            off += k
            n -= k
        return b''.join(partes)

    @property
    def fallos(self):
        return self.video.fallos + self.audio.fallos

    def cerrar(self):
        self.video.cerrar()
        self.audio.cerrar()


class _Manejador(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    servidor = None

    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self._servir(False)

    def do_GET(self):
        self._servir(True)

    def _servir(self, cuerpo):
        f = self.servidor.flujos.get(self.path.strip('/').split('/')[0])
        if f is None:
            self.send_error(404)
            return
        size, ini, fin, parcial = f.size, 0, f.size - 1, False
        m = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        if m and (m.group(1) or m.group(2)):
            parcial = True
            if m.group(1):
                ini = int(m.group(1))
                fin = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:                                   # bytes=-N: los ultimos N
                ini = max(0, size - int(m.group(2)))
            if ini >= size:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
        self.send_response(206 if parcial else 200)
        self.send_header('Content-Type', 'audio/wav' if f.nombre.lower().endswith('.wav') else 'video/x-msvideo')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(fin - ini + 1))
        if parcial:
            self.send_header('Content-Range', f'bytes {ini}-{fin}/{size}')
        self.end_headers()
        if not cuerpo:
            return
        try:
            pos = ini
            while pos <= fin:
                b = f.leer(pos, min(BLOQUE_RED, fin - pos + 1))
                if not b:
                    break
                self.wfile.write(b)
                pos += len(b)
        except (ConnectionError, OSError, ValueError):
            pass                                    # VLC corto la conexion (salto): normal


class _HTTPSilencioso(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


class ServidorFlujos:
    """Servidor local (solo 127.0.0.1) que entrega los flujos del camrec a VLC
    y a ffmpeg a trozos, con soporte de saltos (Range)."""

    def __init__(self):
        self.flujos = {}
        manejador = type('Manejador', (_Manejador,), {'servidor': self})
        self.httpd = _HTTPSilencioso(('127.0.0.1', 0), manejador)
        self.puerto = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def registrar(self, flujo):
        clave = uuid.uuid4().hex
        self.flujos[clave] = flujo
        ext = os.path.splitext(flujo.nombre)[1] or '.bin'
        return clave, f'http://127.0.0.1:{self.puerto}/{clave}/flujo{ext}'

    def quitar(self, claves):
        for c in claves:
            f = self.flujos.pop(c, None)
            if f:
                f.cerrar()

    def cerrar(self):
        self.quitar(list(self.flujos))
        self.httpd.shutdown()
        self.httpd.server_close()


class REDcania:
    def __init__(self, root, iniciales):
        self.root = root
        self.q = queue.Queue()
        self.vlc = vlc.Instance('--quiet', '--no-osd')  # sin textos de VLC encima del video
        self.player = self.vlc.media_player_new()
        self.player.video_set_mouse_input(False)
        self.player.video_set_key_input(False)
        # el sonido del camrec va en su propio reproductor, sincronizado con el video
        # (como "esclavo" de VLC los saltos se rompen)
        self.player_audio = self.vlc.media_player_new()
        self.con_audio = False
        self.sync_espera = 0.0
        self.servidor = ServidorFlujos()
        self.claves, self.exp_claves = [], []

        self.lista, self.actual = [], -1
        self.token = 0                # cambia al abrir otro archivo: cancela la extraccion
        self.fuente = None            # archivo reproducible (cache o el original)
        self.audios = []              # audio aparte del camrec (SysAudio.wav)
        self.largo_conocido = 0       # duracion en ms (VLC la pierde al detenerse)
        self.exp_src = set()
        self.original = None
        self.pistas, self.pista = [], tk.IntVar(value=0)
        self.cache_actual = []
        self.arrastrando = False
        self.restante = False
        self.repetir = tk.BooleanVar(value=False)
        self.velocidad = tk.DoubleVar(value=1.0)
        self.volumen = 100
        self.silencio = False
        self.fin_manejado = False
        self.completa = False
        self.exp_proc = None
        self.ver_lista = False
        self.largo_audio = 0
        self.flujos_actuales = []
        self.idioma_sub = tk.StringVar(value='auto')
        self.traducir_sub = tk.BooleanVar(value=False)
        self.sub_proc = None          # whisper en marcha
        self.sub_token = 0
        self.srt_actual = None

        os.makedirs(CACHE, exist_ok=True)
        limpiar_huerfanos()
        self._limpiar_cache(todo=True)
        self._iconos()
        self._construir()
        self.player.audio_set_volume(self.volumen)
        self.root.after(200, self._tick)
        if iniciales:
            self.root.after(300, lambda: self._abrir_rutas(iniciales))

    # ------------------------------------------------------------------ UI
    def _iconos(self):
        fams = set(tkfont.families(self.root))
        self.fuente_ic = next((f for f in ('Segoe Fluent Icons', 'Segoe MDL2 Assets') if f in fams), None)
        mdl = {'play': '\uE768', 'pausa': '\uE769', 'stop': '\uE71A', 'prev': '\uE892',
               'next': '\uE893', 'full': '\uE740', 'lista': '\uE8FD', 'loop': '\uE8EE',
               'vol': '\uE767', 'mute': '\uE74F', 'foto': '\uE722'}
        txt = {'play': '\u25B6', 'pausa': '\u275A\u275A', 'stop': '\u25A0', 'prev': '|\u25C0\u25C0',
               'next': '\u25B6\u25B6|', 'full': '[ ]', 'lista': '\u2630', 'loop': '\u27F2',
               'vol': 'Vol', 'mute': 'Mudo', 'foto': 'Foto'}
        self.ic = mdl if self.fuente_ic else txt
        self._logo_base, self._logo_tk, self._logo_tam = None, None, None
        carpeta = RECURSOS
        try:
            from PIL import Image, ImageDraw, ImageTk
            self._logo_base = Image.open(os.path.join(carpeta, 'logo.png')).convert('RGBA')
        except Exception:
            pass
        self._con_nombre = False
        try:   # logo con "REDcania" escrito: sustituye al texto dibujado
            self._logo_base = Image.open(os.path.join(carpeta, 'logo_nombre.png')).convert('RGBA')
            self._con_nombre = True
        except Exception:
            pass
        try:
            ico = os.path.join(carpeta, 'REDcania.ico')
            png = os.path.join(carpeta, 'icono.png')
            if not WINDOWS and os.path.exists(png):      # Linux/Mac no usan .ico
                self._icono = ImageTk.PhotoImage(Image.open(png))
                self.root.iconphoto(True, self._icono)
            elif os.path.exists(ico):
                self.root.iconbitmap(default=ico)   # icono nitido en barra de tareas y Alt+Tab
            else:
                im = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)
                d.ellipse((2, 2, 62, 62), fill=ROJO)
                d.polygon([(25, 18), (25, 46), (48, 32)], fill='white')
                self._icono = ImageTk.PhotoImage(im)
                self.root.iconphoto(True, self._icono)
        except Exception:
            pass

    def _boton(self, padre, clave, cmd, grande=False, tip=None):
        f = (self.fuente_ic, 18 if grande else 12) if self.fuente_ic else ('Segoe UI', 12 if grande else 9)
        b = tk.Button(padre, text=self.ic[clave], command=cmd, font=f, relief='flat', bd=0,
                      bg=GRIS_FONDO, activebackground='#dadada', padx=8 if grande else 6, pady=2,
                      cursor='hand2', takefocus=0)
        if tip:
            b.bind('<Enter>', lambda e: self._estado(tip, temporal=True))
            b.bind('<Leave>', lambda e: self._estado(''))
        return b

    def _construir(self):
        r = self.root
        r.title(APP)
        r.geometry('1000x640')
        r.minsize(520, 360)
        r.configure(bg=GRIS_FONDO)

        # --- menus (como VLC)
        self.menu = tk.Menu(r)
        m = tk.Menu(self.menu, tearoff=0)
        m.add_command(label='Abrir archivo...', accelerator='Ctrl+O', command=self.abrir_archivo)
        m.add_command(label='Abrir carpeta...', accelerator='Ctrl+F', command=self.abrir_carpeta)
        m.add_separator()
        m.add_command(label='Convertir / Guardar...', accelerator='Ctrl+R', command=self.convertir)
        m.add_separator()
        m.add_command(label='Salir', accelerator='Ctrl+Q', command=self.salir)
        self.menu.add_cascade(label='Medio', menu=m)

        m = tk.Menu(self.menu, tearoff=0)
        m.add_command(label='Reproducir / Pausa', accelerator='Espacio', command=self.play_pausa)
        m.add_command(label='Detener', accelerator='S', command=self.detener)
        m.add_command(label='Anterior', accelerator='P', command=self.anterior)
        m.add_command(label='Siguiente', accelerator='N', command=self.siguiente)
        m.add_separator()
        m.add_command(label='Retroceder 10 s', accelerator='Izquierda', command=lambda: self.saltar(-10000))
        m.add_command(label='Adelantar 10 s', accelerator='Derecha', command=lambda: self.saltar(10000))
        m.add_command(label='Ir a un momento...', accelerator='Ctrl+T', command=self.ir_a)
        vel = tk.Menu(m, tearoff=0)
        for v in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 4.0):
            vel.add_radiobutton(label=f'{v:g}x', variable=self.velocidad, value=v,
                                command=lambda v=v: self.set_velocidad(v))
        m.add_cascade(label='Velocidad', menu=vel)
        m.add_checkbutton(label='Repetir', variable=self.repetir, accelerator='L',
                          command=self._pintar_loop)
        self.menu.add_cascade(label='Reproduccion', menu=m)

        m = tk.Menu(self.menu, tearoff=0)
        m.add_command(label='Subir volumen', accelerator='Arriba', command=lambda: self.set_volumen(self.volumen + 5))
        m.add_command(label='Bajar volumen', accelerator='Abajo', command=lambda: self.set_volumen(self.volumen - 5))
        m.add_command(label='Silenciar', accelerator='M', command=self.mutear)
        self.menu.add_cascade(label='Audio', menu=m)

        m = tk.Menu(self.menu, tearoff=0)
        m.add_command(label='Pantalla completa', accelerator='F', command=self.pantalla_completa)
        m.add_command(label='Tomar captura', accelerator='Shift+S', command=self.captura)
        self.menu_pistas = tk.Menu(m, tearoff=0)
        m.add_cascade(label='Pista del camrec', menu=self.menu_pistas)
        sub = tk.Menu(m, tearoff=0)
        sub.add_command(label='Generar con Whisper (recomendado)', command=lambda: self.generar_subtitulos('small'))
        sub.add_command(label='Generar con Whisper (rapido, menos preciso)', command=lambda: self.generar_subtitulos('base'))
        idioma = tk.Menu(sub, tearoff=0)
        for etiqueta, codigo in (('Automatico', 'auto'), ('Espanol', 'es'), ('Ingles', 'en'),
                                 ('Portugues', 'pt'), ('Frances', 'fr')):
            idioma.add_radiobutton(label=etiqueta, variable=self.idioma_sub, value=codigo)
        sub.add_cascade(label='Idioma del audio', menu=idioma)
        sub.add_checkbutton(label='Traducir al ingles', variable=self.traducir_sub)
        sub.add_separator()
        sub.add_command(label='Cargar archivo .srt...', command=self.cargar_srt)
        sub.add_command(label='Quitar subtitulos', command=self.quitar_subtitulos)
        sub.add_command(label='Cancelar la generacion', command=self.cancelar_subtitulos)
        sub.add_command(label='Abrir carpeta de subtitulos', command=lambda: abrir_carpeta(CARPETA_SUBS))
        m.add_cascade(label='Subtitulos', menu=sub)
        self.menu.add_cascade(label='Video', menu=m)

        m = tk.Menu(self.menu, tearoff=0)
        m.add_command(label='Lista de reproduccion', accelerator='Ctrl+L', command=self.alternar_lista)
        self.menu.add_cascade(label='Ver', menu=m)

        m = tk.Menu(self.menu, tearoff=0)
        m.add_command(label='Abrir carpeta de cache', command=lambda: abrir_carpeta(CACHE))
        m.add_command(label='Acerca de', accelerator='Shift+F1', command=self.acerca)
        self.menu.add_cascade(label='Ayuda', menu=m)
        r.config(menu=self.menu)

        # --- estado (abajo del todo)
        self.barra_estado = tk.Frame(r, bg=GRIS_FONDO, highlightthickness=1, highlightbackground=GRIS_BORDE)
        self.barra_estado.pack(side='bottom', fill='x')
        self.lbl_estado = tk.Label(self.barra_estado, text='', bg=GRIS_FONDO, anchor='w', font=('Segoe UI', 9))
        self.lbl_estado.pack(side='left', fill='x', expand=True, padx=6)
        self.lbl_vel = tk.Label(self.barra_estado, text='1.00x', bg=GRIS_FONDO, font=('Segoe UI', 9), cursor='hand2')
        self.lbl_vel.pack(side='right', padx=6)
        self.lbl_vel.bind('<Button-1>', lambda e: self.set_velocidad(1.0))
        self.btn_cancelar = tk.Button(self.barra_estado, text='Cancelar', relief='groove', font=('Segoe UI', 8),
                                      command=self.cancelar_exportacion)
        self.prog = ttk.Progressbar(self.barra_estado, length=160, mode='determinate')
        self.prog.bind('<Button-1>', lambda e: self._ventana_render())   # reabrir si se oculto

        # --- controles
        self.controles = tk.Frame(r, bg=GRIS_FONDO)
        self.controles.pack(side='bottom', fill='x')

        fila1 = tk.Frame(self.controles, bg=GRIS_FONDO)
        fila1.pack(fill='x', padx=6, pady=(4, 0))
        self.lbl_tiempo = tk.Label(fila1, text='--:--', bg=GRIS_FONDO, font=('Segoe UI', 9), width=7)
        self.lbl_tiempo.pack(side='left')
        self.lbl_total = tk.Label(fila1, text='--:--', bg=GRIS_FONDO, font=('Segoe UI', 9), width=8, cursor='hand2')
        self.lbl_total.pack(side='right')
        self.lbl_total.bind('<Button-1>', lambda e: setattr(self, 'restante', not self.restante))
        self.barra = tk.Canvas(fila1, height=18, bg=GRIS_FONDO, highlightthickness=0, cursor='hand2')
        self.barra.pack(side='left', fill='x', expand=True, padx=4)
        self.barra.bind('<Configure>', lambda e: self._pintar_barra())
        self.barra.bind('<ButtonPress-1>', self._barra_click)
        self.barra.bind('<B1-Motion>', self._barra_mover)
        self.barra.bind('<ButtonRelease-1>', self._barra_soltar)
        self.pos_barra = 0.0

        fila2 = tk.Frame(self.controles, bg=GRIS_FONDO)
        fila2.pack(fill='x', padx=4, pady=(0, 4))
        self.btn_play = self._boton(fila2, 'play', self.play_pausa, grande=True, tip='Reproducir / Pausa')
        self.btn_play.pack(side='left')
        tk.Frame(fila2, width=10, bg=GRIS_FONDO).pack(side='left')
        self._boton(fila2, 'prev', self.anterior, tip='Anterior').pack(side='left')
        self._boton(fila2, 'stop', self.detener, tip='Detener').pack(side='left')
        self._boton(fila2, 'next', self.siguiente, tip='Siguiente').pack(side='left')
        tk.Frame(fila2, width=10, bg=GRIS_FONDO).pack(side='left')
        self._boton(fila2, 'full', self.pantalla_completa, tip='Pantalla completa').pack(side='left')
        self._boton(fila2, 'lista', self.alternar_lista, tip='Lista de reproduccion').pack(side='left')
        self.btn_loop = self._boton(fila2, 'loop', self._toggle_loop, tip='Repetir')
        self.btn_loop.pack(side='left')
        self._boton(fila2, 'foto', self.captura, tip='Tomar captura').pack(side='left')

        self.lbl_vol = tk.Label(fila2, text='100%', bg=GRIS_FONDO, font=('Segoe UI', 8), width=5)
        self.lbl_vol.pack(side='right')
        self.cuna = tk.Canvas(fila2, width=90, height=22, bg=GRIS_FONDO, highlightthickness=0, cursor='hand2')
        self.cuna.pack(side='right', padx=(2, 0))
        self.cuna.bind('<ButtonPress-1>', self._cuna_click)
        self.cuna.bind('<B1-Motion>', self._cuna_click)
        self.btn_mute = self._boton(fila2, 'vol', self.mutear, tip='Silenciar')
        self.btn_mute.pack(side='right')

        # --- cuerpo: video + lista
        self.cuerpo = tk.Frame(r, bg='black')
        self.cuerpo.pack(side='top', fill='both', expand=True)
        self.panel_lista = tk.Frame(self.cuerpo, bg='white', width=280)
        self.panel_lista.pack_propagate(False)      # si no, se encoge y corta los nombres
        tk.Label(self.panel_lista, text='Lista de reproduccion', bg='white', anchor='w',
                 font=('Segoe UI', 9, 'bold')).pack(fill='x', padx=6, pady=4)
        self.lb = tk.Listbox(self.panel_lista, activestyle='none', bd=0, highlightthickness=0,
                             selectbackground=ROJO, font=('Segoe UI', 9))
        barra = tk.Scrollbar(self.panel_lista, orient='vertical', command=self.lb.yview)
        self.lb.configure(yscrollcommand=barra.set)
        barra.pack(side='right', fill='y')       # antes que la lista, para que no la tape
        self.lb.pack(side='left', fill='both', expand=True)
        self.lb.bind('<Double-Button-1>', lambda e: self.cargar(self.lb.curselection()[0]) if self.lb.curselection() else None)
        self.lb.bind('<Motion>', self._lista_raton)
        self.lb.bind('<Leave>', lambda e: self._lista_raton(None))

        self.video = tk.Frame(self.cuerpo, bg='black')
        self.video.pack(side='left', fill='both', expand=True)
        self.portada = tk.Canvas(self.video, bg='black', highlightthickness=0)
        self.portada.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.portada.bind('<Configure>', lambda e: self._pintar_portada())
        self.texto_portada = 'Medio > Abrir archivo (Ctrl+O) para ver un .camrec'
        self.ambito = tk.Canvas(self.video, bg='black', highlightthickness=0)   # solo para musica
        self.ambito_ocupado, self.ambito_pcm, self.ambito_fuente, self.ambito_proc = False, None, None, None

        for w in (self.video, self.portada, self.ambito):
            w.bind('<Double-Button-1>', lambda e: self.pantalla_completa())
            w.bind('<Button-1>', lambda e: self.root.focus_set())
        r.update_idletasks()
        if WINDOWS:
            self.player.set_hwnd(self.video.winfo_id())
        elif MAC:
            self.player.set_nsobject(self.video.winfo_id())
        else:
            self.player.set_xwindow(self.video.winfo_id())

        # --- teclado y raton (atajos de VLC)
        k = r.bind
        k('<space>', lambda e: self.play_pausa())
        k('<s>', lambda e: self.detener())
        k('<S>', lambda e: self.captura())
        k('<f>', lambda e: self.pantalla_completa())
        k('<F11>', lambda e: self.pantalla_completa())
        k('<Escape>', lambda e: self.pantalla_completa(False))
        k('<Left>', lambda e: self.saltar(-10000))
        k('<Right>', lambda e: self.saltar(10000))
        k('<Shift-Left>', lambda e: self.saltar(-3000))
        k('<Shift-Right>', lambda e: self.saltar(3000))
        k('<Control-Left>', lambda e: self.saltar(-60000))
        k('<Control-Right>', lambda e: self.saltar(60000))
        k('<Up>', lambda e: self.set_volumen(self.volumen + 5))
        k('<Down>', lambda e: self.set_volumen(self.volumen - 5))
        k('<Control-Up>', lambda e: self.set_volumen(self.volumen + 5))
        k('<Control-Down>', lambda e: self.set_volumen(self.volumen - 5))
        k('<m>', lambda e: self.mutear())
        k('<n>', lambda e: self.siguiente())
        k('<p>', lambda e: self.anterior())
        k('<l>', lambda e: self._toggle_loop())
        k('<bracketright>', lambda e: self.set_velocidad(self.velocidad.get() * 1.25))
        k('<bracketleft>', lambda e: self.set_velocidad(self.velocidad.get() / 1.25))
        k('<equal>', lambda e: self.set_velocidad(1.0))
        k('<Control-o>', lambda e: self.abrir_archivo())
        k('<Control-f>', lambda e: self.abrir_carpeta())
        k('<Control-r>', lambda e: self.convertir())
        k('<Control-l>', lambda e: self.alternar_lista())
        k('<Control-t>', lambda e: self.ir_a())
        k('<Control-q>', lambda e: self.salir())
        k('<Shift-F1>', lambda e: self.acerca())
        k('<MouseWheel>', self._rueda)
        r.protocol('WM_DELETE_WINDOW', self.salir)
        self._activar_arrastre()

        self._pintar_barra()
        self._pintar_cuna()

    def _activar_arrastre(self):
        """Soltar archivos o carpetas sobre la ventana los anade a la lista."""
        if DND_FILES is None:
            return
        for w in (self.root, self.video, self.portada, self.ambito, self.lb, self.panel_lista,
                  self.controles, self.barra_estado):
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind('<<DropEnter>>', self._arrastre_entra)
                w.dnd_bind('<<DropLeave>>', lambda e: (self._estado(''), e.action)[1])
                w.dnd_bind('<<Drop>>', self._soltar)
            except Exception:
                pass

    def _arrastre_entra(self, e):
        self._estado('Suelta para añadir a la lista de reproduccion', temporal=True)
        return e.action

    def _soltar(self, e):
        rutas = list(self.root.tk.splitlist(e.data))
        self._estado('')
        # fuera del evento de arrastre, para no bloquear al Explorador
        self.root.after(10, lambda: self._abrir_rutas(rutas, agregar=True))
        return e.action

    def _pintar_portada(self):
        c = self.portada
        c.delete('all')
        w, h = c.winfo_width(), c.winfo_height()
        cx, cy, rad = w // 2, h // 2 - 30, min(70, max(20, h // 6))
        if self._logo_base is not None and self._con_nombre:
            from PIL import Image, ImageTk
            alto = max(40, min(int(rad * 3.2), h - 90))
            ancho = int(self._logo_base.width * alto / self._logo_base.height)
            if ancho > w - 40:
                ancho = max(40, w - 40)
                alto = int(self._logo_base.height * ancho / self._logo_base.width)
            if self._logo_tam != (ancho, alto):
                self._logo_tk = ImageTk.PhotoImage(self._logo_base.resize((ancho, alto), Image.LANCZOS))
                self._logo_tam = (ancho, alto)
            c.create_image(cx, h // 2 - 25, image=self._logo_tk)
            c.create_text(cx, h // 2 - 25 + alto // 2 + 28, text=self.texto_portada, fill='#bbbbbb',
                          font=('Segoe UI', 10))
            return
        if self._logo_base is not None:
            from PIL import Image, ImageTk
            alto = max(30, min(int(rad * 2.4), h - 140))
            ancho = int(self._logo_base.width * alto / self._logo_base.height)
            if self._logo_tam != (ancho, alto):     # solo se reescala si cambia el tamano
                self._logo_tk = ImageTk.PhotoImage(self._logo_base.resize((ancho, alto), Image.LANCZOS))
                self._logo_tam = (ancho, alto)
            c.create_image(cx, cy + rad - alto // 2, image=self._logo_tk)
        else:
            c.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, fill=ROJO, outline=ROJO_OSC, width=3)
            t = rad * 0.45
            c.create_polygon(cx - t * 0.8, cy - t, cx - t * 0.8, cy + t, cx + t * 1.1, cy, fill='white', outline='')
        c.create_text(cx, cy + rad + 30, text='RED', fill=ROJO, font=('Segoe UI', 26, 'bold'), anchor='e')
        c.create_text(cx, cy + rad + 30, text='cania', fill='white', font=('Segoe UI', 26), anchor='w')
        c.create_text(cx, cy + rad + 68, text=self.texto_portada, fill='#bbbbbb', font=('Segoe UI', 10))

    def _portada(self, texto=None, visible=True):
        if texto is not None:
            self.texto_portada = texto
        if visible:
            self.portada.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._pintar_portada()
        else:
            self.portada.place_forget()

    def _pintar_barra(self):
        c = self.barra
        c.delete('all')
        w = c.winfo_width()
        y = 9
        c.create_rectangle(0, y - 2, w, y + 2, fill='#bdbdbd', outline='')
        x = max(0, min(w, self.pos_barra * w))
        c.create_rectangle(0, y - 2, x, y + 2, fill=ROJO, outline='')
        if self.fuente:
            c.create_oval(x - 6, y - 6, x + 6, y + 6, fill='white', outline=ROJO, width=2)

    def _pintar_cuna(self):
        c = self.cuna
        c.delete('all')
        w, h = 90, 22
        c.create_polygon(0, h - 3, w, h - 3, w, 2, fill='#cfcfcf', outline='')
        f = 0 if self.silencio else self.volumen / 125
        x = w * f
        c.create_polygon(0, h - 3, x, h - 3, x, h - 3 - (h - 5) * f, fill=ROJO, outline='')
        x100 = w * 100 / 125
        c.create_line(x100, 0, x100, h, fill='#888888')
        self.lbl_vol.config(text='Mudo' if self.silencio else f'{self.volumen}%')
        self.btn_mute.config(text=self.ic['mute' if self.silencio else 'vol'])

    def _pintar_loop(self):
        self.btn_loop.config(fg=ROJO if self.repetir.get() else 'black')

    def _estado(self, texto, temporal=False):
        if temporal:
            self._estado_previo = self.lbl_estado.cget('text') if not hasattr(self, '_tmp') else self._estado_previo
            self._tmp = True
        elif hasattr(self, '_tmp'):
            del self._tmp
            texto = texto or self._estado_previo
        self.lbl_estado.config(text=texto)

    # ------------------------------------------------------------ barra/volumen
    def _barra_click(self, e):
        if not self.fuente:
            return
        self.arrastrando = True
        self._barra_mover(e)

    def _barra_mover(self, e):
        if not self.arrastrando:
            return
        w = max(1, self.barra.winfo_width())
        self.pos_barra = max(0.0, min(1.0, e.x / w))
        self._pintar_barra()
        self.lbl_tiempo.config(text=fmt(self.pos_barra * max(0, self.player.get_length())))

    def _barra_soltar(self, e):
        if not self.arrastrando:
            return
        self.arrastrando = False
        largo = self.player.get_length() or self.largo_conocido
        destino = int(self.pos_barra * largo)
        if largo > 0 and destino >= largo - 300:
            destino = largo - 300
        if self.player.get_state() in (vlc.State.Ended, vlc.State.Stopped, vlc.State.Error):
            self._reiniciar_y_saltar(destino)
        else:
            self._set_time(destino)

    # ------------------------------------------- video + sonido sincronizados
    def _reproductores(self):
        return [self.player] + ([self.player_audio] if self.con_audio else [])

    def _set_time(self, ms):
        ms = max(0, int(ms))
        self.player.set_time(ms)
        if self.con_audio:
            a = self.player_audio
            if a.get_state() in (vlc.State.Ended, vlc.State.Stopped, vlc.State.Error):
                a.stop()
                a.play()
                self._cuando_reproduzca(a, lambda: a.set_time(ms))
            else:
                a.set_time(ms)
        self.sync_espera = time.time() + 1.0       # dar tiempo al salto antes de corregir

    def _cuando_reproduzca(self, p, accion, intentos=0):
        if p.get_state() == vlc.State.Playing or intentos > 60:
            accion()
        else:
            self.root.after(50, self._cuando_reproduzca, p, accion, intentos + 1)

    def _reiniciar_y_saltar(self, ms):
        """VLC no salta desde 'terminado': se reinicia y se salta cuando ya reproduce."""
        self.fin_manejado = False
        for p in self._reproductores():
            p.stop()
            p.play()
        self._portada(visible=False)
        self._cuando_reproduzca(self.player, lambda: self._set_time(ms))

    def _sincronizar(self):
        """Mantiene el sonido pegado al video (se llama 5 veces por segundo)."""
        if not self.con_audio or time.time() < self.sync_espera:
            return
        v, a = self.player, self.player_audio
        vs, as_ = v.get_state(), a.get_state()
        if vs == vlc.State.Playing:
            vt = v.get_time()
            if as_ == vlc.State.Paused:
                a.set_pause(0)
                self.sync_espera = time.time() + 0.5
            elif as_ in (vlc.State.Ended, vlc.State.Stopped):
                if vt < (a.get_length() or self.largo_audio) - 500:
                    a.stop()
                    a.play()
                    self._cuando_reproduzca(a, lambda: a.set_time(v.get_time()))
                    self.sync_espera = time.time() + 1.0
            elif as_ == vlc.State.Playing and vt > 0 and abs(a.get_time() - vt) > 300:
                a.set_time(vt)
                self.sync_espera = time.time() + 1.0
        elif vs in (vlc.State.Paused, vlc.State.Opening, vlc.State.Buffering) and as_ == vlc.State.Playing:
            a.set_pause(1)                          # video en pausa o cargando: el sonido espera
        elif vs in (vlc.State.Ended, vlc.State.Stopped) and as_ in (vlc.State.Playing, vlc.State.Paused):
            a.stop()

    def _cuna_click(self, e):
        self.silencio = False
        for p in (self.player, self.player_audio):
            p.audio_set_mute(False)
        self.set_volumen(round(max(0, min(1, e.x / 90)) * 125))

    def set_volumen(self, v):
        self.volumen = int(max(0, min(125, v)))
        for p in (self.player, self.player_audio):
            p.audio_set_volume(self.volumen)
        self._pintar_cuna()

    def mutear(self):
        self.silencio = not self.silencio
        for p in (self.player, self.player_audio):
            p.audio_set_mute(self.silencio)
        self._pintar_cuna()

    def set_velocidad(self, v):
        v = max(0.25, min(4.0, round(v, 2)))
        self.velocidad.set(v)
        for p in (self.player, self.player_audio):
            p.set_rate(v)
        self.lbl_vel.config(text=f'{v:.2f}x')

    def _toggle_loop(self):
        self.repetir.set(not self.repetir.get())
        self._pintar_loop()

    # ----------------------------------------------------------------- lista
    def _rueda(self, e):
        """Rueda del raton: cambia el volumen, menos encima de la lista (ahi solo la desplaza)."""
        w, panel = str(e.widget), str(self.panel_lista)
        if w == panel or w.startswith(panel + '.'):   # con el punto: el video es '...!frame2'
            return
        self.set_volumen(self.volumen + (5 if e.delta > 0 else -5))

    def alternar_lista(self, mostrar=None):
        self.ver_lista = (not self.ver_lista) if mostrar is None else mostrar
        if self.ver_lista and not self.completa:
            self.panel_lista.pack(side='right', fill='y', before=self.video)
        else:
            self.panel_lista.pack_forget()

    def _nombre_corto(self, nombre, ancho=235):
        """Recorta por el medio con '…' para que quepa en la lista (se ven inicio y final)."""
        f = tkfont.Font(family='Segoe UI', size=9)
        if f.measure(nombre) <= ancho:
            return nombre
        base, ext = os.path.splitext(nombre)
        n = len(base)
        while n > 4:
            n -= 1
            corto = base[:n - n // 3] + '\u2026' + base[len(base) - n // 3:] + ext
            if f.measure(corto) <= ancho:
                break
        return corto

    def _lista_raton(self, e):
        fila = self.lb.nearest(e.y) if e and self.lista else -1
        if fila >= 0:
            caja = self.lb.bbox(fila)
            if not caja or e.y > caja[1] + caja[3]:      # debajo de la ultima fila
                fila = -1
        if fila != getattr(self, '_fila_raton', -1):
            self._fila_raton = fila
            self._estado(os.path.basename(self.lista[fila]) if fila >= 0 else '', temporal=fila >= 0)

    def _refrescar_lista(self):
        self.lb.delete(0, 'end')
        for i, p in enumerate(self.lista):
            marca = '\u25B6 ' if i == self.actual else '   '
            self.lb.insert('end', marca + self._nombre_corto(os.path.basename(p)))
        if 0 <= self.actual < len(self.lista):
            self.lb.see(self.actual)

    def abrir_archivo(self):
        rutas = filedialog.askopenfilenames(title='Abrir grabacion', filetypes=TIPOS)
        if rutas:
            self._abrir_rutas(list(rutas))

    def abrir_carpeta(self):
        d = filedialog.askdirectory(title='Abrir carpeta con .camrec')
        if d:
            self._abrir_rutas([d])

    def _abrir_rutas(self, rutas, agregar=False):
        archivos = []
        for r in map(os.path.normpath, rutas):    # el dialogo y el arrastre dan "/"
            if os.path.isdir(r):
                for raiz, _, fs in os.walk(r):
                    archivos += sorted(os.path.join(raiz, f) for f in fs if f.lower().endswith(EXT_LISTA))
            elif os.path.isfile(r):
                archivos.append(r)
        if not archivos:
            messagebox.showinfo(APP, 'No encontre grabaciones (.camrec, .trec), videos ni audio.')
            return
        if agregar and self.lista:
            ya = {os.path.normcase(os.path.abspath(p)) for p in self.lista}
            nuevos = [p for p in archivos if os.path.normcase(os.path.abspath(p)) not in ya]
            self.lista += nuevos
            self._refrescar_lista()
            self.alternar_lista(True)
            repetidos = len(archivos) - len(nuevos)
            self._estado(f'Añadidos a la lista: {len(nuevos)}' +
                         (f'  ({repetidos} ya estaban)' if repetidos else ''))
            return
        self.lista = archivos
        self._refrescar_lista()
        if len(archivos) > 1:
            self.alternar_lista(True)
        self.cargar(0)

    def anterior(self):
        if self.player.get_time() > 3000 or self.actual <= 0:
            if self.fuente:
                self._set_time(0)
        else:
            self.cargar(self.actual - 1)

    def siguiente(self):
        if self.actual + 1 < len(self.lista):
            self.cargar(self.actual + 1)

    # --------------------------------------------------------------- carga
    def cargar(self, i, pista=None):
        if not (0 <= i < len(self.lista)):
            return
        self.token += 1
        self.player.stop()
        self.player_audio.stop()
        self.con_audio = False
        self._limpiar_cache()
        self._soltar_flujos()
        self.actual, self.fuente, self.fin_manejado = i, None, False
        self.largo_conocido, self.largo_audio, self.audios = 0, 0, []
        ruta = self.original = self.lista[i]
        self._refrescar_lista()
        self.pos_barra = 0
        self._pintar_barra()
        self.lbl_tiempo.config(text='--:--')
        self.lbl_total.config(text='--:--')
        self.root.title(f'{os.path.basename(ruta)} - {APP}')
        self.menu_pistas.delete(0, 'end')

        try:
            t = tipo(ruta)
        except OSError as e:
            self._portada('No se pudo leer el archivo (posible sector danado).')
            self._error_carga(f'Error al leer el archivo: {e}')
            return

        if t not in ('zip', 'ole'):
            self._reproducir(ruta)
            return

        if t == 'ole':
            if olefile is None:
                self._portada('Falta la libreria olefile.')
                messagebox.showerror(APP, 'Para este camrec hace falta olefile:\n\n  pip install olefile')
                return
            self._portada('Abriendo el camrec...')
            threading.Thread(target=self._preparar_ole, args=(ruta, pista, self.token), daemon=True).start()
            return

        # (nombre, tamano) de cada flujo de video y de audio dentro del camrec
        try:
            if t == 'zip':
                with zipfile.ZipFile(ruta) as z:
                    flujos = [(x.filename, x.file_size) for x in z.infolist() if not x.is_dir()]
            else:
                if olefile is None:
                    self._portada('Falta la libreria olefile.')
                    messagebox.showerror(APP, 'Para este camrec hace falta olefile:\n\n  pip install olefile')
                    return
                o = olefile.OleFileIO(ruta)
                try:
                    flujos = [('/'.join(e), o.get_size('/'.join(e))) for e in o.listdir()]
                finally:
                    o.close()
        except Exception as e:
            self._error_carga(f'El archivo esta danado por dentro: {type(e).__name__}: {e}')
            return

        videos = sorted([f for f in flujos if f[0].lower().endswith(EXT_VIDEO)], key=lambda f: -f[1])
        audios = [f for f in flujos if f[0].lower().endswith(EXT_AUDIO)]
        audios.sort(key=lambda f: (not os.path.basename(f[0]).lower().startswith('sys'), -f[1]))
        if not videos and not audios:
            self._error_carga('El archivo no tiene pistas de video ni de audio dentro.')
            return

        self.pistas = videos
        self.pista.set(0 if pista is None or pista >= len(videos) else pista)
        for n, (nombre, tam) in enumerate(videos):
            self.menu_pistas.add_radiobutton(label=f'{nombre}  ({gb(tam)})', variable=self.pista, value=n,
                                             command=lambda n=n: self.cargar(self.actual, n))
        elegidos = ([videos[self.pista.get()]] if videos else []) + audios

        total = sum(tam for _, tam in elegidos)
        libre = shutil.disk_usage(CACHE).free
        # se extrae y luego se reempaqueta en .mkv: un rato hace falta el doble
        if libre < 2 * total + 256 * 1024**2:
            self._portada('No hay espacio en C: para abrir este camrec.')
            messagebox.showerror(APP, f'Para abrir este camrec hacen falta {gb(2 * total)} libres en C:,\n'
                                      f'y solo hay {gb(libre)}.\n\nLibera espacio y vuelve a intentarlo.')
            return

        items = []
        for nombre, tam in elegidos:
            destino = os.path.join(CACHE, f'{self.token}_{os.path.basename(nombre)}')
            self.cache_actual.append(destino)
            items.append((nombre, tam, destino))
        self._portada('Leyendo el camrec... 0%')
        threading.Thread(target=self._extraer, args=(ruta, t, items, total, self.token),
                         daemon=True).start()

    def _preparar_ole(self, ruta, pista, token):
        """En segundo plano: mira que hay dentro y mapea los flujos (no copia nada)."""
        try:
            o = olefile.OleFileIO(ruta)
            try:
                flujos = [('/'.join(e), o.get_size('/'.join(e))) for e in o.listdir()]
                videos = sorted([f for f in flujos if f[0].lower().endswith(EXT_VIDEO)], key=lambda f: -f[1])
                audios = [f for f in flujos if f[0].lower().endswith(EXT_AUDIO)]
                audios.sort(key=lambda f: (not os.path.basename(f[0]).lower().startswith('sys'), -f[1]))
                n = 0 if pista is None or pista >= len(videos) else pista
                fv = FlujoOLE(ruta, o, videos[n][0]) if videos else None
                fa = FlujoOLE(ruta, o, audios[0][0]) if audios else None
            finally:
                o.close()
            virtual, motivo = None, None
            if fv and fa:
                try:
                    virtual = AVIVirtual(fv, fa)    # video + sonido en un solo AVI
                except YaTraeSonido:
                    fa.cerrar()                     # la voz ya va en el video: basta con el
                    fa = None
                except Exception as e:
                    motivo = str(e)                 # se reproduciran por separado
            if virtual:
                fv, fa = virtual, None
            self.q.put(('ole_listo', token, videos, n, fv, fa, None))
            if motivo:
                self.q.put(('aviso_sync', token, motivo))
        except Exception as e:
            self.q.put(('ole_listo', token, [], 0, None, None, f'{type(e).__name__}: {e}'))

    def _ole_listo(self, token, videos, n, fv, fa, error):
        if token != self.token:
            for f in (fv, fa):
                if f:
                    f.cerrar()
            return
        if error:
            self._error_carga(f'El camrec esta danado por dentro: {error}')
            return
        if not fv and not fa:
            self._error_carga('El archivo no tiene pistas de video ni de audio dentro.')
            return
        self.pistas = videos
        self.pista.set(n)
        for k, (nombre, tam) in enumerate(videos):
            self.menu_pistas.add_radiobutton(label=f'{nombre}  ({gb(tam)})', variable=self.pista, value=k,
                                             command=lambda k=k: self.cargar(self.actual, k))
        url_v = url_a = None
        if fv:
            clave, url_v = self.servidor.registrar(fv)
            self.claves.append(clave)
        if fa:
            clave, url_a = self.servidor.registrar(fa)
            self.claves.append(clave)
        self.flujos_actuales = [f for f in (fv, fa) if f]
        principal, audio = (url_v, url_a) if url_v else (url_a, None)
        self._reproducir(principal, audios=[audio] if audio else [], es_url=True,
                         aviso=f'Reproduciendo {os.path.basename(self.original)}')

    def _soltar_flujos(self):
        """Deja de servir los flujos del camrec anterior (salvo si se estan convirtiendo)."""
        en_uso = set(self.exp_claves) | set(getattr(self, 'sub_claves', []))
        libres = [c for c in self.claves if c not in en_uso]
        self.servidor.quitar(libres)
        self.claves = []                            # los de la conversion siguen en exp_claves
        self.flujos_actuales = []

    def _trozos_zip(self, z, nombre, err):
        with z.open(nombre) as src:
            # Comprobamos el CRC nosotros: si zipfile lo hace, en un archivo danado
            # tira a la basura todo lo leido. Asi se conserva y solo se avisa.
            esperado, src._expected_crc = src._expected_crc, None
            crc = 0
            while True:
                b = src.read(1 << 20)
                if not b:
                    break
                crc = zlib.crc32(b, crc)
                yield b
            if esperado is not None and crc != esperado:
                err.append('datos corruptos (CRC no coincide)')

    def _trozos_ole(self, o, nombre, err):
        """Lee un flujo grande siguiendo su cadena de sectores, en bloques de hasta 1 MB,
        sin cargarlo entero en memoria. Si un bloque no se puede leer (sector danado),
        lo rellena con ceros y sigue, para salvar el resto del video."""
        e = o.direntries[o._find(nombre)]
        if e.size < o.minisectorcutoff:
            with o.openstream(nombre) as f:
                yield f.read()
            return
        ss, quedan, sect = o.sectorsize, e.size, e.isectStart
        fallos = 0
        while quedan > 0 and sect < 0xFFFFFFFA:
            inicio, n = sect, 1
            sect = o.fat[sect]
            while sect == inicio + n and n * ss < (1 << 20) and n * ss < quedan:
                n += 1
                sect = o.fat[sect]
            largo = min(n * ss, quedan)
            try:
                o.fp.seek((inicio + 1) * ss)
                b = o.fp.read(largo)
                if len(b) < largo:
                    raise OSError('fin de archivo inesperado')
            except OSError:
                fallos += 1
                b = bytes(largo)
            quedan -= largo
            yield b
        if fallos:
            err.append(f'{fallos} bloque(s) ilegibles rellenados con negro/silencio')
        if quedan > 0:
            err.append(f'faltan {gb(quedan)}: la cadena de sectores esta rota')

    def _extraer(self, ruta, t, items, total, token):
        hecho, ultimo, errores, salidas = 0, -1, [], []
        try:
            cont = zipfile.ZipFile(ruta) if t == 'zip' else olefile.OleFileIO(ruta)
        except Exception as e:
            self.q.put(('extraido', token, [], [f'{type(e).__name__}: {e}'], 0))
            return
        try:
            for nombre, tam, destino in items:
                err = []
                trozos = (self._trozos_zip if t == 'zip' else self._trozos_ole)(cont, nombre, err)
                try:
                    with open(destino, 'wb') as out:
                        for b in trozos:
                            if token != self.token:
                                return
                            out.write(b)
                            hecho += len(b)
                            pct = hecho * 100 // max(1, total)
                            if pct != ultimo:
                                ultimo = pct
                                self.q.put(('leyendo', token, pct, hecho, total))
                except Exception as e:
                    err.append(f'{type(e).__name__}: {e}')
                if err:
                    errores.append(f'{os.path.basename(nombre)}: ' + '; '.join(err))
                if os.path.exists(destino) and os.path.getsize(destino) > 0:
                    salidas.append(destino)
        finally:
            cont.close()
        self.q.put(('extraido', token, salidas, errores, hecho))

    def _reempaquetar(self, video, audios, aviso, token):
        """Une video y sonido en un .mkv sin recomprimir (segundos). VLC salta mal
        dentro de los AVI de Camtasia y con el audio aparte; en MKV salta bien."""
        mkv = os.path.splitext(video)[0] + '.mkv'
        self.cache_actual.append(mkv)
        cmd = [ffmpeg_exe(), '-hide_banner', '-nostdin', '-loglevel', 'error', '-y', '-i', video]
        for a in audios[:1]:
            cmd += ['-i', a]
        cmd += ['-map', '0:v:0'] + (['-map', '1:a:0'] if audios else ['-map', '0:a?']) + ['-c', 'copy', mkv]
        try:
            ok = subprocess.run(cmd, capture_output=True, creationflags=SIN_VENTANA).returncode == 0
        except Exception:
            ok = False
        if not ok or not os.path.exists(mkv) or os.path.getsize(mkv) == 0:
            try:
                os.remove(mkv)
            except OSError:
                pass
            mkv = None
        self.q.put(('reempaquetado', token, mkv, video, audios, aviso))

    def _media(self, fuente, es_url):
        if es_url:
            m = self.vlc.media_new_location(fuente)
            m.add_option(f':network-caching={SEG_BUFFER * 1000}')   # lo que VLC guarda en RAM
        else:
            m = self.vlc.media_new_path(os.path.normpath(fuente))  # VLC no admite "/" en Windows
            if fuente.lower().endswith(EXT_AUDIO):
                m.add_option(':no-video')
        return m

    def _reproducir(self, fuente, aviso=None, audios=(), es_url=False):
        self.fuente, self.audios = fuente, list(audios)
        self.reprodujo, self.t_inicio, self.fallo_avisado = False, time.time(), False
        self.player.set_media(self._media(fuente, es_url))
        self.con_audio = bool(self.audios)
        if self.con_audio:
            self.player_audio.set_media(self._media(self.audios[0], es_url))
        for p in self._reproductores():
            p.set_rate(self.velocidad.get())
            p.play()
        self.sync_espera = time.time() + 1.5
        self._portada(visible=False)
        self._estado(aviso or f'Reproduciendo {os.path.basename(self.original)}')
        self.srt_actual = None
        self._srt_guardado()

    # -------------------------------------------------------- log de error
    def _error_carga(self, motivo):
        """No se pudo cargar self.original: guarda un log con los detalles y lo muestra."""
        ruta = self.original
        self._portada('No se pudo reproducir este archivo.')
        self._estado(f'No se pudo cargar {os.path.basename(ruta)}')
        L = [f'{APP} {VERSION} - log de error', time.strftime('Fecha:   %Y-%m-%d %H:%M:%S'),
             f'Sistema: {sys.platform} | VLC {vlc.libvlc_get_version().decode(errors="replace")}',
             f'Archivo: {ruta}', f'Motivo:  {motivo}']
        try:
            with open(ruta, 'rb') as f:
                inicio = f.read(16)
            L.append(f'Tamano:  {os.path.getsize(ruta)} bytes')
            L.append(f'Inicio:  {inicio.hex(" ")}')
        except OSError as e:
            L.append(f'No se pudo leer el archivo: {e}')
        ff = ffmpeg_exe()
        if ff:
            try:
                r = subprocess.run([ff, '-hide_banner', '-nostdin', '-v', 'info', '-t', '3', '-i', ruta,
                                    '-f', 'null', '-'], capture_output=True, text=True, errors='replace',
                                   timeout=25, creationflags=SIN_VENTANA)
                L += ['', '--- analisis de FFmpeg ---', r.stderr.strip()[-4000:]]
            except Exception as e:
                L += ['', f'FFmpeg no pudo analizarlo: {e}']
        texto = '\n'.join(L) + '\n'
        carpeta = os.path.join(carpeta_datos(), 'logs')
        destino = os.path.join(carpeta, time.strftime('error_%Y%m%d_%H%M%S.log'))
        try:
            os.makedirs(carpeta, exist_ok=True)
            with open(destino, 'w', encoding='utf-8') as f:
                f.write(texto)
        except OSError:
            destino = None
        self._ventana_log(texto, carpeta if destino else None)

    def _ventana_log(self, texto, carpeta):
        v = getattr(self, 'ventana_log', None)
        if v is not None and v.winfo_exists():
            v.destroy()
        v = self.ventana_log = tk.Toplevel(self.root)
        v.title(f'{APP} - no se pudo cargar')
        v.geometry('640x380')
        v.transient(self.root)
        abajo = tk.Frame(v)
        abajo.pack(side='bottom', fill='x', padx=8, pady=8)
        def copiar():
            self.root.clipboard_clear()
            self.root.clipboard_append(texto)
        tk.Button(abajo, text='Cerrar', width=10, command=v.destroy).pack(side='right')
        tk.Button(abajo, text='Copiar log', width=12, command=copiar).pack(side='right', padx=6)
        if carpeta:
            tk.Button(abajo, text='Abrir carpeta de logs', command=lambda: abrir_carpeta(carpeta)).pack(side='left')
        barra = tk.Scrollbar(v)
        barra.pack(side='right', fill='y')
        t = tk.Text(v, wrap='word', font=('Consolas', 9), yscrollcommand=barra.set, bd=0, padx=8, pady=6)
        t.pack(fill='both', expand=True)
        barra.config(command=t.yview)
        t.insert('1.0', texto)
        t.config(state='disabled')

    # ------------------------------------------------------------ controles
    def play_pausa(self):
        if not self.fuente:
            if not self.lista:
                self.abrir_archivo()
            return
        st = self.player.get_state()
        if st in (vlc.State.Ended, vlc.State.Stopped):
            self._reiniciar_y_saltar(0)
        else:
            pausar = 1 if st == vlc.State.Playing else 0
            for p in self._reproductores():
                p.set_pause(pausar)
            self.sync_espera = time.time() + 0.5

    def detener(self):
        if self.fuente:
            for p in self._reproductores():
                p.stop()
            self.pos_barra = 0
            self._pintar_barra()
            self.lbl_tiempo.config(text='--:--')
            self._portada('Detenido. Pulsa Espacio para volver a reproducir.')

    def saltar(self, ms):
        if self.fuente and self.player.get_length() > 0:
            t = max(0, min(self.player.get_length() - 500, self.player.get_time() + ms))
            self._set_time(t)

    def ir_a(self):
        if not self.fuente:
            return
        s = simpledialog.askstring(APP, 'Ir al momento (mm:ss o h:mm:ss):', parent=self.root)
        if not s:
            return
        try:
            partes = [int(p) for p in s.strip().split(':')]
            seg = 0
            for p in partes:
                seg = seg * 60 + p
            self._set_time(seg * 1000)
        except ValueError:
            messagebox.showerror(APP, 'Formato no valido. Ejemplo: 12:30')

    def pantalla_completa(self, activar=None):
        self.completa = (not self.completa) if activar is None else activar
        r = self.root
        if self.completa:
            self.controles.pack_forget()
            self.barra_estado.pack_forget()
            self.panel_lista.pack_forget()
            r.config(menu='')
            r.attributes('-fullscreen', True)
        else:
            r.attributes('-fullscreen', False)
            r.config(menu=self.menu)
            self.barra_estado.pack(side='bottom', fill='x', before=self.cuerpo)
            self.controles.pack(side='bottom', fill='x', before=self.cuerpo)
            self.alternar_lista(self.ver_lista)

    def captura(self):
        if not self.fuente:
            return
        carpeta = os.path.join(os.path.expanduser('~'), 'Pictures', APP)
        os.makedirs(carpeta, exist_ok=True)
        if self.player.video_take_snapshot(0, carpeta, 0, 0) == 0:
            self._estado(f'Captura guardada en {carpeta}')
        else:
            self._estado('No se pudo tomar la captura.')

    # --------------------------------------------------------- subtitulos
    def _poner_srt(self, ruta):
        """Muestra un .srt sobre el video que se esta reproduciendo."""
        if not (self.fuente and os.path.exists(ruta)):
            return False
        ok = self.player.add_slave(vlc.MediaSlaveType.subtitle, pathlib.Path(ruta).as_uri(), True) == 0
        if ok:
            self.srt_actual = ruta
        return ok

    def _srt_guardado(self):
        """Al abrir un video, si ya se le generaron subtitulos, se cargan solos."""
        if self.original and os.path.exists(ruta_srt(self.original)):
            self.root.after(800, lambda: self._poner_srt(ruta_srt(self.original)))

    def cargar_srt(self):
        if not self.fuente:
            messagebox.showinfo(APP, 'Abre un video primero.')
            return
        p = filedialog.askopenfilename(title='Cargar subtitulos', filetypes=[('Subtitulos', '*.srt *.vtt *.ass'),
                                                                             ('Todos', '*.*')])
        if p and self._poner_srt(p):
            self._estado(f'Subtitulos: {os.path.basename(p)}')

    def quitar_subtitulos(self):
        self.player.video_set_spu(-1)
        self.srt_actual = None
        self._estado('Subtitulos ocultos (Video > Subtitulos para volver a cargarlos).')

    def generar_subtitulos(self, modelo):
        if self.sub_proc is not None:
            messagebox.showinfo(APP, 'Ya se estan generando subtitulos.')
            return
        if not self.fuente:
            messagebox.showinfo(APP, 'Abre un video y espera a que se reproduzca.')
            return
        d = carpeta_whisper()
        ff = ffmpeg_exe()
        if not d or not ff:
            como = ('vuelve a ejecutar el instalador de REDcania y marca "Subtitulos con IA (Whisper)".'
                    if WINDOWS else 'descarga el paquete "REDcania-whisper" de la web de REDcania y '
                    'descomprimelo en ' + carpeta_datos())
            messagebox.showinfo(APP, 'Los subtitulos con IA (Whisper) no estan instalados.\n\n'
                                     'Son opcionales: ' + como + '\n\n'
                                     'Mientras tanto puedes cargar un .srt propio con '
                                     'Video > Subtitulos > Cargar archivo .srt...')
            return
        m = os.path.join(d, f'ggml-{modelo}-q5_1.bin')
        if not os.path.exists(m):
            messagebox.showerror(APP, f'Falta el modelo de Whisper:\n{m}')
            return
        if self.exp_proc:
            if not messagebox.askyesno(APP, 'Hay una conversion en curso. Generar subtitulos a la vez '
                                            'ira mas lento. Seguir?'):
                return
        # el sonido: el del propio video, o el WAV aparte si van separados
        audio = self.audios[0] if self.audios else self.fuente
        self.sub_token += 1
        self.sub_proc = 'preparando'
        self.sub_claves = list(self.claves)       # que no se dejen de servir mientras tanto
        dur = self.player.get_length() or self.largo_conocido
        threading.Thread(target=self._hilo_subtitulos,
                         args=(ff, d, m, audio, self.original, dur, self.idioma_sub.get(),
                               self.traducir_sub.get(), self.sub_token), daemon=True).start()
        self._estado('Subtitulos: preparando el audio...')

    def _hilo_subtitulos(self, ff, d, modelo, audio, original, dur_ms, idioma, traducir, token):
        wav = os.path.join(CACHE, f'whisper_{token}.wav')
        salida = os.path.join(CACHE, f'whisper_{token}')
        try:
            # 1) audio a 16 kHz mono (lo que pide Whisper)
            r = subprocess.run([ff, '-hide_banner', '-nostdin', '-loglevel', 'error', '-y', '-i', audio,
                                '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', wav],
                               capture_output=True, text=True, creationflags=SIN_VENTANA)
            if token != self.sub_token:
                return
            if r.returncode != 0 or not os.path.exists(wav):
                self.q.put(('sub_fin', token, None, 'no se pudo sacar el audio: ' + (r.stderr.strip()[-300:] or '?')))
                return
            # 2) whisper
            hilos = str(max(1, (os.cpu_count() or 4)))
            cmd = [os.path.join(d, 'whisper-cli' + EXE), '-m', modelo, '-f', wav, '-l', idioma,
                   '-t', hilos, '-osrt', '-of', salida, '-pp', '-ml', '60', '-sow',
                   '-mc', '0']        # sin contexto previo: evita que repita frases en bucle
            if traducir:
                cmd.append('-tr')
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding='utf-8', errors='replace', cwd=d, creationflags=SIN_VENTANA)
            self.sub_proc = p
            ultimo = []
            for linea in p.stdout:
                if token != self.sub_token:
                    break
                mm = re.search(r'progress\s*=\s*(\d+)%', linea)
                if mm:
                    self.q.put(('sub_prog', token, int(mm.group(1))))
                elif linea.strip():
                    ultimo = (ultimo + [linea.strip()])[-6:]
            rc = p.wait()
            if token != self.sub_token:
                return
            srt = salida + '.srt'
            if rc != 0 or not os.path.exists(srt):
                self.q.put(('sub_fin', token, None, 'Whisper fallo: ' + ' / '.join(ultimo)[-300:]))
                return
            os.makedirs(CARPETA_SUBS, exist_ok=True)
            destino = ruta_srt(original)
            shutil.move(srt, destino)
            self.q.put(('sub_fin', token, destino, None))
        except Exception as e:
            self.q.put(('sub_fin', token, None, f'{type(e).__name__}: {e}'))
        finally:
            for f in (wav, salida + '.srt'):
                try:
                    os.remove(f)
                except OSError:
                    pass

    def cancelar_subtitulos(self):
        if self.sub_proc is None:
            return
        self.sub_token += 1
        if hasattr(self.sub_proc, 'terminate'):
            try:
                self.sub_proc.terminate()
            except Exception:
                pass
        self._fin_subtitulos_limpiar()
        self._estado('Generacion de subtitulos cancelada.')

    def _fin_subtitulos_limpiar(self):
        self.sub_proc = None
        viejas = [c for c in getattr(self, 'sub_claves', []) if c not in self.claves and c not in self.exp_claves]
        self.sub_claves = []
        self.servidor.quitar(viejas)

    def _sub_fin(self, token, srt, error):
        if token != self.sub_token:
            return
        self._fin_subtitulos_limpiar()
        if error:
            self._estado('No se pudieron generar los subtitulos.')
            messagebox.showerror(APP, 'No se pudieron generar los subtitulos.\n\n' + error)
            return
        with open(srt, encoding='utf-8', errors='replace') as f:
            lineas = sum(1 for l in f if '-->' in l)
        if lineas == 0:
            self._estado('Whisper no encontro voz en este video.')
            return
        if self.original and os.path.normcase(ruta_srt(self.original)) == os.path.normcase(srt):
            self._poner_srt(srt)
        self._estado(f'Subtitulos listos: {lineas} frases. Guardados en {srt}')

    # ---------------------------------------------------------- convertir
    def convertir(self):
        if self.exp_proc:
            messagebox.showinfo(APP, 'Ya hay una conversion en curso.')
            return
        if not self.fuente:
            messagebox.showinfo(APP, 'Abre un camrec y espera a que cargue antes de convertir.')
            return
        ff = ffmpeg_exe()
        if not ff:
            messagebox.showerror(APP, 'No encuentro ffmpeg para convertir.')
            return

        d = tk.Toplevel(self.root)
        d.title('Convertir')
        d.transient(self.root)
        d.resizable(False, False)
        d.grab_set()
        pad = {'padx': 10, 'pady': 4}
        base = os.path.splitext(os.path.basename(self.original))[0]
        carpeta = os.path.join(os.path.expanduser('~'), 'Videos')
        if not os.path.isdir(carpeta):
            carpeta = os.path.expanduser('~')

        tk.Label(d, text='Origen:', font=('Segoe UI', 9, 'bold')).grid(row=0, column=0, sticky='w', **pad)
        tk.Label(d, text=os.path.basename(self.original)).grid(row=0, column=1, columnspan=2, sticky='w', **pad)
        # se elige por extension; si dos perfiles la comparten, el segundo dice cual es
        formatos = {}
        for nombre, (ext, _) in PERFILES.items():
            formatos[f'{ext} (H.265)' if ext in formatos else ext] = nombre
        tk.Label(d, text='Convertir a:', font=('Segoe UI', 9, 'bold')).grid(row=1, column=0, sticky='w', **pad)
        formato = ttk.Combobox(d, values=list(formatos), state='readonly', width=14)
        formato.current(0)
        formato.grid(row=1, column=1, sticky='w', **pad)
        tk.Label(d, text='Calidad:', font=('Segoe UI', 9, 'bold')).grid(row=2, column=0, sticky='w', **pad)
        calidad = ttk.Combobox(d, values=CALIDADES, state='readonly', width=12)
        calidad.current(1)
        calidad.grid(row=2, column=1, sticky='w', **pad)
        tk.Label(d, text='Destino:', font=('Segoe UI', 9, 'bold')).grid(row=3, column=0, sticky='w', **pad)
        destino = tk.StringVar(value=os.path.join(carpeta, base + PERFILES[formatos[formato.get()]][0]))
        tk.Entry(d, textvariable=destino, width=44).grid(row=3, column=1, sticky='we', **pad)

        def ext_actual():
            return PERFILES[formatos[formato.get()]][0]

        def al_cambiar(_=None):
            destino.set(os.path.splitext(destino.get())[0] + ext_actual())

        def examinar():
            ext = ext_actual()
            p = filedialog.asksaveasfilename(parent=d, defaultextension=ext,
                                             initialdir=os.path.dirname(destino.get()),
                                             initialfile=os.path.basename(destino.get()),
                                             filetypes=[(ext.upper()[1:], '*' + ext)])
            if p:
                destino.set(p)

        formato.bind('<<ComboboxSelected>>', al_cambiar)
        tk.Button(d, text='Examinar...', command=examinar).grid(row=3, column=2, **pad)

        def iniciar():
            dst = destino.get().strip()
            if not dst:
                return
            if os.path.abspath(dst).lower() == os.path.abspath(self.original).lower():
                messagebox.showerror(APP, 'El destino es el mismo archivo de origen. Elige otro nombre.\n'
                                          'REDcania nunca modifica el original.', parent=d)
                return
            if unidad(dst) == unidad(self.original) and unidad(self.original) != unidad(CACHE):
                if not messagebox.askyesno(APP, 'Vas a guardar en el mismo disco del que se lee el camrec.\n'
                                                'Si ese disco esta danado, escribir en el puede empeorarlo.\n\n'
                                                'Guardar ahi de todos modos?', parent=d):
                    return
            if os.path.exists(dst) and not messagebox.askyesno(APP, 'El archivo ya existe. Reemplazarlo?', parent=d):
                return
            args = PERFILES[formatos[formato.get()]][1](calidad.get())
            d.destroy()
            self._exportar(ff, self.fuente, dst, args)

        bot = tk.Frame(d)
        bot.grid(row=4, column=0, columnspan=3, sticky='e', padx=10, pady=(8, 10))
        tk.Button(bot, text='Iniciar', width=10, command=iniciar, bg=ROJO, fg='white',
                  activebackground=ROJO_OSC, activeforeground='white').pack(side='left', padx=4)
        tk.Button(bot, text='Cancelar', width=10, command=d.destroy).pack(side='left')
        d.bind('<Return>', lambda e: iniciar())
        d.bind('<Escape>', lambda e: d.destroy())

    def _exportar(self, ff, src, dst, args):
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        log = tempfile.NamedTemporaryFile(prefix='ffmpeg_', suffix='.log', dir=CACHE, delete=False)
        entradas, mapas = ['-i', src], []
        audio = self.audios[0] if self.audios else None
        if audio:  # el camrec guarda el sonido aparte: se une al video al convertir
            entradas += ['-i', audio]
            if '-vn' not in args:
                mapas += ['-map', '0:v:0']
            if '-an' not in args:
                mapas += ['-map', '1:a:0']
        # musica a video: la imagen es el "Ambito" (la caratula del MP3 no sirve como video)
        es_musica = not audio and (src.lower().endswith(EXT_AUDIO) or self.player.video_get_track_count() == 0)
        if es_musica and '-vn' not in args:
            args, onda = list(args), 'showwaves=s=640x360:mode=p2p:rate=25:colors=0x99cc00,format=yuv420p'
            if '-vf' in args:                       # el filtro del perfil va detras del de la onda
                i = args.index('-vf')
                onda += ',' + args[i + 1]
                del args[i:i + 2]
            if dst.lower().endswith('.gif'):
                # 2 fps y sin palettegen: con un solo color no hace falta y agotaba la memoria
                # solo se dibujan 640 muestras cada medio segundo, en vez de 25 cuadros para tirar 23
                onda = ("aresample=12800,aformat=channel_layouts=mono,asetnsamples=n=640,"
                        "aselect='not(mod(n,10))',asetpts=N/SR/TB,"
                        "showwaves=s=640x360:mode=p2p:n=1:colors=0x99cc00,settb=1/2,setpts=N")
            mapas = ['-filter_complex', f'[0:a:0]{onda}[onda]', '-map', '[onda]']
            if dst.lower().endswith('.gif'):
                mapas += ['-r', '2']
            if '-an' not in args:
                mapas += ['-map', '0:a:0']
        # para .camrec, ffmpeg escribe un AVI temporal que luego se envuelve
        salida = dst + '.tmp.avi' if dst.lower().endswith('.camrec') else dst
        cmd = [ff, '-hide_banner', '-nostdin', '-y'] + entradas + mapas + args + \
              ['-shortest'] * bool(audio and '-vn' not in args and '-an' not in args) + \
              ['-progress', 'pipe:1', '-nostats', '-loglevel', 'error', salida]
        self.exp_foto = None
        if '-vn' not in args and self.player.video_get_track_count() > 0:
            self.exp_foto = os.path.join(CACHE, f'render_{uuid.uuid4().hex[:8]}.jpg')
            cmd += ['-map', '0:v:0', '-an', '-vf', 'fps=2,scale=480:270:force_original_aspect_ratio=decrease',
                    '-q:v', '5', '-update', '1', self.exp_foto]
        try:
            self.exp_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, text=True,
                                             creationflags=SIN_VENTANA)
        except Exception as e:
            log.close()
            messagebox.showerror(APP, f'No se pudo iniciar ffmpeg:\n{e}')
            return
        self.exp_dst = dst
        self.exp_src = {os.path.normcase(p) for p in [src] + self.audios}
        self.exp_claves = list(self.claves)        # que no se dejen de servir a mitad
        self.prog['value'] = 0
        self.btn_cancelar.pack(side='right', padx=4)
        self.prog.pack(side='right', padx=4)
        self._estado(f'Convirtiendo a {os.path.basename(dst)}... 0%')
        dur = max(1, self.player.get_length()) * 1000  # microsegundos
        threading.Thread(target=self._vigilar_ffmpeg, args=(self.exp_proc, dur, log), daemon=True).start()
        self._ventana_render()

    def _ambito_pedir(self, clave, fuente, segundos):
        """Lee en segundo plano el trozo de sonido y lo manda a dibujar."""
        if self.ambito_ocupado or not ffmpeg_exe():
            return
        self.ambito_ocupado = True
        def leer():
            try:
                m = muestras_ambito(fuente, segundos)
            except Exception:
                m = []
            self.q.put(('ambito', clave, m))
        threading.Thread(target=leer, daemon=True).start()

    def _ambito_tick(self, st):
        """Muestra u oculta el visualizador y arranca su animacion cuando suena musica."""
        es_musica = bool(self.fuente and self.reprodujo and st != vlc.State.Stopped and ffmpeg_exe() and (
            self.fuente.lower().endswith(EXT_AUDIO) or self.player.video_get_track_count() == 0))
        if not es_musica:
            self._ambito_cerrar()
            return
        if self.ambito_fuente != self.fuente:
            self._ambito_cerrar()
            self.ambito_fuente = self.fuente
            self.ambito.place(relx=0, rely=0, relwidth=1, relheight=1)
            # el sonido se decodifica una vez a un temporal; despues cada dibujo solo lee un trocito
            self.ambito_pcm = os.path.join(CACHE, f'ambito_{uuid.uuid4().hex[:8]}.pcm')
            self.ambito_proc = subprocess.Popen(
                [ffmpeg_exe(), '-v', 'error', '-nostdin', '-y', '-i', self.fuente, '-map', '0:a:0',
                 '-ac', '1', '-ar', '22050', '-f', 's16le', self.ambito_pcm],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA)
            self.ambito_reloj = (-1, 0)
            self._ambito_animar(self.ambito_pcm)

    def _ambito_animar(self, pcm):
        if pcm != self.ambito_pcm or getattr(self, 'cerrado', False):
            return
        t, ahora = self.player.get_time(), time.time()
        if t != self.ambito_reloj[0]:
            self.ambito_reloj = (t, ahora)
        if self.player.get_state() == vlc.State.Playing:
            # VLC actualiza la hora a saltos: entre uno y otro se calcula con el reloj
            t += min(0.5, ahora - self.ambito_reloj[1]) * 1000 * self.player.get_rate()
        try:
            import array
            with open(pcm, 'rb') as f:
                f.seek(max(0, int(t * 22.05)) * 2)
                datos = f.read(2200)
            m = array.array('h')
            m.frombytes(datos[:len(datos) // 2 * 2])
            dibujar_ambito(self.ambito, m, self.ambito.winfo_width(), self.ambito.winfo_height())
        except OSError:
            pass                                    # todavia no se ha creado
        self.root.after(10, self._ambito_animar, pcm)   # sin limite de fps: tan rapido como deje Tk

    def _ambito_cerrar(self):
        if not self.ambito_pcm:
            return
        if self.ambito_proc.poll() is None:
            self.ambito_proc.kill()
            self.ambito_proc.wait()
        try:
            os.remove(self.ambito_pcm)
        except OSError:
            pass
        self.ambito_pcm = self.ambito_fuente = None
        self.ambito.place_forget()

    def _ventana_render(self):
        """Ventana "renderizando video": foto a 2 fps, barra de progreso y boton Ocultar."""
        if not self.exp_proc:
            return
        v = getattr(self, 'win_render', None)
        if v is not None and v.winfo_exists():
            v.lift()
            return
        v = self.win_render = tk.Toplevel(self.root)
        v.title('Renderizando video')
        v.resizable(False, False)
        v.transient(self.root)
        cuerpo = ttk.Frame(v, padding=12)        # widgets ttk: fuente, colores y botones del sistema
        cuerpo.pack(fill='both', expand=True)
        ttk.Label(cuerpo, text=os.path.basename(self.exp_dst)).pack(anchor='w', pady=(0, 8))
        lienzo = tk.Canvas(cuerpo, width=480, height=270, bg='black', highlightthickness=0)
        lienzo.pack()
        lienzo.create_text(240, 135, fill='#bbbbbb', font='TkDefaultFont',
                           text='Preparando imagen...')
        self.render_barra = ttk.Progressbar(cuerpo, length=480, maximum=100, value=self.prog['value'])
        self.render_barra.pack(fill='x', pady=(10, 8))
        abajo = ttk.Frame(cuerpo)
        abajo.pack(fill='x')
        self.render_pct = ttk.Label(abajo, text=f"{int(self.prog['value'])}% completado")
        self.render_pct.pack(side='left')
        ttk.Button(abajo, text='Ocultar', command=v.destroy).pack(side='right')
        v.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - v.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - v.winfo_reqheight()) // 2
        v.geometry(f'+{max(0, x)}+{max(0, y)}')

        def foto():
            if not v.winfo_exists() or not self.exp_proc:
                return
            if not self.exp_foto:          # solo audio: el visualizador, donde va la conversion
                self._ambito_pedir(('render', lienzo), self.audios[0] if self.audios else self.fuente,
                                   self.prog['value'] / 100 * max(0, self.player.get_length()) / 1000)
            else:
                try:
                    from PIL import Image, ImageTk
                    with Image.open(self.exp_foto) as im:
                        lienzo.imagen = ImageTk.PhotoImage(im.convert('RGB'))
                    lienzo.delete('all')
                    lienzo.create_image(240, 135, image=lienzo.imagen)
                except Exception:
                    pass          # todavia no existe o se esta escribiendo: se prueba en 0,5 s
            v.after(500, foto)
        foto()

    def _cerrar_render(self):
        v = getattr(self, 'win_render', None)
        if v is not None and v.winfo_exists():
            v.destroy()
        if getattr(self, 'exp_foto', None):
            try:
                os.remove(self.exp_foto)
            except OSError:
                pass

    def _vigilar_ffmpeg(self, proc, dur_us, log):
        for linea in proc.stdout:
            m = re.match(r'out_time_(?:us|ms)=(\d+)', linea)
            if m:
                self.q.put(('exp_prog', min(100, int(m.group(1)) * 100 // dur_us)))
        rc = proc.wait()
        log.close()
        try:
            with open(log.name, encoding='utf-8', errors='replace') as f:
                err = f.read()[-1500:]
            os.remove(log.name)
        except Exception:
            err = ''
        dst = self.exp_dst
        if dst.lower().endswith('.camrec'):
            temporal = dst + '.tmp.avi'
            try:
                if rc == 0 and not getattr(self, 'exp_cancelado', False):
                    escribir_camrec(temporal, dst)
            except Exception as e:
                rc, err = 1, f'No se pudo crear el .camrec: {e}'
            finally:
                if os.path.exists(temporal):
                    os.remove(temporal)
        self.q.put(('exp_fin', rc, err))

    def cancelar_exportacion(self):
        if self.exp_proc:
            self.exp_cancelado = True
            self.exp_proc.terminate()

    def _fin_exportacion(self, rc, err):
        self.prog.pack_forget()
        self.btn_cancelar.pack_forget()
        self._cerrar_render()
        dst = self.exp_dst
        self.exp_proc = None
        viejas = [c for c in self.exp_claves if c not in self.claves and c not in getattr(self, 'sub_claves', [])]
        self.exp_claves = []
        self.servidor.quitar(viejas)               # flujos de un camrec que ya no esta abierto
        if getattr(self, 'exp_cancelado', False):
            self.exp_cancelado = False
            if not dst.lower().endswith('.camrec'):
                try:
                    os.remove(dst)
                except OSError:
                    pass
            self._estado('Conversion cancelada.')
        elif rc == 0:
            self._estado(f'Conversion terminada: {dst}')
            if messagebox.askyesno(APP, f'Listo:\n{dst}\n\nAbrir la carpeta?'):
                subprocess.Popen(['explorer', '/select,', os.path.normpath(dst)])
        else:
            self._estado('La conversion fallo.')
            messagebox.showerror(APP, 'La conversion fallo.\n\n' + (err.strip() or f'ffmpeg devolvio {rc}'))

    # ---------------------------------------------------------------- bucle
    def _tick(self):
        if getattr(self, 'cerrado', False):
            return
        try:
            while True:
                self._mensaje(self.q.get_nowait())
        except queue.Empty:
            pass

        if self.fuente:
            st = self.player.get_state()
            self.btn_play.config(text=self.ic['pausa' if st == vlc.State.Playing else 'play'])
            largo, t = self.player.get_length(), self.player.get_time()
            if t > 0 or largo > 0:
                self.reprodujo = True
            if not self.fallo_avisado:
                motivo = None
                if st == vlc.State.Error:
                    motivo = 'VLC dio un error al reproducir (codec no soportado o archivo danado).'
                elif st == vlc.State.Ended and not self.reprodujo:
                    motivo = 'VLC no encontro video ni audio que reproducir en el archivo.'
                elif not self.reprodujo and time.time() - self.t_inicio > 20:
                    motivo = 'Pasaron 20 segundos y VLC no consiguio empezar a reproducirlo.'
                if motivo:
                    self.fallo_avisado = self.fin_manejado = True
                    self.player.stop()
                    self.player_audio.stop()
                    self.fuente = None
                    self._error_carga(motivo)
                    self.root.after(200, self._tick)
                    return
            if largo > 0:
                self.largo_conocido = largo
            if self.con_audio and self.player_audio.get_length() > 0:
                self.largo_audio = self.player_audio.get_length()
            self._sincronizar()
            self._ambito_tick(st)
            if not self.arrastrando and largo > 0 and st not in (vlc.State.Stopped,):
                self.pos_barra = max(0.0, min(1.0, t / largo))
                self._pintar_barra()
                self.lbl_tiempo.config(text=fmt(t))
            if largo > 0:
                self.lbl_total.config(text=('-' + fmt(largo - t)) if self.restante else fmt(largo))
            if st == vlc.State.Ended and not self.fin_manejado:
                self.fin_manejado = True
                if self.repetir.get():
                    self.root.after(50, self.play_pausa)
                elif self.actual + 1 < len(self.lista):
                    self.root.after(50, self.siguiente)
                else:
                    self.pos_barra = 1
                    self._pintar_barra()
        else:
            self.btn_play.config(text=self.ic['play'])
            self._ambito_cerrar()
        self.root.after(200, self._tick)

    def _mensaje(self, msg):
        tipo_msg = msg[0]
        if tipo_msg == 'leyendo':
            _, token, pct, hecho, total = msg
            if token == self.token:
                self._portada(f'Leyendo el camrec... {pct}%   ({gb(hecho)} de {gb(total)})')
                self._estado(f'Leyendo {os.path.basename(self.original)}... {pct}%')
        elif tipo_msg == 'extraido':
            _, token, salidas, errores, hecho = msg
            if token != self.token:
                for s in salidas:
                    try:
                        os.remove(s)
                    except OSError:
                        pass
                return
            videos = [s for s in salidas if s.lower().endswith(EXT_VIDEO)]
            audios = [s for s in salidas if s.lower().endswith(EXT_AUDIO)]
            principal = videos[0] if videos else (audios.pop(0) if audios else None)
            error = ' | '.join(errores)
            aviso = f'Archivo danado: se reproduce lo que se pudo leer. {error}' if error else None
            if not principal:
                self._portada('No se pudo leer el video del camrec (zona danada del disco).')
                self._estado(f'Error al leer: {error}')
            elif videos and ffmpeg_exe():
                self._portada('Preparando el video...')
                threading.Thread(target=self._reempaquetar, args=(principal, audios, aviso, token),
                                 daemon=True).start()
            else:
                self._reproducir(principal, audios=audios, aviso=aviso)
        elif tipo_msg == 'reempaquetado':
            _, token, mkv, video, audios, aviso = msg
            if token != self.token:
                for s in [mkv, video] + audios:
                    try:
                        if s:
                            os.remove(s)
                    except OSError:
                        pass
                return
            if mkv:
                for s in [video] + audios:   # ya estan dentro del .mkv: liberar espacio en C:
                    try:
                        os.remove(s)
                    except OSError:
                        pass
                self._reproducir(mkv, aviso=aviso)
            else:                            # si ffmpeg no pudo, se reproduce como antes
                self._reproducir(video, audios=audios, aviso=aviso)
        elif tipo_msg == 'ole_listo':
            self._ole_listo(*msg[1:])
        elif tipo_msg == 'sub_prog':
            if msg[1] == self.sub_token:
                self._estado(f'Subtitulos con Whisper: {msg[2]}%  (puedes seguir viendo el video)')
        elif tipo_msg == 'sub_fin':
            self._sub_fin(*msg[1:])
        elif tipo_msg == 'aviso_sync':
            if msg[1] == self.token:
                self._estado(f'Video y sonido por separado (la sincronizacion puede variar): {msg[2]}')
        elif tipo_msg == 'ambito':
            (donde, ref), muestras = msg[1], msg[2]
            self.ambito_ocupado = False
            if donde == 'render' and ref.winfo_exists():
                dibujar_ambito(ref, muestras, 480, 270)
        elif tipo_msg == 'exp_prog':
            self.prog['value'] = msg[1]
            v = getattr(self, 'win_render', None)
            if v is not None and v.winfo_exists():
                self.render_barra['value'] = msg[1]
                self.render_pct.config(text=f'{msg[1]}% completado')
            self._estado(f'Convirtiendo a {os.path.basename(self.exp_dst)}... {msg[1]}%')
        elif tipo_msg == 'exp_fin':
            self._fin_exportacion(msg[1], msg[2])

    # ---------------------------------------------------------------- otros
    def _limpiar_cache(self, todo=False):
        archivos = [os.path.join(CACHE, f) for f in os.listdir(CACHE)] if todo else self.cache_actual
        for f in archivos:
            if self.exp_proc and os.path.normcase(f) in self.exp_src:
                continue  # se esta usando para convertir
            try:
                os.remove(f)
            except OSError:
                pass
        if not todo:
            self.cache_actual = [f for f in self.cache_actual if os.path.exists(f)]

    def acerca(self):
        messagebox.showinfo(APP, f'{APP} {VERSION}\n\nReproductor de grabaciones .camrec de Camtasia.\n'
                                 'Motor de reproduccion: VLC. Conversion: FFmpeg.\n\n'
                                 'Nunca modifica el archivo original.')

    def salir(self):
        self._ambito_cerrar()
        if self.exp_proc:
            if not messagebox.askyesno(APP, 'Hay una conversion en curso. Cancelarla y salir?'):
                return
            self.cancelar_exportacion()
            try:
                self.exp_proc.wait(timeout=5)
                os.remove(self.exp_dst)
            except Exception:
                pass
            self.exp_proc = None
        if self.sub_proc is not None:
            self.cancelar_subtitulos()
        self.token += 1
        self.cerrado = True
        for p in (self.player, self.player_audio):
            p.stop()
            p.release()
        try:
            self.servidor.cerrar()
        except Exception:
            pass
        self._limpiar_cache(todo=True)
        shutil.rmtree(CACHE, ignore_errors=True)
        self.root.destroy()


class Banner:
    """Presentacion: solo el logo, sin fondo, con un fundido. Un clic la salta."""

    DURACION, FUNDIDO = 1800, 300                # ms

    def __init__(self, root, al_terminar):
        self.root, self.al_terminar, self.hecho = root, al_terminar, False
        self._alfa = None
        try:
            from PIL import Image
            for nombre in ('logo_nombre.png', 'logo.png'):
                p = os.path.join(RECURSOS, nombre)
                if os.path.exists(p):
                    im = Image.open(p).convert('RGBA')
                    break
            im.thumbnail((500, 260), Image.LANCZOS)
            im = self._con_sombra(self._sin_filo(im))
        except Exception:                        # sin logo no hay presentacion
            root.after(0, al_terminar)
            return
        w = self.w = tk.Toplevel(root)
        w.overrideredirect(True)                 # sin bordes ni barra de titulo
        w.attributes('-topmost', True)
        x = (w.winfo_screenwidth() - im.width) // 2
        y = (w.winfo_screenheight() - im.height) // 2
        w.geometry(f'{im.width}x{im.height}+{x}+{y}')
        w.bind('<Button-1>', lambda e: self.cerrar())
        try:
            if WINDOWS:
                self._alfa = self._capas(w, im, x, y)
            else:
                self._simple(w, im)
        except Exception:
            self._simple(w, im)
        self.t0 = time.time()
        self._animar()

    @staticmethod
    def _sin_filo(im):
        """Quita el filo blanco que dejo el recorte del logo: come 1-2 px de borde, pero solo
        donde hay rojo cerca, para no adelgazar las letras blancas."""
        from PIL import Image, ImageChops, ImageFilter
        r, g, b, a = im.split()
        rojo = ImageChops.multiply(r.point(lambda v: 255 if v > 150 else 0),
                                   g.point(lambda v: 255 if v < 170 else 0))
        rojo = ImageChops.multiply(rojo, a.point(lambda v: 255 if v > 100 else 0))
        cerca = rojo.filter(ImageFilter.MaxFilter(9))
        recortado = a.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.6))
        im.putalpha(Image.composite(ImageChops.darker(a, recortado), a, cerca))
        return im

    @staticmethod
    def _con_sombra(im):
        """Pone detras del logo una sombra negra difuminada, para que se lea sobre fondos claros."""
        from PIL import Image, ImageChops, ImageFilter
        m = 40                                   # margen para que la sombra no se corte
        silueta = Image.new('L', (im.width + 2 * m, im.height + 2 * m), 0)
        silueta.paste(im.getchannel('A'), (m + 6, m + 8))          # desplazada abajo a la derecha
        silueta = silueta.filter(ImageFilter.GaussianBlur(11)).point(lambda v: min(255, int(v * 1.3)))
        borde = Image.new('L', silueta.size, 0)    # segunda sombra pegada al borde: realza las letras
        borde.paste(im.getchannel('A'), (m + 2, m + 2))
        borde = borde.filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(255, int(v * 1.5)))
        silueta = ImageChops.lighter(silueta, borde)
        lienzo = Image.new('RGBA', silueta.size, (0, 0, 0, 0))
        lienzo.putalpha(silueta)
        lienzo.alpha_composite(im, (m, m))
        return lienzo

    def _simple(self, w, im):
        """Mac: ventana transparente. Linux (Tk no puede): fondo oscuro del tamano del logo."""
        from PIL import ImageTk
        fondo = '#0b0b0b'
        if MAC:
            w.attributes('-transparent', True)
            fondo = 'systemTransparent'
            w.config(bg=fondo)
        self._img = ImageTk.PhotoImage(im)
        l = tk.Label(w, image=self._img, bg=fondo, bd=0)
        l.pack()
        l.bind('<Button-1>', lambda e: self.cerrar())

    def _capas(self, w, im, x, y):
        """Windows: ventana por capas con la transparencia de cada pixel del PNG."""
        import ctypes
        from ctypes import wintypes as wt
        from PIL import Image, ImageChops
        u, g = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
        H, P = wt.HANDLE, ctypes.c_void_p
        u.GetAncestor.restype, u.GetAncestor.argtypes = wt.HWND, [wt.HWND, wt.UINT]
        u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
        u.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, wt.LONG]
        u.GetDC.restype, u.GetDC.argtypes = H, [wt.HWND]
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = H, [H]
        g.CreateDIBSection.restype = H
        g.CreateDIBSection.argtypes = [H, P, wt.UINT, ctypes.POINTER(P), H, wt.DWORD]
        g.SelectObject.argtypes = [H, H]
        u.UpdateLayeredWindow.argtypes = [wt.HWND, H, P, P, H, P, wt.DWORD, P, wt.DWORD]

        w.update_idletasks()
        hwnd = u.GetAncestor(w.winfo_id(), 2)
        u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x80000)     # WS_EX_LAYERED

        class BMI(ctypes.Structure):
            _fields_ = [('tam', wt.DWORD), ('ancho', wt.LONG), ('alto', wt.LONG), ('planos', wt.WORD),
                        ('bits', wt.WORD), ('compresion', wt.DWORD), ('resto', wt.DWORD * 5)]

        bmi = BMI(40, im.width, -im.height, 1, 32, 0)
        pantalla = u.GetDC(None)
        dc, bits = g.CreateCompatibleDC(pantalla), P()
        mapa = g.CreateDIBSection(dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        g.SelectObject(dc, mapa)
        r, v, az, al = im.split()                  # Windows quiere BGRA con el color premultiplicado
        datos = Image.merge('RGBA', [ImageChops.multiply(c, al) for c in (az, v, r)] + [al]).tobytes()
        ctypes.memmove(bits, datos, len(datos))
        pos, dim, cero = wt.POINT(x, y), wt.SIZE(im.width, im.height), wt.POINT(0, 0)

        def alfa(a):
            mezcla = (ctypes.c_ubyte * 4)(0, 0, int(a * 255), 1)
            u.UpdateLayeredWindow(hwnd, pantalla, ctypes.byref(pos), ctypes.byref(dim), dc,
                                  ctypes.byref(cero), 0, mezcla, 2)
        alfa(0)
        return alfa

    def _animar(self):
        if self.hecho:
            return
        ms = (time.time() - self.t0) * 1000
        total = self.DURACION + 2 * self.FUNDIDO
        a = max(0.0, min(1.0, ms / self.FUNDIDO, (total - ms) / self.FUNDIDO))
        if self._alfa:
            self._alfa(a)
        else:
            try:
                self.w.attributes('-alpha', a)
            except tk.TclError:
                pass
        if ms >= total:
            self.cerrar()
        else:
            self.w.after(16, self._animar)

    def cerrar(self):
        if self.hecho:
            return
        self.hecho = True
        self.w.destroy()
        self.al_terminar()


def main():
    global DND_FILES
    try:
        root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()
    except Exception:                            # p. ej. Linux de 32 bits: tkinterdnd2 no trae su libreria
        DND_FILES = None
        if tk._default_root:                     # quedo a medias una ventana: si no se quita,
            tk._default_root.destroy()           # las imagenes se crean en ella y no en la buena
        root = tk.Tk()
    root.withdraw()                              # el reproductor espera a que acabe el banner
    app = REDcania(root, [])
    iniciales = sys.argv[1:]

    def mostrar():
        root.deiconify()
        root.lift()
        root.focus_force()
        if iniciales:
            root.after(200, lambda: app._abrir_rutas(iniciales))

    sonido = os.path.join(RECURSOS, 'start.wav')
    if os.path.exists(sonido):                   # con VLC: suena igual en Windows, Linux y Mac
        app.sonido_inicio = app.vlc.media_player_new()
        app.sonido_inicio.set_media(app.vlc.media_new_path(os.path.normpath(sonido)))
        app.sonido_inicio.play()
    Banner(root, mostrar)
    root.mainloop()


if __name__ == '__main__':
    main()
