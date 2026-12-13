"""背景工作管理：單一工作執行緒排隊處理上傳／分離／變調／匯出。"""

from __future__ import annotations

import itertools
import queue
import threading
import time
import traceback
from pathlib import Path

JOBS: dict[str, dict] = {}
_QUEUE: queue.Queue[str] = queue.Queue()
_WORKERS = 1
_started = False
_lock = threading.Lock()
_counter = itertools.count(1)


def _new_job(kind: str, song_id: str, label: str) -> dict:
    job_id = f"job{next(_counter)}-{int(time.time())}"
    job = {
        "id": job_id,
        "kind": kind,
        "song": song_id,
        "label": label,
        "status": "queued",
        "progress": 0.0,
        "step": "排隊中",
        "log": [],
        "error": "",
        "started": None,
        "finished": None,
        "result": None,
        "cancelled": False,
    }
    with _lock:
        JOBS[job_id] = job
        # 只保留最近 200 筆，避免長時間使用記憶體膨脹
        if len(JOBS) > 200:
            for old in sorted(JOBS.values(), key=lambda j: j["id"])[:50]:
                if old["status"] in ("done", "error"):
                    JOBS.pop(old["id"], None)
    return job


def log_to(job_id: str, message: str) -> None:
    job = JOBS.get(job_id)
    if not job:
        return
    job["log"].append(message)
    if len(job["log"]) > 400:
        del job["log"][:-400]


def _worker() -> None:
    while True:
        job_id = _QUEUE.get()
        if job_id is None:
            _QUEUE.task_done()
            return
        job = JOBS.get(job_id)
        if job is None:
            _QUEUE.task_done()
            continue
        if job.get("cancelled"):
            job["status"] = "cancelled"
            _QUEUE.task_done()
            continue

        job["status"] = "running"
        job["started"] = time.time()
        handler = _HANDLERS.get(job["kind"])
        try:
            if handler is None:
                raise RuntimeError(f"未知的工作類型：{job['kind']}")
            result = handler(job)
            job["result"] = result
            job["status"] = "done"
            job["progress"] = 1.0
            job["step"] = "完成"
        except Exception as exc:  # noqa: BLE001
            job["status"] = "error"
            job["error"] = str(exc) or exc.__class__.__name__
            job["step"] = "失敗"
            job["log"].append(traceback.format_exc()[-2000:])
        finally:
            job["finished"] = time.time()
            _QUEUE.task_done()


def start() -> None:
    global _started
    if _started:
        return
    _started = True
    for _ in range(_WORKERS):
        threading.Thread(target=_worker, daemon=True, name="job-worker").start()


def submit(kind: str, song_id: str, label: str, params: dict | None = None) -> dict:
    start()
    job = _new_job(kind, song_id, label)
    job["params"] = params or {}
    _QUEUE.put(job["id"])
    return job


def get(job_id: str) -> dict | None:
    return JOBS.get(job_id)


def cancel(job_id: str) -> bool:
    job = JOBS.get(job_id)
    if not job:
        return False
    job["cancelled"] = True
    if job["status"] == "queued":
        job["status"] = "cancelled"
    return True


def busy() -> bool:
    return any(j["status"] in ("queued", "running") for j in JOBS.values())


_HANDLERS: dict = {}


def handler(kind: str):
    def deco(fn):
        _HANDLERS[kind] = fn
        return fn

    return deco


def pending_for(song_id: str) -> dict | None:
    for job in JOBS.values():
        if job["song"] == song_id and job["status"] in ("queued", "running"):
            return job
    return None
