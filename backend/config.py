"""路徑與全域設定。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SONGS_DIR = DATA_DIR / "songs"
MODELS_DIR = DATA_DIR / "models"
TMP_DIR = DATA_DIR / "tmp"
EXPORT_DIR = DATA_DIR / "exports"

for _d in (DATA_DIR, SONGS_DIR, MODELS_DIR, TMP_DIR, EXPORT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

SAMPLE_RATE = 44100

# 分離時的區塊長度（秒）與前後重疊（秒）；重疊區以交叉淡化接合
CHUNK_SECONDS = 30.0
CHUNK_OVERLAP = 2.0

MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
