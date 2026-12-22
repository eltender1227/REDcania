"""Imagen grande del instalador de Windows: el logo completo sobre rojo y blanco.
Uso: python herramientas/imagen_instalador.py"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, K = 330, 630, 4                       # se dibuja a 4x y se reduce para suavizar los bordes
ROJO, ROJO_OSC, BLANCO = (222, 18, 24), (150, 8, 14), (255, 255, 255)

logo = Image.open(os.path.join(RAIZ, 'logo_nombre.png')).convert('RGBA')
ancho = 310
logo = logo.resize((ancho * K, round(logo.height * ancho / logo.width) * K), Image.LANCZOS)
x, y = (W - ancho) // 2 * K, 218 * K
corte = y + logo.height + 42 * K            # la ola de abajo pasa por debajo de todo el logo


def ola(base, alto, fase):
    return [(i, base + alto * math.sin(i / (W * K) * math.pi * 1.6 + fase)) for i in range(0, W * K + 1, K)]


fondo = Image.new('RGB', (W * K, H * K), BLANCO)
d = ImageDraw.Draw(fondo)
d.polygon(ola(corte - 6 * K, 9 * K, 2.6) + [(W * K, H * K), (0, H * K)], fill=ROJO)
d.polygon(ola(corte + 120 * K, 22 * K, 0.4) + [(W * K, H * K), (0, H * K)], fill=ROJO_OSC)
d.polygon(ola(corte + 134 * K, 22 * K, 0.4) + [(W * K, H * K), (0, H * K)], fill=ROJO)
d.polygon([(0, 0), (W * K, 0)] + ola(92 * K, 24 * K, 3.4)[::-1], fill=ROJO)
d.polygon([(0, 0), (W * K, 0)] + ola(58 * K, 20 * K, 3.9)[::-1], fill=ROJO_OSC)

# "cania" es blanca: lleva detras una cinta roja inclinada
caja = logo.crop((round(logo.width * 0.66), round(logo.height * 0.78), logo.width, logo.height)).getbbox()
x0, y0 = x + round(logo.width * 0.66) + caja[0], y + round(logo.height * 0.78) + caja[1]
x1, y1 = x0 + caja[2] - caja[0], y0 + caja[3] - caja[1]
d.polygon([(x0 - 12 * K, y0 + 6 * K), (W * K, y0 - 9 * K), (W * K, y1 - 3 * K), (x0 - 18 * K, y1 + 8 * K)], fill=ROJO)

sombra = Image.new('L', fondo.size, 0)
sombra.paste(logo.getchannel('A'), (x + 3 * K, y + 4 * K))
sombra = sombra.filter(ImageFilter.GaussianBlur(4 * K)).point(lambda v: int(v * 0.55))
fondo.paste((40, 0, 0), (0, 0), sombra)
# borde blanco alrededor de "RED" para que no se funda con la cinta
rojas = logo.getchannel('A').copy()
r, g = logo.getchannel('R'), logo.getchannel('G')
rojo_puro = Image.eval(g, lambda v: 255 if v < 40 else 0)
rojas = Image.composite(rojas, Image.new('L', logo.size, 0), rojo_puro)
rojas = Image.composite(rojas, Image.new('L', logo.size, 0), Image.eval(r, lambda v: 255 if v > 220 else 0))
borde = Image.new('L', fondo.size, 0)
borde.paste(rojas, (x, y))
borde = borde.filter(ImageFilter.GaussianBlur(2 * K)).point(lambda v: min(255, v * 6))
fondo.paste(BLANCO, (0, 0), borde)
fondo.paste(logo, (x, y), logo)
try:
    letra = ImageFont.truetype('segoeuib.ttf', 25 * K)
except OSError:
    letra = ImageFont.truetype('DejaVuSans-Bold.ttf', 25 * K)
ImageDraw.Draw(fondo).text((W * K // 2, (H - 26) * K), 'ElTender1227', font=letra, fill=BLANCO, anchor='ms')
fondo.resize((W, H), Image.LANCZOS).save(os.path.join(RAIZ, 'instalador', 'imagen_grande.bmp'))
