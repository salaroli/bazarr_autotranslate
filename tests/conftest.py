import sys
from pathlib import Path

# Os módulos vivem na raiz do repo (a imagem roda `python main.py` de lá).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
