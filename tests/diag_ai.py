"""診斷：比較 separate_numpy 與檔案式 separate 的分離結果，並檢查模型設定。"""

from __future__ import annotations

import logging
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from scipy.io import wavfile  # noqa: E402

from backend import config, media  # noqa: E402

SR = 44100
DUR = 6.0


def tone(f, n, amp):
    t = np.arange(n, dtype=np.float32) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def band(data: np.ndarray, f0: float, width: float = 8.0) -> float:
    mono = data.mean(axis=1).astype(np.float64) if data.ndim == 2 else data.astype(np.float64)
    spec = np.abs(np.fft.rfft(mono))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / SR)
    sel = (freqs > f0 - width) & (freqs < f0 + width)
    return float(spec[sel].max() + 1e-9)


def make_mix() -> np.ndarray:
    n = int(DUR * SR)
    vocal = tone(220.0, n, 0.45) + tone(440.0, n, 0.15)          # 中央人聲
    left = tone(330.0, n, 0.30)                                   # 左樂器
    right = tone(392.0, n, 0.30)                                  # 右樂器
    bass = tone(82.0, n, 0.25)                                    # 中央低音
    mix = np.stack([left + bass + vocal, right + bass + vocal], axis=-1)
    return (mix / (np.abs(mix).max() + 1e-9) * 0.85).astype(np.float32)


def report(tag: str, voc: np.ndarray, inst: np.ndarray) -> None:
    print(f"  [{tag}] 220Hz(人聲) 人聲軌={band(voc, 220):9.1f} 伴奏={band(inst, 220):9.1f}"
          f" | 330Hz(樂器) 人聲軌={band(voc, 330):9.1f} 伴奏={band(inst, 330):9.1f}")


def main() -> int:
    from audio_separator.separator import Separator

    print("載入模型…", flush=True)
    sep = Separator(log_level=logging.WARNING,
                    model_file_dir=str(config.MODELS_DIR),
                    output_dir=str(config.TMP_DIR / "diag"))
    sep.load_model(model_filename="UVR_MDXNET_KARA_2.onnx")

    inst_obj = sep.model_instance
    print("架構:", type(inst_obj).__name__)
    for attr in ("model_type", "primary_stem", "secondary_stem", "segment_size",
                 "dim_f", "dim_t", "hop_length", "sample_rate", "compensate", "batch_size"):
        print(f"  {attr} = {getattr(inst_obj, attr, '—')}")
    params = getattr(inst_obj, "model_data", None) or {}
    if isinstance(params, dict):
        print("  model_data keys:", list(params.keys())[:14])

    mix = make_mix()
    wav = config.TMP_DIR / "diag_mix.wav"
    wavfile.write(str(wav), SR, (mix * 32767).astype(np.int16))
    report("原混音", mix, mix)

    print("A) separate_numpy …", flush=True)
    t0 = time.time()
    out_np = sep.separate_numpy(mix, SR)
    print(f"   耗時 {time.time() - t0:.0f}s，keys={list(out_np.keys())}")
    voc_np = np.asarray(out_np.get("Vocals", list(out_np.values())[0]))
    ins_np = np.asarray(out_np.get("Instrumental", list(out_np.values())[-1]))
    report("numpy", voc_np, ins_np)

    print("B) 檔案式 separate …", flush=True)
    sep.output_dir = str(config.TMP_DIR / "diag_out")
    Path(sep.output_dir).mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    files = sep.separate(str(wav))
    print(f"   耗時 {time.time() - t0:.0f}s，輸出={[Path(f).name for f in files]}")
    voc_p = next((f for f in files if "vocal" in Path(f).stem.lower()), None)
    ins_p = next((f for f in files if "inst" in Path(f).stem.lower()), None)
    if voc_p and ins_p:
        _, voc_f = media.read_wav(voc_p)
        _, ins_f = media.read_wav(ins_p)
        report("file", voc_f, ins_f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
