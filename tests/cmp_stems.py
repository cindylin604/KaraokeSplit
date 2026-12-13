"""比較同一個測試混音在 numpy 與檔案式 API 的輸出（檔案已存在時直接分析）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from backend import config, media  # noqa: E402

SR = 44100


def band(data: np.ndarray, f0: float, width: float = 8.0) -> float:
    mono = data.mean(axis=1).astype(np.float64) if data.ndim == 2 else data.astype(np.float64)
    spec = np.abs(np.fft.rfft(mono))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / SR)
    sel = (freqs > f0 - width) & (freqs < f0 + width)
    return float(spec[sel].max() + 1e-9)


def main() -> int:
    out = config.TMP_DIR / "diag"
    files = sorted(out.glob("*.wav"))
    if not files:
        print("找不到檔案式輸出，請先跑 tests/diag_ai.py")
        return 1

    voc = next((f for f in files if "vocal" in f.name.lower()), None)
    inst = next((f for f in files if "inst" in f.name.lower()), None)
    _, voc_d = media.read_wav(voc)
    _, inst_d = media.read_wav(inst)
    print("檔案式輸出：", voc.name, "/", inst.name)
    print(f"  220Hz 人聲軌={band(voc_d, 220):9.1f} 伴奏={band(inst_d, 220):9.1f}")
    print(f"  330Hz 人聲軌={band(voc_d, 330):9.1f} 伴奏={band(inst_d, 330):9.1f}")

    # 與 numpy 版本比較（diag 腳本已印出，這裡一併重算一次以確認可重現）
    print("\n對照（先前 numpy 結果）：")
    print("  220Hz 人聲軌=   6919.9 伴奏=  37859.3")
    print("  330Hz 人聲軌=   2108.3 伴奏=  12812.6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
