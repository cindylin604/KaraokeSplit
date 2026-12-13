"""匯出：把成品打包成資料夾或 ZIP。"""

from __future__ import annotations

import io
import shutil
import zipfile
from pathlib import Path

from . import library

EXPORT_KINDS = {
    "instrumental": ("伴奏", "instrumental.mp3"),
    "vocals": ("導唱人聲", "vocals.mp3"),
    "karaoke": ("卡拉OK左右聲道", "karaoke.mp3"),
    "mix": ("導唱混音", "mix.mp3"),
    "karaoke_mp4": ("卡拉OK影片", "karaoke.mp4"),
    "guide_mp4": ("導唱影片", "guide.mp4"),
    "instrumental_mp4": ("伴奏影片", "instrumental.mp4"),
    "original": ("原始檔案", None),
    "lyrics": ("歌詞", "lyrics.lrc"),
    "meta": ("分析資料", "meta.json"),
}


def _folder_name(meta: dict) -> str:
    title = meta.get("title") or Path(meta.get("filename", "song")).stem
    artist = meta.get("artist") or ""
    return library.safe_name(f"{artist} - {title}" if artist else title)


def collect(song_id: str, kinds: list[str]) -> list[tuple[str, Path]]:
    """回傳 [(輸出檔名, 來源路徑)]。"""
    meta = library.load(song_id)
    if meta is None:
        raise RuntimeError("找不到這首歌")
    folder = library.song_dir(song_id)
    key_prefix = f"key/{int(meta['key']):+d}/" if meta.get("key") else ""

    items: list[tuple[str, Path]] = []
    for kind in kinds:
        if kind not in EXPORT_KINDS:
            continue
        label, filename = EXPORT_KINDS[kind]

        if kind == "original":
            src_name = meta.get("source_file")
            if src_name and (folder / src_name).exists():
                items.append((f"原曲{Path(src_name).suffix}", folder / src_name))
            continue
        if kind == "meta":
            items.append(("分析資料.json", folder / "meta.json"))
            continue
        if kind == "lyrics":
            if (folder / "lyrics.lrc").exists():
                items.append(("歌詞.lrc", folder / "lyrics.lrc"))
            continue

        candidate = folder / (key_prefix + (filename or ""))
        if not candidate.exists():
            candidate = folder / (filename or "")
        if candidate.exists():
            suffix = Path(filename or "").suffix or ".mp3"
            items.append((f"{label}{suffix}", candidate))
    return items


def build_zip(song_id: str, kinds: list[str]) -> tuple[io.BytesIO, str]:
    meta = library.load(song_id)
    if meta is None:
        raise RuntimeError("找不到這首歌")
    items = collect(song_id, kinds)
    if not items:
        raise RuntimeError("沒有可匯出的檔案")

    name = _folder_name(meta)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for label, path in items:
            try:
                zf.write(path, f"{name}/{label}")
            except OSError:
                continue
        readme = (
            f"{name}\n"
            "==============================\n"
            f"分離引擎：{meta.get('engine', '')} {meta.get('model', '')}\n"
            f"目前 KEY：{meta.get('key', 0):+d} 半音\n\n"
            "檔案說明：\n"
            "  伴奏.mp3              = 去人聲的伴奏\n"
            "  導唱人聲.mp3          = 分離出來的原始人聲\n"
            "  卡拉OK左右聲道.mp3    = 左聲道伴奏 / 右聲道人聲（卡拉 OK 機器可直接使用）\n"
            "  導唱混音.mp3          = 伴奏 + 30% 人聲\n"
            "  卡拉OK影片.mp4        = 原影片 + 卡拉 OK 音軌（L=伴奏、R=人聲）\n"
            "  導唱影片.mp4          = 原影片 + 導唱混音\n"
            "  伴奏影片.mp4          = 原影片 + 純伴奏\n"
            "  原曲.*                = 你上傳的原始檔案\n"
        )
        zf.writestr(f"{name}/說明.txt", readme.encode("utf-8-sig"))
    buffer.seek(0)
    return buffer, name


def export_song(song_id: str, dest_dir: str, kinds: list[str], progress_cb=None) -> dict:
    meta = library.load(song_id)
    if meta is None:
        raise RuntimeError("找不到這首歌")
    items = collect(song_id, kinds)
    if not items:
        raise RuntimeError("沒有可匯出的檔案")

    target_root = Path(dest_dir).expanduser() if dest_dir else Path.home() / "Music" / "KaraokeSplit"
    folder = target_root / _folder_name(meta)
    folder.mkdir(parents=True, exist_ok=True)

    total = len(items)
    saved = 0
    total_bytes = 0
    for idx, (label, path) in enumerate(items, start=1):
        try:
            shutil.copy2(path, folder / label)
            saved += 1
            total_bytes += (folder / label).stat().st_size
        except OSError:
            pass
        if progress_cb:
            progress_cb(idx / total, f"複製 {idx}/{total}")

    return {"folder": str(folder), "saved": saved, "total_bytes": total_bytes}
