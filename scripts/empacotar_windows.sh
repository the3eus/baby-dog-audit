#!/usr/bin/env bash
# Gera BabyDogAudit_Windows.zip: pasta portátil com Python 3.12 para Windows
# e todas as dependências dentro. Roda em Linux/macOS; não precisa de Windows.
# Uso: scripts/empacotar_windows.sh [pasta_saida]
set -euo pipefail
PY_VER=3.12.10
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/dist}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
B="$WORK/BabyDogAudit"; mkdir -p "$B" "$OUT"

# 1. Python oficial para Windows (pacote NuGet da python.org, sem instalador)
curl -fsSL -o "$WORK/python.nupkg" "https://api.nuget.org/v3-flatcontainer/python/$PY_VER/python.$PY_VER.nupkg"
unzip -q "$WORK/python.nupkg" -d "$WORK/nupkg"
mv "$WORK/nupkg/tools" "$B/python"
SP="$B/python/Lib/site-packages"

# 2. Dependências (wheels Windows), sem as de teste
grep -vE '^(pytest|reportlab)' "$ROOT/requirements.txt" > "$WORK/req.txt"
python3 -m pip install -q --target "$SP" --platform win_amd64 --python-version 3.12 \
  --implementation cp --abi cp312 --only-binary=:all: -r "$WORK/req.txt"
rm -rf "$SP/bin"

# 3. Enxuga (testes, headers, bytecode gerado fora do Windows)
find "$B/python" -type d -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$SP/pandas/tests" "$SP/numpy/tests" "$SP"/numpy/*/tests "$SP/pyarrow/tests" \
       "$SP/pyarrow/include" "$SP/pyarrow/src" "$B/python/Lib/test" "$B/python/Lib/idlelib" \
       "$B/python/Lib/tkinter" "$B/python/Lib/turtledemo"
find "$SP/pyarrow" -maxdepth 1 -name '*.lib' -delete

# 4. Aplicação
cp -a "$ROOT/app" "$ROOT/babydog_audit" "$ROOT/sample_data" "$ROOT/.streamlit" "$ROOT/README.md" "$B/"
find "$B/app" "$B/babydog_audit" -type d -name __pycache__ -prune -exec rm -rf {} +

# 5. Inicializador (CRLF)
printf '%s\r\n' '@echo off' 'title BABY DOG AUDIT' 'cd /d "%~dp0"' 'set PYTHONHOME=' 'set PYTHONPATH=' \
  'set PYTHONNOUSERSITE=1' 'echo BABY DOG AUDIT - iniciando. O navegador abre em http://localhost:8501' \
  'echo Para ENCERRAR, feche esta janela.' '"%~dp0python\python.exe" -m streamlit run app\main.py' \
  'if errorlevel 1 pause' > "$B/INICIAR_BABY_DOG_AUDIT.bat"

(cd "$WORK" && zip -r -9 -q "$OUT/BabyDogAudit_Windows.zip" BabyDogAudit)
echo "Gerado: $OUT/BabyDogAudit_Windows.zip"
