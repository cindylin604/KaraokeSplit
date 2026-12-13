"""以「中置能量下降」衡量去人聲效果（立體聲相位法，不需要人工試聽）。

流行歌的主唱幾乎都在正中央 → mid = (L+R)/2 含人聲；side = (L-R)/2 幾乎不含人聲。
好的伴奏應該讓 mid 能量明顯下降、side 能量大致保留。

用法：venv\\Scripts\\python.exe tests\\midtest.py "D:\\song.mp3" 20 --models karaoke,inst_hq3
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


def ms_energy(data: np.ndarray) -> tuple[float, float]:
    left = data[:, 0].astype(np.float64)
    right = data[:, 1].astype(np.float64)
    mid = 0.5 * (left + right)
    side = 0.5 * (left - right)
    return float(np.mean(mid ** 2) + 1e-15), float(np.mean(side ** 2) + 1e-15)


def db(x: float) -> float:
    return 10 * np.log10(x)


def run(engine: str, clip: Path, out: Path, model: str) -> dict:
    started = time.time()
    if engine == "ai":
        res = separator.separate_ai(clip, out, model_key=model, log=lambda m: None)
    else:
        res = separator.separate_fast(clip, out, log=lambda m: None)
    elapsed = time.time() - started
    _, voc = media.read_wav(res["vocals"])
    _, inst = media.read_wav(res["instrumental"])
    return {
        "label": "快速（頻譜）" if engine == "fast" else separator.AI_MODELS[model][1],
        "elapsed": elapsed,
        "vocals": voc,
        "instrumental": inst,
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
    print(f"裁切 {args.seconds:.0f} 秒…", flush=True)
    media.ffmpeg("-t", f"{args.seconds:.1f}", "-i", str(src), "-vn",
                 "-ac", "2", "-ar", str(config.SAMPLE_RATE),
                 "-c:a", "pcm_f32le", str(clip))

    _, mix = media.read_wav(clip)
    mix_mid, mix_side = ms_energy(mix)
    print(f"\n原曲：mid={db(mix_mid):.1f} dB  side={db(mix_side):.1f} dB\n")

    rows = [run("fast", clip, folder / "out_fast", "karaoke")]
    for key in [k.strip() for k in args.models.split(",") if k.strip()]:
        if key not in separator.AI_MODELS:
            continue
        print(f"跑 AI 模型 {separator.AI_MODELS[key][1]} …", flush=True)
        rows.append(run("ai", clip, folder / f"out_{key}", key))

    header = f"{'引擎':<22}{'耗時':>8}{'伴奏mid下降':>13}{'伴奏side變化':>13}{'人聲軌mid占比':>14}"
    print(header)
    print("-" * 74)
    for row in rows:
        inst_mid, inst_side = ms_energy(row["instrumental"])
        voc_mid, voc_side = ms_energy(row["vocals"])
        mid_drop = db(inst_mid) - db(mix_mid)
        side_change = db(inst_side) - db(mix_side)
        voc_mid_share = db(voc_mid) - db(voc_side)
        print(f"{row['label']:<22}{row['elapsed']:>7.0f}s"
              f"{mid_drop:>12.1f}dB"
              f"{side_change:>12.1f}dB"
              f"{voc_mid_share:>13.1f}dB")

    print("\n判讀：伴奏 mid 下降越多代表去人聲越乾淨；side 變化越接近 0 代表伴奏樂器保留越好；"
          "人聲軌 mid 占比越大代表人聲抓得越準。")
    library.delete(sid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
