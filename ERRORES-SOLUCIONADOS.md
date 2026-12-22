# Errores solucionados

## REDcania 1.1 (21 de diciembre de 2026)

### Fallos que tenía la 1.0

| Problema | Qué pasaba | Solución |
|---|---|---|
| Videos y canciones que no abrían (Windows) | Al abrirlos o arrastrarlos, VLC no empezaba a reproducir. Los `.camrec` sí funcionaban. | La ruta del archivo se le pasa a VLC en el formato de Windows. |
| Nombres cortados en la lista | Los nombres largos no se leían enteros. | La lista tiene el ancho correcto, acorta por el medio y muestra el nombre completo abajo al pasar el ratón. |
| La rueda cambiaba el volumen | Al bajar por la lista con la rueda, también bajaba el volumen. | La rueda sobre la lista solo mueve la lista. Además hay barra de desplazamiento. |

### Fallos encontrados y arreglados antes de publicar la 1.1

| Problema | Qué pasaba | Solución |
|---|---|---|
| Canción a video | Convertir un MP3 con carátula a video daba error. | La imagen del video es el visualizador Ámbito. |
| Canción a GIF | FFmpeg se quedaba sin memoria. | Solo se dibujan los 2 cuadros por segundo necesarios. |
| Ámbito casi plano | En los MP3 la onda salía como una línea recta. | Se lee el sonido desde el punto correcto. |
| Se cerraba al abrir | Pasaba donde no funciona arrastrar y soltar, como en Linux de 32 bits. | REDcania arranca igual, sin esa función. |
| Borde blanco en el logo de inicio | El logo mostraba un filo blanco. | Se recorta el filo. |

## Problemas conocidos

- Convertir un **video largo a GIF** puede quedarse sin memoria. No está comprobado.
- Los `.camrec` creados por REDcania **no se han probado en Camtasia**.
- **No abre proyectos `.camproj`** ni archivos `.trec`.
- En **Linux de 32 bits** no se pueden arrastrar archivos a la ventana.
- Las versiones de **Linux y macOS** solo han pasado una prueba de arranque.

¿Encontraste otro? [Repórtalo aquí](https://github.com/eltender1227/REDcania/issues) y adjunta el log de error.
