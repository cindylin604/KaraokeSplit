"""端對端 API 測試（純 Python，跨環境穩定）。

用法： venv\\Scripts\\python.exe tests\\api_test.py [--port 8798]
流程：啟動伺服器 → 上傳 → 抽音軌 → 快速分離 → Range 串流 → 變調 → ZIP 匯出 → 改標籤 → 刪除
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def call(base: str, path: str, method: str = "GET", body=None, ctype="application/json",
         headers=None, raw: bytes | None = None):
    url = base + path
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", ctype)
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = resp.read()
        status = resp.status
        info = dict(resp.headers)
    try:
        return status, json.loads(payload.decode("utf-8")), info, payload
    except (json.JSONDecodeError, UnicodeDecodeError):
        return status, None, info, payload


def wait_job(base: str, job_id: str, label: str) -> dict:
    last = ""
    for _ in range(1200):
        _, job, _, _ = call(base, f"/api/jobs/{job_id}")
        line = f"      {job['progress'] * 100:5.1f}% {job['step']}"
        if line != last:
            print(line, flush=True)
            last = line
        if job["status"] in ("done", "error", "cancelled"):
            if job["status"] != "done":
                raise RuntimeError(f"{label} 失敗：{job['error']}\n" + "\n".join(job["log"][-6:]))
            return job
        time.sleep(0.4)
    raise RuntimeError(f"{label} 逾時")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8798)
    parser.add_argument("--sample", default=str(ROOT / "data/tmp/測試MV.mp4"))
    args = parser.parse_args()

    base = f"http://127.0.0.1:{args.port}"
    python = ROOT / "venv" / "Scripts" / "python.exe"
    sample = Path(args.sample)
    if not sample.exists():
        print(f"找不到測試檔 {sample}")
        return 1

    print(f"啟動伺服器（port {args.port}）…")
    log_path = ROOT / "data/api_server.log"
    log_file = open(log_path, "wb")
    proc = subprocess.Popen(
        [str(python), "server.py", "--port", str(args.port), "--host", "127.0.0.1"],
        cwd=str(ROOT), stdout=log_file, stderr=subprocess.STDOUT,
    )

    try:
        for _ in range(120):
            try:
                _, sysinfo, _, _ = call(base, "/api/system")
                break
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                time.sleep(0.5)
        else:
            raise RuntimeError("伺服器沒有起來")

        sep = sysinfo["separator"]
        print(f"[1] 系統 OK：AI={sep['ai_available']} 引擎={sep['engine']}")

        print("[2] 上傳影音檔…")
        name = urllib.parse.quote(sample.name)
        status, up, _, _ = call(base, f"/api/upload?name={name}", method="POST",
                                raw=sample.read_bytes(), ctype="application/octet-stream")
        sid = up["song"]["id"]
        print(f"    id={sid}")
        wait_job(base, up["job"], "抽音軌")

        _, song, _, _ = call(base, f"/api/songs/{sid}")
        print(f"[3] 抽音軌完成：{song['title']} / {song['duration']}s / "
              f"影片={song['has_video']} {song['width']}x{song['height']} / "
              f"波形點={len(song['peaks'])} / 縮圖={song['thumb']}")

        print("[4] 快速分離…")
        _, res, _, _ = call(base, f"/api/songs/{sid}/separate", method="POST", body={"mode": "fast"})
        wait_job(base, res["job"], "快速分離")
        _, song, _, _ = call(base, f"/api/songs/{sid}")
        print(f"    狀態={song['status']} 引擎={song['engine']} 模型={song['model']} KEY={song['key']}")

        print("[5] Range 串流…")
        status, _, headers, payload = call(base, song["paths"]["karaoke"],
                                          headers={"Range": "bytes=0-1023"})
        print(f"    HTTP {status}，{len(payload)} bytes，"
              f"Content-Range={headers.get('Content-Range')}")

        print("[6] 升 2 個半音…")
        _, keyres, _, _ = call(base, f"/api/songs/{sid}/key", method="POST", body={"semitones": 2})
        if keyres.get("job"):
            wait_job(base, keyres["job"], "變調")
        _, song, _, _ = call(base, f"/api/songs/{sid}")
        print(f"    KEY={song['key']:+d}，伴奏={song['paths']['instrumental']}")
        status, _, _, payload = call(base, song["paths"]["instrumental"], headers={"Range": "bytes=0-1023"})
        print(f"    變調後伴奏串流 HTTP {status}，{len(payload)} bytes")

        print("[7] 合成伴奏 MP4（左聲道伴奏內容）…")
        _, muxres, _, _ = call(base, f"/api/songs/{sid}/mux", method="POST",
                               body={"kinds": ["instrumental"], "key": song["key"]})
        wait_job(base, muxres["job"], "合成 MP4")
        _, song, _, _ = call(base, f"/api/songs/{sid}")
        videos = song.get("videos") or {}
        print(f"    videos={videos}")
        if "instrumental" not in videos:
            raise RuntimeError("沒有產生 instrumental.mp4")
        print(f"    primary_video={song.get('primary_video')}")
        status, _, headers, payload = call(base, videos["instrumental"],
                                          headers={"Range": "bytes=0-2047"})
        print(f"    MP4 串流 HTTP {status}，{len(payload)} bytes")

        print("[8] ZIP 匯出（含 MP4）…")
        status, _, headers, payload = call(
            base, f"/api/songs/{sid}/export.zip?kinds=instrumental,vocals,karaoke,mix,instrumental_mp4,original")
        archive = zipfile.ZipFile(io.BytesIO(payload))
        names = archive.namelist()
        print(f"    HTTP {status}，{len(payload) / 1048576:.2f} MB，{len(names)} 個檔案")
        for name in names:
            print(f"      - {name}")

        print("[9] 改標題／歌手／歌詞…")
        _, patched, _, _ = call(base, f"/api/songs/{sid}", method="PATCH",
                                body={"title": "測試曲", "artist": "測試歌手",
                                      "lyrics": "[00:01.00] 第一句\n[00:05.00] 第二句"})
        print(f"    標題={patched['title']} 歌手={patched['artist']} "
              f"歌詞行={len(patched['lyrics'].splitlines())}")

        print("[10] 刪除歌曲…")
        call(base, f"/api/songs/{sid}", method="DELETE")
        _, listing, _, _ = call(base, "/api/songs")
        print(f"    剩餘歌曲 {len(listing['songs'])} 首")

        print("\n全部通過 ✔")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"\n失敗 ✘ {exc}", flush=True)
        try:
            print(log_file and Path(log_path).read_text(encoding="utf-8", errors="replace")[-1500:])
        except OSError:
            pass
        return 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()


if __name__ == "__main__":
    raise SystemExit(main())
