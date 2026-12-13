"""用真實歌曲片段測試 AI 分離品質與速度（開發用）。

用法：python realtest.py <音檔> [秒數]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

from backend import config, library, media, separator


def band_energy(path: Path, lo: float, hi: float) -> float:
    _, data = media.read_wav(path)
    mono = data.mean(axis=1).astype(np.float64)
    spec = np.abs(np.fft.rfft(mono))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / config.SAMPLE_RATE)
    sel = (freqs >= lo) & (freqs <= hi)
    return float(spec[sel].sum() + 1e-9)


def rms(path: Path) -> float:
    _, data = media.read_wav(path)
    return float(np.sqrt(np.mean(data.astype(np.float64) ** 2)))


def main() -> int:
    src = Path(sys.argv[1])
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0

    meta = library.create(src.name)
    sid = meta["id"]
    folder = library.song_dir(sid)

    print(f"裁切 {seconds:.0f} 秒測試片段…")
    clip = folder / "clip.wav"
    media.ffmpeg("-t", f"{seconds:.1f}", "-i", str(src), "-vn",
                 "-ac", "2", "-ar", str(config.SAMPLE_RATE),
                 "-c:a", "pcm_f32le", str(clip))

    t0 = time.time()
    result = separator.separate_ai(
        clip, folder / "stems",
        progress_cb=lambda v, s: print(f"  {v * 100:5.1f}% {s}", flush=True),
    )
    elapsed = time.time() - t0

    voc = Path(result["vocals"])
    inst = Path(result["instrumental"])
    print(f"\n耗時 {elapsed:.0f} 秒（{seconds / elapsed:.2f}× 實時）")

    for name, path in (("人聲軌", voc), ("伴奏軌", inst)):
        print(f"{name} RMS={rms(path):.4f}  "
              f"人聲頻帶(300-4k)={band_energy(path, 300, 4000) / 1e6:.1f}M  "
              f"低頻(40-150)={band_energy(path, 40, 150) / 1e6:.1f}M  "
              f"高頻(6k-12k)={band_energy(path, 6000, 12000) / 1e6:.1f}M")

    original = folder / "clip.wav"
    print(f"\n原曲 RMS={rms(original):.4f}  "
          f"人聲頻帶={band_energy(original, 300, 4000) / 1e6:.1f}M")
    print(f"保留位置：{folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
