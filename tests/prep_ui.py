"""把測試 MV 上傳並分離，供瀏覽器驗證使用。

用法：venv\\Scripts\\python.exe tests\\prep_ui.py [--mode fast|ai] [--name 名稱]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8770"


def call(path, method="GET", body=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body else None)
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", ctype)
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait(job_id):
    last = ""
    while True:
        job = call(f"/api/jobs/{job_id}")
        line = f"  {job['progress'] * 100:5.1f}% {job['step']}"
        if line != last:
            print(line, flush=True)
            last = line
        if job["status"] in ("done", "error", "cancelled"):
            if job["status"] != "done":
                raise SystemExit(f"失敗：{job['error']}")
            return job
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="fast")
    parser.add_argument("--name", default="測試MV.mp4")
    parser.add_argument("--sample", default=str(ROOT / "data/tmp/測試MV.mp4"))
    args = parser.parse_args()

    sample = Path(args.sample)
    print(f"上傳 {sample.name} …")
    up = call(f"/api/upload?name={urllib.parse.quote(args.name)}", "POST",
              raw=sample.read_bytes(), ctype="application/octet-stream")
    sid = up["song"]["id"]
    wait(up["job"])

    print(f"分離（{args.mode}）…")
    sep = call(f"/api/songs/{sid}/separate", "POST", {"mode": args.mode, "model": "karaoke"})
    wait(sep["job"])

    song = call(f"/api/songs/{sid}")
    print(f"完成：id={sid} 狀態={song['status']} 引擎={song['engine']} 模型={song['model']}")


if __name__ == "__main__":
    main()
