"""運算裝置偵測：CUDA / DirectML / CPU，以及對應的分離參數。

偵測順序（可用環境變數 KARAOKE_DEVICE 覆寫為 cuda / dml / cpu）：

1. CUDA：`torch.cuda.is_available()` 且有 `CUDAExecutionProvider`（需 onnxruntime-gpu）
2. DirectML：Windows + `onnxruntime-directml`（AMD／Intel／NVIDIA 皆可走 DX12）
3. CPU：其他情況
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import subprocess
from pathlib import Path

VALID_KINDS = ("cuda", "dml", "cpu")


def preference_file() -> Path:
    """裝置偏好檔（由 scripts/install.ps1 寫入，例：{"prefer":"dml"}）。"""
    from . import config  # noqa: PLC0415  （避免模組載入順序問題）

    return config.DATA_DIR / "device.json"


def read_preference() -> str:
    try:
        data = json.loads(preference_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "auto"
    value = str(data.get("prefer") or "auto").strip().lower()
    return value if value in VALID_KINDS or value == "auto" else "auto"


def write_preference(value: str) -> None:
    value = (value or "auto").strip().lower()
    if value not in VALID_KINDS and value != "auto":
        raise ValueError(f"不支援的裝置偏好：{value}")
    path = preference_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"prefer": value}, ensure_ascii=False), encoding="utf-8")
    refresh()


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _has_dist(name: str) -> bool:
    """檢查已安裝的套件（onnxruntime-directml 的 import 名稱仍然是 onnxruntime）。"""
    try:
        from importlib import metadata  # noqa: PLC0415

        metadata.version(name)
        return True
    except Exception:  # noqa: BLE001
        return False


def _wmi_gpus() -> list[dict]:
    """沒有 nvidia-smi 時（舊驅動）用 WMI 找顯卡。"""
    if os.name != "nt":
        return []
    script = (
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=20,
            encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return []
    text = (proc.stdout or "").strip()
    if not text:
        return []
    try:
        import json  # noqa: PLC0415

        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]

    gpus = []
    for item in data:
        name = str(item.get("Name") or "").strip()
        if not name:
            continue
        try:
            vram = int(item.get("AdapterRAM") or 0) // (1024 * 1024)
        except (TypeError, ValueError):
            vram = 0
        gpus.append({
            "name": name,
            "vram_mb": max(vram, 0),
            "driver": str(item.get("DriverVersion") or ""),
        })
    return gpus


def _nvidia_smi() -> dict | None:
    """取得 NVIDIA 顯卡資訊：先試 nvidia-smi，失敗改用 WMI。"""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            first = proc.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first.split(",")]
            info = {"name": parts[0] if parts else "NVIDIA GPU", "vram_mb": 0, "driver": ""}
            if len(parts) > 1:
                try:
                    info["vram_mb"] = int(float(parts[1]))
                except ValueError:
                    pass
            if len(parts) > 2:
                info["driver"] = parts[2]
            return info
    except (OSError, subprocess.SubprocessError):
        pass

    for gpu in _wmi_gpus():
        if "nvidia" in gpu["name"].lower():
            return gpu
    return None


def _any_gpu() -> dict | None:
    """任何一家廠牌的顯示卡（給 DirectML 提示用）。"""
    smi = _nvidia_smi()
    if smi:
        return smi
    gpus = _wmi_gpus()
    for gpu in gpus:
        low = gpu["name"].lower()
        if any(k in low for k in ("amd", "radeon", "intel", "arc")):
            return gpu
    return gpus[0] if gpus else None


def _torch_info() -> dict:
    if not _has_module("torch"):
        return {"installed": False, "cuda_build": None, "cuda_available": False,
                "version": "", "device_name": ""}
    try:
        import torch  # noqa: PLC0415

        cuda = bool(torch.cuda.is_available())
        name = ""
        if cuda:
            try:
                name = torch.cuda.get_device_name(0)
            except Exception:  # noqa: BLE001
                name = "CUDA GPU"
        return {
            "installed": True,
            "version": torch.__version__,
            "cuda_build": torch.version.cuda,
            "cuda_available": cuda,
            "device_name": name,
        }
    except Exception:  # noqa: BLE001
        return {"installed": False, "cuda_build": None, "cuda_available": False,
                "version": "", "device_name": ""}


def _ort_providers() -> list[str]:
    if not _has_module("onnxruntime"):
        return []
    try:
        import onnxruntime as ort  # noqa: PLC0415

        return list(ort.get_available_providers())
    except Exception:  # noqa: BLE001
        return []


@functools.lru_cache(maxsize=1)
def detect() -> dict:
    """回傳目前可用的最佳運算裝置。"""
    providers = _ort_providers()
    torch_info = _torch_info()
    smi = _nvidia_smi()
    any_gpu = _any_gpu()

    cuda_ready = (
        torch_info["cuda_available"]
        and "CUDAExecutionProvider" in providers
    )
    dml_ready = (
        os.name == "nt"
        and "DmlExecutionProvider" in providers
        and (_has_dist("onnxruntime-directml") or _has_module("onnxruntime_directml"))
    )

    forced = (os.environ.get("KARAOKE_DEVICE") or "").strip().lower()
    preference = read_preference()
    if forced not in VALID_KINDS:
        forced = preference if preference != "auto" else ""
    if forced in VALID_KINDS:
        kind = forced
        if kind == "cuda" and not cuda_ready:
            kind = "dml" if dml_ready else "cpu"
        elif kind == "dml" and not dml_ready:
            kind = "cuda" if cuda_ready else "cpu"
    else:
        # DirectML 預設不自動啟用（部分舊驅動會讓推論失敗），需明確指定。
        kind = "cuda" if cuda_ready else "cpu"

    # 名稱與說明
    if kind == "cuda":
        name = torch_info["device_name"] or (smi or {}).get("name", "NVIDIA GPU")
        reason = "PyTorch 與 ONNX Runtime 都偵測到 CUDA"
    elif kind == "dml":
        name = (smi or {}).get("name") or "DirectML 裝置"
        reason = "使用 DirectML（DX12）加速"
    else:
        name = (smi or any_gpu or {}).get("name") or "CPU"
        detail = []
        if smi and not torch_info["cuda_available"]:
            detail.append("有 NVIDIA 顯卡但 CUDA 不可用（驅動或 PyTorch 版本不符）")
        elif any_gpu and not smi:
            detail.append(f"偵測到 {any_gpu['name']}，可試 DirectML（scripts\\install.ps1 -DirectML）")
        if "CUDAExecutionProvider" not in providers and torch_info["cuda_available"]:
            detail.append("缺少 onnxruntime-gpu，ONNX 推論仍走 CPU")
        reason = "；".join(detail) or "沒有可用的 GPU 加速"

    return {
        "kind": kind,
        "name": name,
        "reason": reason,
        "torch": torch_info,
        "providers": providers,
        "gpu_info": smi,
        "any_gpu": any_gpu,
        "forced": forced if forced in VALID_KINDS else "",
        "preference": preference,
        "vram_mb": (smi or any_gpu or {}).get("vram_mb", 0),
    }


def refresh() -> dict:
    detect.cache_clear()
    return detect()


def separation_options() -> dict:
    """依裝置決定 audio-separator 的參數（batch size、精度、provider）。"""
    info = detect()
    kind = info["kind"]

    kwargs: dict = {}
    if kind == "cuda":
        vram = info.get("vram_mb") or 0
        # 8 GB 以上可加大 batch；小顯卡保守一點避免 OOM
        batch = 4 if vram >= 8000 else (2 if vram >= 4000 else 1)
        kwargs.update({
            "use_autocast": True,
            "mdx_params": {"batch_size": batch},
        })
    elif kind == "dml":
        kwargs.update({"use_directml": True, "mdx_params": {"batch_size": 1}})
    else:
        kwargs.update({"mdx_params": {"batch_size": 1}})
    return kwargs


def summary_line() -> str:
    info = detect()
    label = {"cuda": "CUDA", "dml": "DirectML", "cpu": "CPU"}[info["kind"]]
    return f"{label}（{info['name']}）"


def install_hint() -> dict:
    """給 UI 用的安裝建議（沒吃到 GPU 時顯示）。"""
    info = detect()
    if info["kind"] != "cpu":
        return {"needed": False, "text": ""}

    torch_info = info["torch"]
    if info.get("gpu_info") and not torch_info.get("cuda_available"):
        return {
            "needed": True,
            "text": ("偵測到 NVIDIA 顯卡但 PyTorch 沒有 CUDA。"
                     "請先更新 NVIDIA 驅動（535+），再執行 scripts\\install.ps1。"),
        }
    if torch_info.get("cuda_available") and "CUDAExecutionProvider" not in info["providers"]:
        return {
            "needed": True,
            "text": "PyTorch 有 CUDA，但缺少 onnxruntime-gpu，請執行 scripts\\install.ps1。",
        }
    return {"needed": False, "text": ""}
