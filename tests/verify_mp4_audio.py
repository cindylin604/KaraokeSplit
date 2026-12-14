"""驗證 MP4 內嵌音軌是否為「伴奏」（卡拉 OK 左聲道內容）。

做法：把 MP4 音軌與 instrumental.mp3 都降取樣成 8 kHz 包絡，再用 FFT 互相關找延遲，
避免 AAC／MP3 編碼延遲造成相關係數偏低。

用法：venv\\Scripts\\python.exe tests\\verify_mp4_audio.py <song_dir>
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from backend import media  # noqa: E402


def mono_env(path: Path, target_sr: int = 8000) -> np.ndarray:
    sr, data = media.load_audio(path, sample_rate=target_sr)
    mono = data.mean(axis=1).astype(np.float64)
    # 用 10 ms 窗的 RMS 當包絡，對延遲與相位不敏感
    win = max(1, int(target_sr * 0.01))
    frames = mono.size // win
    env = np.sqrt(np.mean(mono[: frames * win].reshape(frames, win) ** 2, axis=1) + 1e-12)
    return env - env.mean()


def best_corr(a: np.ndarray, b: np.ndarray) -> tuple[float, int]:
    n = 1 << int(np.ceil(np.log2(a.size + b.size)))
    fa = np.fft.rfft(a, n)
    fb = np.fft.rfft(b, n)
    xc = np.fft.irfft(fa * np.conj(fb), n)
    xc = np.concatenate([xc[-(b.size - 1):], xc[: a.size]])
    lags = np.arange(-(b.size - 1), a.size)
    best = int(np.argmax(np.abs(xc)))
    denom = float(np.linalg.norm(a) * np.linalg.norm(b)) + 1e-12
    return float(xc[best] / denom), int(lags[best])


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if not folder:
        print(__doc__)
        return 1

    mp4 = folder / "instrumental.mp4"
    inst = folder / "instrumental.mp3"
    voc = folder / "vocals.mp3"
    for path in (mp4, inst, voc):
        if not path.exists():
            print(f"缺少 {path}")
            return 1

    e_mp4 = mono_env(mp4)
    e_inst = mono_env(inst)
    e_voc = mono_env(voc)

    c_inst, lag_inst = best_corr(e_mp4, e_inst)
    c_voc, lag_voc = best_corr(e_mp4, e_voc)

    print(f"MP4 音軌 vs 伴奏軌：相關係數 {c_inst:.3f}（延遲 {lag_inst * 10} ms）")
    print(f"MP4 音軌 vs 人聲軌：相關係數 {c_voc:.3f}（延遲 {lag_voc * 10} ms）")
    ok = c_inst > 0.9 and c_inst > c_voc + 0.2
    print("結果：" + ("MP4 音軌確實是伴奏 ✅" if ok else "MP4 音軌不是伴奏 ❌"))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
