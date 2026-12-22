#!/usr/bin/env bash
# Compila whisper.cpp (whisper-cli) para Linux o macOS y deja una carpeta "whisper" lista
# para el paquete OPCIONAL de subtitulos de REDcania, con los modelos base y small.
# Uso:  bash instalador/compilar_whisper.sh CARPETA_SALIDA
set -euo pipefail

SALIDA="$(mkdir -p "$1" && cd "$1" && pwd)"
TRABAJO="$(mktemp -d)"
git clone --depth 1 https://github.com/ggml-org/whisper.cpp "$TRABAJO/whisper.cpp"
cd "$TRABAJO/whisper.cpp"

OPC=(-DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF -DWHISPER_SDL2=OFF -DGGML_NATIVE=OFF)
if [ "$(uname)" = "Darwin" ]; then
    # macOS: binario estatico; en Apple Silicon usa Metal, en Intel AVX2 (todos los Mac Intel desde 2013)
    OPC+=(-DBUILD_SHARED_LIBS=OFF)
    if [ "$(uname -m)" = "x86_64" ]; then OPC+=(-DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON); fi
elif [ "$(uname -m)" = "i686" ]; then
    # Linux 32 bits: sin AVX, para que arranque en cualquier procesador con SSE2
    OPC+=(-DBUILD_SHARED_LIBS=OFF -DGGML_AVX=OFF -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF
          -DCMAKE_C_FLAGS="-msse2 -mfpmath=sse" -DCMAKE_CXX_FLAGS="-msse2 -mfpmath=sse")
else
    # Linux: una libreria por tipo de procesador; whisper elige la mejor al arrancar (como en Windows)
    OPC+=(-DBUILD_SHARED_LIBS=ON -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON)
fi
cmake -B build "${OPC[@]}"
cmake --build build -j "$(getconf _NPROCESSORS_ONLN)" --target whisper-cli

cp "$(find build -type f -name whisper-cli | head -n1)" "$SALIDA/whisper-cli"
if [ "$(uname)" != "Darwin" ]; then
    find build -name '*.so*' \( -type f -o -type l \) -exec cp -P {} "$SALIDA/" \;
    for f in "$SALIDA"/whisper-cli "$SALIDA"/*.so*; do
        [ -L "$f" ] || [ ! -e "$f" ] || patchelf --set-rpath '$ORIGIN' "$f"
    done
fi
chmod +x "$SALIDA/whisper-cli"

for modelo in base small; do
    curl -fL --retry 8 --retry-delay 30 --retry-all-errors -o "$SALIDA/ggml-$modelo-q5_1.bin" \
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-$modelo-q5_1.bin"
done

# prueba: transcribir el audio de ejemplo de whisper.cpp
"$SALIDA/whisper-cli" -m "$SALIDA/ggml-base-q5_1.bin" -f samples/jfk.wav -np -l en | tee "$TRABAJO/prueba.txt"
grep -qi "country" "$TRABAJO/prueba.txt" || { echo "whisper-cli no transcribio bien la prueba"; exit 1; }
cp LICENSE "$SALIDA/LICENSE-whisper.cpp.txt"
rm -rf "$TRABAJO"
echo "whisper listo en $SALIDA"
