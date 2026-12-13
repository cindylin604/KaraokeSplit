"""分離品質量化比較：AI（UVR MDX-Net）各模型 vs 內建快速分離。

指標（不需要人工試聽）：
  * 人聲洩漏率：把「人聲軌」投影到「伴奏軌」上求增益 g（能量加權最小平方），
    g≈1 代表人聲幾乎原封不動留在伴奏裡；g≈0 代表伴奏裡幾乎沒有人聲。
    洩漏率 = g × 100%。
  * 樂器洩漏率：反過來把伴奏投影到人聲軌，衡量人聲軌有沒有夾帶樂器。
  * 相關係數：兩軌包絡的相關性，越低代表分得越開。

用法：
  venv\\Scripts\\python.exe tests\\quality.py "D:\\song.mp3" 20
  venv\\Scripts\\python.exe tests\\quality.py "D:\\song.mp3" 20 --models karaoke,inst_hq3
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from backend import config, library, media, separator  # noqa: E402


def mid(x: np.ndarray) -> np.ndarray:
    return x.mean(axis=1).astype(np.float64) if x.ndim == 2 else x.astype(np.float64)


def projection_gain(target: np.ndarray, reference: np.ndarray) -> float:
    """target 中「reference 成分」的比例（能量加權最小平方增益）。"""
    a, b = mid(target), mid(reference)
    n = min(a.size, b.size)
    a, b = a[:n], b[:n]
    denom = float(np.dot(b, b)) + 1e-12
    return float(np.clip(np.dot(a, b) / denom, 0.0, 2.0))


def frame_rms(x: np.ndarray, sr: int, win: float = 0.05) -> np.ndarray:
    mono = mid(x)
    n = max(1, int(sr * win))
    frames = mono.size // n
    if frames == 0:
        return np.zeros(1)
    return np.sqrt(np.mean(mono[: frames * n].reshape(frames, n) ** 2, axis=1) + 1e-12)


def envelope_corr(a: np.ndarray, b: np.ndarray, sr: int) -> float:
    fa, fb = frame_rms(a, sr), frame_rms(b, sr)
    n = min(fa.size, fb.size)
    if n < 8:
        return float("nan")
    return float(np.corrcoef(fa[:n], fb[:n])[0, 1])


def run(engine: str, clip: Path, out: Path, model: str) -> dict:
    started = time.time()
    if engine == "ai":
        res = separator.separate_ai(clip, out, model_key=model, log=lambda m: None)
    else:
        res = separator.separate_fast(clip, out, log=lambda m: None)
    elapsed = time.time() - started

    sr, voc = media.read_wav(res["vocals"])
    _, inst = media.read_wav(res["instrumental"])
    n = min(voc.shape[0], inst.shape[0])
    voc, inst = voc[:n], inst[:n]

    return {
        "label": "快速（頻譜）" if engine == "fast" else separator.AI_MODELS[model][1],
        "elapsed": elapsed,
        "vocal_leak": projection_gain(inst, voc),
        "inst_leak": projection_gain(voc, inst),
        "corr": envelope_corr(voc, inst, sr),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("seconds", nargs="?", type=float, default=20.0)
    parser.add_argument("--models", default="karaoke")
    args = parser.parse_args()

    src = Path(args.source)
    meta = library.create(src.name)
    sid = meta["id"]
    folder = library.song_dir(sid)
    clip = folder / "clip.wav"
    print(f"裁切 {args.seconds:.0f} 秒測試片段…", flush=True)
    media.ffmpeg("-t", f"{args.seconds:.1f}", "-i", str(src), "-vn",
                 "-ac", "2", "-ar", str(config.SAMPLE_RATE),
                 "-c:a", "pcm_f32le", str(clip))

    rows = [run("fast", clip, folder / "out_fast", "karaoke")]
    for key in [k.strip() for k in args.models.split(",") if k.strip()]:
        if key not in separator.AI_MODELS:
            print(f"略過未知模型 {key}")
            continue
        print(f"跑 AI 模型 {separator.AI_MODELS[key][1]} …", flush=True)
        rows.append(run("ai", clip, folder / f"out_{key}", key))

    print("\n洩漏率越低越好（0% = 完全分離，100% = 完全沒分）")
    print("相關係數越低越好（< 0.3 佳）\n")
    header = f"{'引擎':<22}{'耗時':>9}{'人聲洩漏':>10}{'樂器洩漏':>10}{'相關係數':>10}"
    print(header)
    print("-" * 76)
    for row in rows:
        print(f"{row['label']:<22}{row['elapsed']:>8.0f}s"
              f"{row['vocal_leak'] * 100:>9.1f}%"
              f"{row['inst_leak'] * 100:>9.1f}%"
              f"{row['corr']:>10.2f}")

    library.delete(sid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
