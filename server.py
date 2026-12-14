"""卡拉 OK 分離工作站 — 本機 HTTP 服務（FastAPI）。"""

from __future__ import annotations

import mimetypes
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend import config, devices, exporter, jobs, library, media, pipeline, separator  # noqa: F401

APP_VERSION = "1.2.1"

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"

app = FastAPI(title="卡拉 OK 分離工作站")


class Utf8JSONResponse(JSONResponse):
    """明確標示 UTF-8，讓非瀏覽器客戶端（PowerShell、curl）也能正確解中文。"""

    media_type = "application/json; charset=utf-8"


app = FastAPI(title="卡拉 OK 分離工作站", default_response_class=Utf8JSONResponse)


# ------------------------------------------------------------------ 靜態頁面

@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


# ------------------------------------------------------------------ 系統資訊

@app.get("/api/system")
def system_info() -> dict:
    sep = separator.status()
    device = devices.detect()
    return {
        "ok": True,
        "separator": sep,
        "device": {
            "kind": device["kind"],
            "name": device["name"],
            "reason": device["reason"],
            "vram_mb": device["vram_mb"],
            "providers": device["providers"],
            "torch": device["torch"],
            "forced": device["forced"],
            "preference": devices.read_preference(),
        },
        "model_dir": str(config.MODELS_DIR),
        "songs": len(library.list_songs()),
        "busy": jobs.busy(),
        "cpu": os.environ.get("PROCESSOR_IDENTIFIER", ""),
        "python": sys.version.split()[0],
        "version": APP_VERSION,
    }


@app.post("/api/device/refresh")
def device_refresh() -> dict:
    """重新偵測運算裝置（裝了新驅動或套件後不用重啟）。"""
    info = devices.refresh()
    return {
        "ok": True,
        "kind": info["kind"],
        "name": info["name"],
        "reason": info["reason"],
        "providers": info["providers"],
    }


@app.post("/api/device/preference")
async def device_preference(request: Request) -> dict:
    """設定裝置偏好：auto / cuda / dml / cpu（存到 data/device.json）。"""
    body = await request.json() if (await request.body()) else {}
    prefer = str(body.get("prefer") or "auto")
    try:
        devices.write_preference(prefer)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    info = devices.detect()
    return {
        "ok": True,
        "preference": devices.read_preference(),
        "kind": info["kind"],
        "name": info["name"],
        "reason": info["reason"],
    }


# ------------------------------------------------------------------ 上傳

@app.post("/api/upload")
async def upload(request: Request, name: str = "song.mp3") -> dict:
    filename = Path(name).name
    ext = Path(filename).suffix.lower()
    if ext not in media.SUPPORTED_EXT:
        raise HTTPException(400, f"不支援的格式：{ext or '（無副檔名）'}")

    meta = library.create(filename)
    sid = meta["id"]
    folder = library.song_dir(sid)
    target = folder / f"source{ext}"

    total = 0
    last_report = 0.0
    with open(target, "wb") as fh:
        async for chunk in request.stream():
            if not chunk:
                continue
            fh.write(chunk)
            total += len(chunk)
            if total > config.MAX_UPLOAD_BYTES:
                fh.close()
                target.unlink(missing_ok=True)
                library.delete(sid)
                raise HTTPException(413, "檔案超過 2 GB 上限")
            # 讓其他請求（進度查詢）有機會被處理
            now = time.time()
            if now - last_report > 0.4:
                last_report = now
                await _yield()

    if total == 0:
        library.delete(sid)
        raise HTTPException(400, "檔案是空的")

    meta.update({
        "source_file": target.name,
        "size": total,
        "status": "preparing",
        "title": Path(filename).stem,
    })
    library.save(meta)

    job = jobs.submit("prepare", sid, f"準備《{Path(filename).stem}》")
    return {"song": {"id": sid, "title": meta["title"], "filename": filename}, "job": job["id"]}


async def _yield() -> None:
    import asyncio

    await asyncio.sleep(0)


# ------------------------------------------------------------------ 歌曲

@app.get("/api/songs")
def list_songs() -> dict:
    items = library.list_songs()
    for item in items:
        active = jobs.pending_for(item["id"])
        item["job"] = active["id"] if active else None
        item["job_step"] = active["step"] if active else ""
        item["job_progress"] = active["progress"] if active else 0
    return {"songs": items}


@app.get("/api/songs/{sid}")
def get_song(sid: str) -> dict:
    meta = library.load(sid)
    if meta is None:
        raise HTTPException(404, "找不到歌曲")
    active = jobs.pending_for(sid)
    meta["job"] = active["id"] if active else None
    meta["job_step"] = active["step"] if active else ""
    meta["job_progress"] = active["progress"] if active else 0
    if meta.get("status") == "ready":
        prefix = f"key/{int(meta.get('key', 0)):+d}/" if meta.get("key") else ""
        folder = library.song_dir(sid) / prefix
        meta["paths"] = {
            "instrumental": f"/api/media/{sid}/{prefix}instrumental.mp3",
            "vocals": f"/api/media/{sid}/{prefix}vocals.mp3",
            "karaoke": f"/api/media/{sid}/{prefix}karaoke.mp3",
            "mix": f"/api/media/{sid}/{prefix}mix.mp3",
            "source": f"/api/media/{sid}/{meta.get('source_file', '')}",
            "thumb": f"/api/media/{sid}/{meta.get('thumb')}" if meta.get("thumb") else "",
        }
        # 影片合成結果（只有上傳影片時才有）
        meta["videos"] = {}
        for kind, filename in (("instrumental", "instrumental.mp4"),
                               ("karaoke", "karaoke.mp4"),
                               ("guide", "guide.mp4"),
                               ("vocals", "vocals.mp4")):
            if (folder / filename).exists():
                meta["videos"][kind] = f"/api/media/{sid}/{prefix}{filename}"
        # 主要預設：伴奏 MP4（若尚未產生則退回卡拉 OK MP4）
        meta["primary_video"] = meta["videos"].get("instrumental") or meta["videos"].get("karaoke", "")
    return meta


@app.post("/api/songs/{sid}/mux")
async def mux_video(sid: str, request: Request) -> dict:
    """把分離後的音軌換回原影片，輸出卡拉 OK MP4。"""
    meta = library.load(sid)
    if meta is None:
        raise HTTPException(404, "找不到歌曲")
    if not meta.get("has_video"):
        raise HTTPException(400, "這首歌沒有影像串流，無法合成 MP4")
    if meta.get("status") != "ready":
        raise HTTPException(409, "這首歌還沒完成分離")
    if jobs.pending_for(sid):
        raise HTTPException(409, "這首歌正在處理中")

    body = await request.json() if (await request.body()) else {}
    kinds = body.get("kinds") or list(pipeline.DEFAULT_VIDEO_KINDS)
    kinds = [k for k in kinds if k in pipeline.VIDEO_VARIANTS]
    if not kinds:
        raise HTTPException(400, f"不支援的影片類型，可用：{list(pipeline.VIDEO_VARIANTS)}")

    key = int(body.get("key", meta.get("key", 0)))
    job = jobs.submit("mux", sid, f"合成 MP4（{', '.join(kinds)}）", {"kinds": kinds, "key": key})
    return {"job": job["id"], "kinds": kinds, "key": key}


@app.patch("/api/songs/{sid}")
async def patch_song(sid: str, request: Request) -> dict:
    body = await request.json()
    meta = library.load(sid)
    if meta is None:
        raise HTTPException(404, "找不到歌曲")
    for field in ("title", "artist"):
        if field in body:
            meta[field] = str(body[field])[:120]
    if "lyrics" in body:
        text = str(body["lyrics"])
        meta["lyrics"] = text
        target = library.song_dir(sid) / "lyrics.lrc"
        if text.strip():
            target.write_text(text, encoding="utf-8")
        else:
            target.unlink(missing_ok=True)
    library.save(meta)
    return meta


@app.delete("/api/songs/{sid}")
def delete_song(sid: str) -> dict:
    if not library.exists(sid):
        raise HTTPException(404, "找不到歌曲")
    library.delete(sid)
    return {"ok": True}


# ------------------------------------------------------------------ 工作

@app.get("/api/jobs/{jid}")
def job_status(jid: str) -> dict:
    job = jobs.get(jid)
    if job is None:
        raise HTTPException(404, "找不到工作")
    return job


@app.post("/api/jobs/{jid}/cancel")
def job_cancel(jid: str) -> dict:
    return {"ok": jobs.cancel(jid)}


# ------------------------------------------------------------------ 分離 / 變調

@app.post("/api/songs/{sid}/separate")
async def separate_song(sid: str, request: Request) -> dict:
    meta = library.load(sid)
    if meta is None:
        raise HTTPException(404, "找不到歌曲")
    body = await request.json() if (await request.body()) else {}
    mode = body.get("mode", "ai")
    model = body.get("model", separator.DEFAULT_MODEL_KEY)
    if jobs.pending_for(sid):
        raise HTTPException(409, "這首歌正在處理中")

    meta["status"] = "separating"
    library.save(meta)
    label = "AI 人聲分離" if mode != "fast" else "快速分離"
    job = jobs.submit("separate", sid, f"{label}《{meta.get('title')}》", {"mode": mode, "model": model})
    return {"job": job["id"]}


@app.post("/api/songs/{sid}/key")
async def change_key(sid: str, request: Request) -> dict:
    meta = library.load(sid)
    if meta is None:
        raise HTTPException(404, "找不到歌曲")
    body = await request.json() if (await request.body()) else {}
    semitones = int(body.get("semitones", 0))

    if meta.get("status") != "ready":
        raise HTTPException(409, "這首歌還沒完成分離")

    folder = pipeline.key_folder(sid, semitones)
    if semitones != 0 and not (
        (folder / "instrumental.mp3").exists() and (folder / "vocals.mp3").exists()
    ):
        job = jobs.submit("key", sid, f"變調 {semitones:+d}《{meta.get('title')}》", {"semitones": semitones})
        return {"job": job["id"], "key": semitones}

    result = pipeline.ensure_key(sid, semitones)
    return {"key": result["key"], "paths": _paths(sid, result["key"])}


def _paths(sid: str, semitones: int) -> dict:
    prefix = f"key/{semitones:+d}/" if semitones else ""
    base = f"/api/media/{sid}/{prefix}"
    return {
        "instrumental": base + "instrumental.mp3",
        "vocals": base + "vocals.mp3",
        "karaoke": base + "karaoke.mp3",
        "mix": base + "mix.mp3",
    }


# ------------------------------------------------------------------ 媒體串流

def _range_response(path: Path, request: Request) -> Response:
    size = path.stat().st_size
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if path.suffix.lower() == ".mp3":
        mime = "audio/mpeg"
    elif path.suffix.lower() == ".wav":
        mime = "audio/wav"

    range_header = request.headers.get("range")
    if not range_header or size == 0:
        return FileResponse(path, media_type=mime)

    try:
        spec = range_header.split("=", 1)[1]
        start_s, _, end_s = spec.partition("-")
        start = int(start_s) if start_s else 0
        end = int(end_s) if end_s else size - 1
    except (ValueError, IndexError):
        start, end = 0, size - 1

    start = max(0, min(start, size - 1))
    end = max(start, min(end, size - 1))
    length = end - start + 1
    with open(path, "rb") as fh:
        fh.seek(start)
        data = fh.read(length)
    return Response(
        content=data,
        status_code=206,
        media_type=mime,
        headers={
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            "Cache-Control": "no-cache",
        },
    )


@app.head("/api/media/{sid}/{name:path}")
@app.get("/api/media/{sid}/{name:path}")
def media_file(sid: str, name: str, request: Request) -> Response:
    path = library.file_path(sid, name)
    if path is None:
        raise HTTPException(404, "找不到檔案")
    if request.method == "HEAD":
        return Response(headers={"Content-Length": str(path.stat().st_size),
                                 "Accept-Ranges": "bytes"})
    return _range_response(path, request)


# ------------------------------------------------------------------ 匯出

@app.get("/api/songs/{sid}/export.zip")
def export_zip(sid: str, kinds: str = "instrumental,vocals,karaoke,mix") -> Response:
    kind_list = [k.strip() for k in kinds.split(",") if k.strip()]
    try:
        buffer, name = exporter.build_zip(sid, kind_list)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    from urllib.parse import quote

    filename = f"{name}.zip"
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition":
                f"attachment; filename=\"export.zip\"; filename*=UTF-8''{quote(filename)}"
        },
    )


@app.post("/api/songs/{sid}/export")
async def export_folder(sid: str, request: Request) -> dict:
    body = await request.json() if (await request.body()) else {}
    dest = str(body.get("dest_dir") or "")
    kinds = body.get("kinds") or ["instrumental", "vocals", "karaoke", "mix", "original"]
    job = jobs.submit("export", sid, "存檔到資料夾", {"dest_dir": dest, "kinds": kinds})
    return {"job": job["id"]}


# ------------------------------------------------------------------ 啟動

app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--open", action="store_true", default=True)
    args = parser.parse_args()

    jobs.start()
    url = f"http://{args.host}:{args.port}"
    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"卡拉 OK 分離工作站：{url}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
