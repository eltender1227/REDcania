"""Dibuja el logo original de REDcania desde cero (sin imagenes ajenas).

Una cinta de pelicula roja que ondula y se retuerce en 3D: el centro de la
cinta sigue una curva, y su ancho aparente cambia con el giro (coseno), asi
que se ve la cara delantera (roja viva) y, donde da la vuelta, la trasera
(roja oscura). Se dibuja a 4x y se reduce para que los bordes queden suaves.

Uso: python dibujar_logo.py CARPETA_SALIDA
Genera: logo.png (solo pelicula), logo_nombre.png (con RED cania),
        icono.png, REDcania.ico
"""
import math
import os
import sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 4                                   # supermuestreo
SALIDA = sys.argv[1] if len(sys.argv) > 1 else '.'
FUENTES = r'C:\Windows\Fonts'


def cinta(ancho_img, alto_img):
    W, H = ancho_img * S, alto_img * S
    capa = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)

    N = 1200                             # muestras a lo largo de la cinta
    medio = 0.10 * H                    # medio ancho de la cinta

    def centro(t):                       # onda que sube de izquierda a derecha
        x = (0.08 + 0.84 * t) * W
        y = (0.78 - 0.56 * t) * H - 0.16 * H * math.sin(2 * math.pi * t)
        return x, y

    def giro(t):                         # 1 = de frente, 0 = de canto, <0 = del reves
        a, b = 0.34, 0.66                # una sola vuelta completa en el centro
        if t <= a or t >= b:
            return 1.0
        return math.cos(2 * math.pi * (t - a) / (b - a))

    pts = []
    for i in range(N + 1):
        t = i / N
        x, y = centro(t)
        x2, y2 = centro(min(1, t + 1e-3)) if t < 1 else centro(t)
        x1, y1 = centro(max(0, t - 1e-3))
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L          # normal
        g = giro(t)
        w = medio * (0.18 + 0.82 * abs(g))   # nunca del todo de canto: siempre se ve algo
        pts.append((t, x, y, nx, ny, w, g))

    # orden de pintado: primero la cara trasera (queda "detras"), luego la delantera
    segmentos = []
    for i in range(N):
        t, x, y, nx, ny, w, g = pts[i]
        t2, x2, y2, nx2, ny2, w2, g2 = pts[i + 1]
        quad = [(x + nx * w, y + ny * w), (x2 + nx2 * w2, y2 + ny2 * w2),
                (x2 - nx2 * w2, y2 - ny2 * w2), (x - nx * w, y - ny * w)]
        segmentos.append((g >= 0, i, quad, g))
    segmentos.sort(key=lambda s: (s[0], s[1]))

    for frente, i, quad, g in segmentos:
        luz = 0.55 + 0.45 * abs(g)       # mas luz cuanto mas de frente
        if frente:
            col = (int(225 * luz + 20), int(38 * luz), int(46 * luz), 235)
        else:
            col = (int(140 * luz), int(16 * luz), int(24 * luz), 245)
        d.polygon(quad, fill=col)

    # zona clara de los fotogramas (centro de la cinta), bordes con agujeros
    for frente, i, quad, g in segmentos:
        t, x, y, nx, ny, w, _ = pts[i]
        t2, x2, y2, nx2, ny2, w2, _ = pts[i + 1]
        f = 0.62
        q = [(x + nx * w * f, y + ny * w * f), (x2 + nx2 * w2 * f, y2 + ny2 * w2 * f),
             (x2 - nx2 * w2 * f, y2 - ny2 * w2 * f), (x - nx * w * f, y - ny * w * f)]
        brillo = 0.5 + 0.5 * abs(g)
        if frente:
            d.polygon(q, fill=(255, int(150 + 70 * brillo), int(155 + 70 * brillo), int(110 + 90 * brillo)))
        else:
            d.polygon(q, fill=(int(150 * brillo + 40), int(30 * brillo), int(40 * brillo), 250))

    # separadores entre fotogramas y agujeros (solo en la cara delantera)
    paso_frame, paso_hueco = 38, 9
    for i in range(0, N, 1):
        t, x, y, nx, ny, w, g = pts[i]
        if abs(g) < 0.2:
            continue
        atras = g < 0
        if i % paso_frame == 0:
            a = (x + nx * w * 0.62, y + ny * w * 0.62)
            b = (x - nx * w * 0.62, y - ny * w * 0.62)
            d.line([a, b], fill=(120, 10, 18, 255) if atras else (200, 24, 34, 255), width=int(2.2 * S))
        if i % paso_hueco == 0:
            tx, ty = ny, -nx              # tangente
            for lado in (1, -1):
                cx, cy = x + nx * w * 0.81 * lado, y + ny * w * 0.81 * lado
                hw, hh = 0.075 * w, 2.3 * S
                poli = [(cx + nx * hw + tx * hh, cy + ny * hw + ty * hh),
                        (cx + nx * hw - tx * hh, cy + ny * hw - ty * hh),
                        (cx - nx * hw - tx * hh, cy - ny * hw - ty * hh),
                        (cx - nx * hw + tx * hh, cy - ny * hw + ty * hh)]
                d.polygon(poli, fill=(235, 150, 155, 255) if atras else (255, 245, 245, 255))

    # brillo suave diagonal (aspecto de plastico)
    brillo = Image.new('L', (W, H), 0)
    db = ImageDraw.Draw(brillo)
    db.ellipse((0.18 * W, 0.12 * H, 0.62 * W, 0.42 * H), fill=70)
    brillo = brillo.filter(ImageFilter.GaussianBlur(28 * S))
    blanco = Image.new('RGBA', (W, H), (255, 255, 255, 0))
    blanco.putalpha(Image.composite(brillo, Image.new('L', (W, H), 0), capa.getchannel('A')))
    capa = Image.alpha_composite(capa, blanco)
    return capa


def recortar(im, margen=6):
    caja = im.getchannel('A').point(lambda v: 255 if v > 10 else 0).getbbox()
    x0, y0, x1, y1 = caja
    return im.crop((max(0, x0 - margen), max(0, y0 - margen),
                    min(im.width, x1 + margen), min(im.height, y1 + margen)))


def main():
    os.makedirs(SALIDA, exist_ok=True)
    peli = cinta(560, 420).resize((560, 420), Image.LANCZOS)
    peli = recortar(peli)
    peli.save(os.path.join(SALIDA, 'logo.png'))

    # icono cuadrado
    lado = max(peli.size)
    cuad = Image.new('RGBA', (lado, lado), (0, 0, 0, 0))
    cuad.paste(peli, ((lado - peli.width) // 2, (lado - peli.height) // 2), peli)
    cuad.resize((256, 256), Image.LANCZOS).save(os.path.join(SALIDA, 'icono.png'))
    cuad.save(os.path.join(SALIDA, 'REDcania.ico'),
              sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    # logo con nombre: pelicula + "RED" (rojo) + "cania" (blanco, manuscrita)
    alto_p = 230
    p = peli.resize((int(peli.width * alto_p / peli.height), alto_p), Image.LANCZOS)
    f_red = ImageFont.truetype(os.path.join(FUENTES, 'seguibl.ttf'), 118)
    f_cania = ImageFont.truetype(os.path.join(FUENTES, 'segoescb.ttf'), 46)
    caja_red = f_red.getbbox('RED')
    caja_cania = f_cania.getbbox('cania')
    w_red, h_red = caja_red[2] - caja_red[0], caja_red[3] - caja_red[1]
    x_red = p.width - 40
    ancho = x_red + w_red + 30
    lienzo = Image.new('RGBA', (ancho, alto_p + 40), (0, 0, 0, 0))
    lienzo.alpha_composite(p, (0, 10))
    d = ImageDraw.Draw(lienzo)
    y_red = alto_p - h_red - 30
    # contorno oscuro fino para que "RED" se lea encima de la pelicula
    d.text((x_red - caja_red[0], y_red - caja_red[1]), 'RED', font=f_red, fill=(230, 20, 30, 255),
           stroke_width=3, stroke_fill=(70, 0, 5, 255))
    x_c = x_red + w_red - (caja_cania[2] - caja_cania[0]) + 10
    d.text((x_c - caja_cania[0], y_red + h_red - 8 - caja_cania[1]), 'cania', font=f_cania,
           fill=(255, 255, 255, 255), stroke_width=1, stroke_fill=(40, 40, 40, 255))
    recortar(lienzo).save(os.path.join(SALIDA, 'logo_nombre.png'))
    print('logo listo en', os.path.abspath(SALIDA))


if __name__ == '__main__':
    main()
