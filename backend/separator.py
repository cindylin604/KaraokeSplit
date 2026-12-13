"""人聲／伴奏分離。

優先使用 audio-separator（UVR / MDX-Net ONNX 模型）做 AI 分離；
環境缺少依賴時，退回內建的相位頻譜分離（速度快、品質較一般）。
"""

from __future__ import annotations

import importlib.util
import logging
import time
import urllib.request
from pathlib import Path

import numpy as np

from . import config, devices, media

# 可選的 AI 模型：key -> (檔名, 顯示名稱, 說明)
AI_MODELS: dict[str, tuple[str, str, str]] = {
    "karaoke": (
        "UVR_MDXNET_KARA_2.onnx",
        "卡拉 OK 專用 (KARA 2)",
        "針對卡拉 OK 最佳化，人聲最乾淨、伴奏最不會被人聲殘留干擾",
    ),
    "inst_hq3": (
        "UVR-MDX-NET-Inst_HQ_3.onnx",
        "伴奏 HQ3",
        "伴奏樂器保留最完整，人聲殘留極少，音樂性最好",
    ),
    "voc_ft": (
        "UVR-MDX-NET-Voc_FT.onnx",
        "人聲 FT",
        "人聲細節最多，適合要留下導唱軌的情況",
    ),
    "inst_hq2": (
        "UVR-MDX-NET-Inst_HQ_2.onnx",
        "伴奏 HQ2",
        "輕量版伴奏模型，速度稍快",
    ),
}

DEFAULT_MODEL_KEY = "karaoke"

MODEL_URLS: dict[str, str] = {
    "UVR_MDXNET_KARA_2.onnx":
        "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR_MDXNET_KARA_2.onnx",
    "UVR-MDX-NET-Inst_HQ_3.onnx":
        "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_3.onnx",
    "UVR-MDX-NET-Inst_HQ_2.onnx":
        "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_2.onnx",
    "UVR-MDX-NET-Voc_FT.onnx":
        "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Voc_FT.onnx",
}


class SeparationError(RuntimeError):
    pass


_separator_module = None
_import_checked = False
# 已載入模型的 Separator 實例（載入模型要 30 秒以上，快取起來重複使用）
_instances: dict[str, object] = {}


def _load_module():
    """延遲匯入 audio-separator（第一次要 15~60 秒）。"""
    global _separator_module, _import_checked
    if _import_checked:
        return _separator_module
    _import_checked = True
    try:  # pragma: no cover - 取決於環境
        from audio_separator.separator import Separator  # type: ignore

        _separator_module = Separator
    except Exception:  # noqa: BLE001
        _separator_module = None
    return _separator_module


def ai_available() -> bool:
    """只檢查套件是否存在（不匯入，避免載入 torch 拖慢網頁）。"""
    if _separator_module is not None:
        return True
    try:
        return importlib.util.find_spec("audio_separator") is not None
    except (ImportError, ValueError):
        return False


def status() -> dict:
    available = ai_available()
    info = devices.detect()
    return {
        "ai_available": available,
        "engine": "audio-separator (UVR MDX-Net ONNX)" if available else "內建頻譜分離",
        "device": {"cuda": "CUDA", "dml": "DirectML", "cpu": "CPU"}[info["kind"]],
        "device_kind": info["kind"],
        "device_name": info["name"],
        "device_reason": info["reason"],
        "device_forced": info["forced"],
        "vram_mb": info["vram_mb"],
        "torch": info["torch"],
        "providers": info["providers"],
        "install_hint": devices.install_hint(),
        "models": [
            {"key": k, "filename": v[0], "name": v[1], "desc": v[2],
             "downloaded": (config.MODELS_DIR / v[0]).exists()}
            for k, v in AI_MODELS.items()
        ],
        "default_model": DEFAULT_MODEL_KEY,
        "onnxruntime": importlib.util.find_spec("onnxruntime") is not None,
        "loaded_models": list(_instances.keys()),
    }


def _download_model(filename: str, log) -> Path:
    target = config.MODELS_DIR / filename
    if target.exists() and target.stat().st_size > 1_000_000:
        return target

    url = MODEL_URLS.get(filename)
    if not url:
        raise SeparationError(f"找不到 {filename} 的下載位置")

    log(f"首次使用需下載 AI 模型 {filename}（約 50~70 MB），請稍候…")
    tmp = target.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "KaraokeSplit/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        last_report = 0.0
        while True:
            block = resp.read(1024 * 256)
            if not block:
                break
            fh.write(block)
            done += len(block)
            now = time.time()
            if now - last_report > 2.0:
                last_report = now
                if total:
                    log(f"模型下載中… {done / 1048576:.1f} / {total / 1048576:.1f} MB")
                else:
                    log(f"模型下載中… {done / 1048576:.1f} MB")
    tmp.replace(target)
    log("模型下載完成")
    return target


def _get_separator(model_path: Path, out_dir: Path, log):
    """取得（或建立）已載入模型的 Separator；同一個模型只載入一次。"""
    cached = _instances.get(model_path.name)
    if cached is not None:
        try:
            cached.output_dir = str(out_dir)
        except Exception:  # noqa: BLE001
            pass
        return cached

    Sep = _load_module()
    if Sep is None:
        raise SeparationError(
            "此環境尚未安裝 AI 分離套件（audio-separator）。"
            "可改用「快速分離」模式，或依 README 安裝後再試。"
        )

    device = devices.detect()
    kwargs = {
        "log_level": logging.WARNING,
        "model_file_dir": str(config.MODELS_DIR),
        "output_dir": str(out_dir),
    }
    kwargs.update(devices.separation_options())

    log(f"運算裝置：{devices.summary_line()}")
    if device["kind"] == "cpu" and devices.install_hint()["needed"]:
        log(devices.install_hint()["text"])

    sep = None
    while True:
        try:
            sep = Sep(**kwargs)
            break
        except TypeError as exc:
            # 舊版 audio-separator 不認識某些參數：逐項移除後重試
            removed = False
            for key in ("use_native_fp16", "use_autocast", "use_directml",
                        "mdx_params", "output_dir"):
                if key in kwargs:
                    kwargs.pop(key)
                    removed = True
                    break
            if not removed:
                raise SeparationError(f"建立分離器失敗：{exc}") from exc

    _configure_instance_device(sep, device, log)

    log("載入 AI 模型（第一次約需 30 秒）…")
    try:
        sep.load_model(model_filename=model_path.name)
    except TypeError:
        sep.load_model(model_path.name)
    _instances[model_path.name] = sep
    log("模型載入完成")
    return sep


def _configure_instance_device(sep, device: dict, log) -> None:
    """把分離器實際使用的裝置與 ONNX provider 記錄下來（不同版本屬性不同）。"""
    try:
        used_device = getattr(sep, "torch_device", None)
        used_provider = getattr(sep, "onnx_execution_provider", None)
        if used_device is not None:
            log(f"分離器裝置：{used_device}，ONNX provider：{used_provider or '預設'}")
        if device["kind"] != "cpu" and used_device is not None and str(used_device) == "cpu":
            log("警告：雖然偵測到 GPU，但分離器退回了 CPU，請確認驅動與套件版本。")
    except Exception:  # noqa: BLE001
        pass


class _ProgressTqdm:
    """把模型內部的 tqdm 換成會回報進度（含剩餘時間）的版本。"""

    def __init__(self, real_tqdm, callback, phase_name: str):
        self._real = real_tqdm
        self._cb = callback
        self._phase = phase_name
        self.best = 0.0

    def __call__(self, iterable=None, total=None, **kwargs):
        bar = (self._real(iterable, total=total, **kwargs)
               if iterable is not None else self._real(total=total, **kwargs))
        wrapper = _ProgressBar(bar, self._cb, self._phase, self.best)
        self.best = wrapper.best
        return wrapper


class _ProgressBar:
    def __init__(self, bar, callback, phase, best):
        self._bar = bar
        self._cb = callback
        self._phase = phase
        self.best = best
        self._t0 = time.time()
        self.total = getattr(bar, "total", 0) or 0
        self.n = 0

    def __iter__(self):
        for item in self._bar:
            yield item
            self.n += 1
            if not self.total or not self._cb:
                continue
            frac = min(1.0, self.n / self.total)
            elapsed = time.time() - self._t0
            eta = (elapsed / frac - elapsed) if frac > 0.01 else 0.0
            self.best = max(self.best, frac)
            text = f"{self._phase} {self.n}/{self.total} 段"
            if eta > 0:
                text += f"（剩約 {int(eta // 60)} 分 {int(eta % 60):02d} 秒）"
            self._cb(self.best, text)

    def __getattr__(self, name):
        return getattr(self._bar, name)


def _install_progress_hook(callback, phase):
    """把 mdx_separator 模組裡的 tqdm 換成會回報進度的版本。"""
    try:
        import audio_separator.separator.architectures.mdx_separator as mdx  # type: ignore
    except Exception:  # noqa: BLE001
        return None, None
    original = mdx.tqdm
    mdx.tqdm = _ProgressTqdm(original, callback, phase)
    return mdx, original


def _model_is_karaoke(sep) -> bool:
    """UVR 的卡拉 OK 模型主輸出是「伴奏」，兩軌順序與一般模型相反。"""
    try:
        data = getattr(sep.model_instance, "model_data", None) or {}
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(data, dict):
        return False
    if data.get("is_karaoke"):
        return True
    return str(data.get("primary_stem", "")).lower().startswith("inst")


def _center_ratio(stem: np.ndarray) -> float:
    """中置能量占比：人聲軌通常明顯高於伴奏軌（人聲多在中間）。"""
    if stem.ndim != 2 or stem.shape[1] < 2:
        return 0.5
    mid = 0.5 * (stem[:, 0] + stem[:, 1]).astype(np.float64)
    side = 0.5 * (stem[:, 0] - stem[:, 1]).astype(np.float64)
    e_mid = float(np.mean(mid ** 2) + 1e-15)
    e_side = float(np.mean(side ** 2) + 1e-15)
    return e_mid / (e_mid + e_side)


def _extract_stems(result: dict, sep=None) -> tuple[np.ndarray, np.ndarray]:
    """從 separate_numpy 的結果取出（人聲, 伴奏）陣列。"""
    if not isinstance(result, dict) or not result:
        raise SeparationError("AI 分離沒有回傳任何音軌")

    def find(*hints: str):
        for key, value in result.items():
            low = key.lower()
            for hint in hints:
                if hint in low:
                    return np.asarray(value, dtype=np.float32)
        return None

    vocals = find("vocal", "voice", "sing")
    inst = find("instrumental", "inst", "no vocal", "karaoke", "music", "accompani")

    if vocals is None or inst is None:
        arrays = [np.asarray(v, dtype=np.float32) for v in result.values()]
        if len(arrays) >= 2:
            arrays.sort(key=lambda a: float(np.sqrt(np.mean(a ** 2))))
            vocals, inst = arrays[0], arrays[-1]
        else:
            raise SeparationError(f"無法辨識分離結果：{list(result.keys())}")

    if vocals.ndim == 1:
        vocals = np.stack([vocals, vocals], axis=-1)
    if inst.ndim == 1:
        inst = np.stack([inst, inst], axis=-1)

    # UVR 卡拉 OK 模型的輸出順序相反（主輸出＝伴奏），需要交換
    if sep is not None and _model_is_karaoke(sep):
        vocals, inst = inst, vocals

    # 保險：人聲軌的中置能量應該高於伴奏軌，若否則再交換一次
    if _center_ratio(inst) > _center_ratio(vocals) * 1.05:
        vocals, inst = inst, vocals

    return vocals, inst


def separate_ai(
    audio_wav: str | Path,
    out_dir: str | Path,
    model_key: str = DEFAULT_MODEL_KEY,
    progress_cb=None,
    log=print,
) -> dict:
    """用 AI 模型分離整首歌，並透過 tqdm 勾子即時回報進度。"""
    model_key = model_key if model_key in AI_MODELS else DEFAULT_MODEL_KEY
    filename = AI_MODELS[model_key][0]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    model_path = _download_model(filename, log)

    if progress_cb:
        progress_cb(0.0, "載入 AI 模型")
    sep = _get_separator(model_path, out_dir, log)

    sr, data = media.read_wav(audio_wav)
    total = int(data.shape[0])
    if total == 0:
        raise SeparationError("音訊為空，無法分離")
    duration = total / sr

    log(f"開始 AI 分離：{duration / 60:.1f} 分鐘的音訊")

    hook_target, original_tqdm = (None, None)
    if progress_cb:
        hook_target, original_tqdm = _install_progress_hook(progress_cb, "AI 分離")

    started = time.time()
    try:
        result = sep.separate_numpy(data, sr)
    finally:
        if hook_target is not None:
            hook_target.tqdm = original_tqdm

    vocals, inst = _extract_stems(result, sep)
    n = min(vocals.shape[0], inst.shape[0])
    vocals, inst = vocals[:n], inst[:n]

    if progress_cb:
        progress_cb(0.99, "寫出分離音軌")

    vocals_path = out_dir / "vocals.wav"
    instrumental_path = out_dir / "instrumental.wav"
    media.write_wav(vocals_path, sr, vocals)
    media.write_wav(instrumental_path, sr, inst)

    elapsed = time.time() - started
    log(f"AI 分離完成，耗時 {elapsed / 60:.1f} 分鐘"
        f"（約 {duration / max(elapsed, 0.01):.1f}× 實時速度）")

    return {
        "vocals": str(vocals_path),
        "instrumental": str(instrumental_path),
        "engine": "ai",
        "model": AI_MODELS[model_key][1],
        "model_filename": filename,
        "sample_rate": sr,
        "duration": round(n / sr, 3),
        "elapsed": round(elapsed, 1),
    }


# ---------------------------------------------------------------- 快速模式

def separate_fast(
    audio_wav: str | Path,
    out_dir: str | Path,
    strength: float = 0.95,
    progress_cb=None,
    log=print,
) -> dict:
    """內建相位頻譜分離：把人聲（混音中央）壓掉，速度快、不需要模型。"""
    from scipy.ndimage import uniform_filter
    from scipy.signal import istft, stft

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sr, data = media.read_wav(audio_wav)
    left, right = data[:, 0], data[:, 1]
    mid = 0.5 * (left + right)
    side = 0.5 * (left - right)
    total = len(mid)

    n_fft, hop = 2048, 512
    overlap = n_fft - hop
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr).astype(np.float32)
    weight = np.zeros_like(freqs)
    ramp = (freqs >= 120.0) & (freqs < 240.0)
    weight[ramp] = (freqs[ramp] - 120.0) / 120.0
    core = (freqs >= 240.0) & (freqs <= 4200.0)
    weight[core] = 1.0
    high = (freqs > 4200.0) & (freqs <= 7500.0)
    weight[high] = 1.0 - 0.55 * ((freqs[high] - 4200.0) / 3300.0)
    weight[freqs > 7500.0] = 0.45
    weight = weight[:, None]

    inst_l = np.zeros(total, dtype=np.float32)
    inst_r = np.zeros(total, dtype=np.float32)
    block = 20 * sr
    context = 4 * n_fft
    blocks = list(range(0, total, block))

    for bi, start in enumerate(blocks):
        s0 = max(0, start - context)
        s1 = min(total, start + block + context)
        _, _, z_mid = stft(mid[s0:s1], fs=sr, nperseg=n_fft, noverlap=overlap, window="hann")
        _, _, z_side = stft(side[s0:s1], fs=sr, nperseg=n_fft, noverlap=overlap, window="hann")

        mag_m, mag_s = np.abs(z_mid), np.abs(z_side)
        ratio = (mag_m ** 2) / (mag_m ** 2 + (mag_s * 1.35) ** 2 + 1e-10)
        ratio = np.clip(np.nan_to_num(ratio), 0.0, 1.0)
        ratio = uniform_filter(ratio, size=(3, 5))
        mask = np.clip(1.0 - strength * weight * (np.clip(ratio, 0, 1) ** 1.35), 0.06, 1.0)

        _, c_mid = istft(z_mid * mask, fs=sr, nperseg=n_fft, noverlap=overlap, window="hann")
        _, c_side = istft(z_side, fs=sr, nperseg=n_fft, noverlap=overlap, window="hann")
        n = int(min(len(c_mid), len(c_side), s1 - s0))
        c_mid, c_side = c_mid[:n], c_side[:n]

        gs, ge = start, min(total, start + block)
        off = gs - s0
        take = ge - gs
        inst_l[gs:ge] = (c_mid + c_side)[off:off + take]
        inst_r[gs:ge] = (c_mid - c_side)[off:off + take]

        if progress_cb:
            progress_cb((bi + 1) / len(blocks), f"頻譜分離 {bi + 1}/{len(blocks)} 段")

    instrumental = np.stack([inst_l, inst_r], axis=-1)
    vocals = np.stack([left, right], axis=-1) - instrumental

    vocals_path = out_dir / "vocals.wav"
    instrumental_path = out_dir / "instrumental.wav"
    media.write_wav(vocals_path, sr, vocals)
    media.write_wav(instrumental_path, sr, instrumental)
    log("快速分離完成")

    return {
        "vocals": str(vocals_path),
        "instrumental": str(instrumental_path),
        "engine": "fast",
        "model": "內建相位頻譜分離",
        "model_filename": "",
        "sample_rate": sr,
        "duration": round(total / sr, 3),
        "elapsed": 0.0,
    }
