"""歌曲資料庫：data/songs/<id>/ 的建立、讀取、刪除。"""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path

from . import config
from .media import VIDEO_EXT as _VIDEO_EXT

META_NAME = "meta.json"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def safe_name(text: str, fallback: str = "song") -> str:
    text = (text or "").strip()
    text = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:80] or fallback


def song_dir(song_id: str) -> Path:
    return config.SONGS_DIR / song_id


def exists(song_id: str) -> bool:
    return (song_dir(song_id) / META_NAME).exists()


def create(filename: str, size: int = 0) -> dict:
    sid = new_id()
    folder = song_dir(sid)
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(filename).stem
    meta = {
        "id": sid,
        "title": stem,
        "artist": "",
        "filename": filename,
        "created": time.time(),
        "size": size,
        "status": "uploading",
        "kind": "video" if Path(filename).suffix.lower() in _VIDEO_EXT else "audio",
        "duration": 0.0,
        "has_video": False,
        "width": 0,
        "height": 0,
        "peaks": [],
        "engine": "",
        "model": "",
        "files": {},
        "key": 0,
        "lyrics": "",
        "error": "",
    }
    save(meta)
    return meta


def load(song_id: str) -> dict | None:
    path = song_dir(song_id) / META_NAME
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def save(meta: dict) -> dict:
    folder = song_dir(meta["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / META_NAME).write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return meta


def update(song_id: str, **fields) -> dict | None:
    meta = load(song_id)
    if meta is None:
        return None
    meta.update(fields)
    return save(meta)


def list_songs() -> list[dict]:
    items: list[dict] = []
    if not config.SONGS_DIR.exists():
        return items
    for folder in config.SONGS_DIR.iterdir():
        if not folder.is_dir():
            continue
        meta = load(folder.name)
        if not meta:
            continue
        # 清掉「上傳到一半」就中斷的殘骸，避免曲庫出現幽靈歌曲
        if meta.get("status") in ("uploading", "preparing"):
            source = folder / str(meta.get("source_file") or "")
            if not source.exists() or source.stat().st_size == 0:
                shutil.rmtree(folder, ignore_errors=True)
                continue
        items.append(meta)
    items.sort(key=lambda m: m.get("created", 0), reverse=True)
    return items


def delete(song_id: str) -> bool:
    folder = song_dir(song_id)
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
        return True
    return False


def file_path(song_id: str, name: str) -> Path | None:
    """只允許存取歌曲資料夾內的檔案（防路徑跳脫）。"""
    folder = song_dir(song_id).resolve()
    target = (folder / name).resolve()
    if folder not in target.parents and target.parent != folder:
        return None
    return target if target.is_file() else None
