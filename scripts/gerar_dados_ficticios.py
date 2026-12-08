"""Gera os arquivos FICTÍCIOS de demonstração em sample_data/.

Uso:  python scripts/gerar_dados_ficticios.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from babydog_audit.demo import generate_sample_files  # noqa: E402

if __name__ == "__main__":
    for path in generate_sample_files():
        print(f"Gerado: {path}")
