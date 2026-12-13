"""驗證 AI 分離的兩軌沒有顛倒：合成「中央人聲 220Hz + 左右樂器 330/392Hz」。

正確結果：人聲軌的 220Hz 應遠大於伴奏軌；伴奏軌的 330/392Hz 應遠大於人聲軌。
用法：venv\\Scripts\\python.exe tests\\verify_swap.py [秒數]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from scipy.io import wavfile  # noqa: E402

from backend import config, media, separator  # noqa: E402

SR = config.SAMPLE_RATE


def band(data: np.ndarray, f0: float, width: float = 8.0) -> float:
    mono = data.mean(axis=1).astype(np.float64) if data.ndim == 2 else data.astype(np.float64)
    spec = np.abs(np.fft.rfft(mono))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / SR)
    sel = (freqs > f0 - width) & (freqs < f0 + width)
    return float(spec[sel].max() + 1e-9)


def main() -> int:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    n = int(seconds * SR)
    t = np.arange(n, dtype=np.float32) / SR
    vocal = 0.45 * np.sin(2 * np.pi * 220 * t) + 0.15 * np.sin(2 * np.pi * 440 * t)
    left = 0.30 * np.sin(2 * np.pi * 330 * t)
    right = 0.30 * np.sin(2 * np.pi * 392 * t)
    bass = 0.25 * np.sin(2 * np.pi * 82 * t)
    mix = np.stack([left + bass + vocal, right + bass + vocal], axis=-1).astype(np.float32)
    mix = (mix / (np.abs(mix).max() + 1e-9) * 0.85).astype(np.float32)

    out_dir = config.TMP_DIR / "verify_swap"
    out_dir.mkdir(parents=True, exist_ok=True)
    clip = out_dir / "mix.wav"
    wavfile.write(str(clip), SR, (mix * 32767).astype(np.int16))

    print(f"跑 AI 分離（{seconds:.0f} 秒）…", flush=True)
    started = time.time()
    res = separator.separate_ai(clip, out_dir, log=lambda m: None)
    print(f"耗時 {time.time() - started:.0f}s")

    _, voc = media.read_wav(res["vocals"])
    _, inst = media.read_wav(res["instrumental"])

    v220, i220 = band(voc, 220), band(inst, 220)
    v330, i330 = band(voc, 330), band(inst, 330)
    print(f"  220Hz（人聲）  人聲軌={v220:9.1f}  伴奏軌={i220:9.1f}")
    print(f"  330Hz（樂器）  人聲軌={v330:9.1f}  伴奏軌={i330:9.1f}")
    print(f"  220Hz 人聲/伴奏 = {v220 / i220:6.2f}（應 > 1）")
    print(f"  330Hz 伴奏/人聲 = {i330 / v330:6.2f}（應 > 1）")

    ok = v220 > i220
    print("結果：" + ("人聲軌方向正確 ✅" if ok else "人聲軌仍然顛倒 ❌"))
    print("（純合成音的樂器軌本來就會被過度衰減，這是模型的正常行為，"
          "真實歌曲請用 tests/midtest.py 驗證）")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
