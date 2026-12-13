"""離線自我測試：不啟動伺服器，直接跑 抽音軌 → 分離 → 卡拉OK 流程。

用法：
    .\\venv\\Scripts\\python.exe selftest.py [--engine fast|ai] [--model karaoke]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from backend import config, jobs, library, media, pipeline, separator  # noqa: E402


def make_test_song(path: Path, seconds: float = 20.0) -> None:
    """合成一段「中間人聲 + 左右樂器」的測試音，用來驗證分離是否真的有效。"""
    import numpy as np
    from scipy.io import wavfile

    sr = config.SAMPLE_RATE
    n = int(seconds * sr)
    t = np.arange(n, dtype=np.float32) / sr

    # 中央人聲：帶顫音的諧波音堆
    f0 = 220.0 + 30.0 * np.sin(2 * np.pi * 0.25 * t)
    vibrato = 0.006 * np.sin(2 * np.pi * 5.0 * t)
    phase = 2 * np.pi * np.cumsum(f0 * (1 + vibrato)) / sr
    vocal = (0.55 * np.sin(phase) + 0.28 * np.sin(2 * phase)
             + 0.14 * np.sin(3 * phase) + 0.07 * np.sin(4 * phase)).astype(np.float32)
    vocal *= (0.6 + 0.4 * np.sin(2 * np.pi * 0.8 * t)).astype(np.float32)

    # 左右樂器：不同頻率的分解和弦，完全反向聲像（不在中央）
    left = 0.22 * np.sin(2 * np.pi * 330.0 * t).astype(np.float32)
    right = 0.22 * np.sin(2 * np.pi * 392.0 * t).astype(np.float32)
    bass = 0.25 * np.sin(2 * np.pi * 82.0 * t).astype(np.float32)

    stereo = np.stack([left + bass + vocal * 0.9, right + bass + vocal * 0.9], axis=-1)
    peak = float(np.max(np.abs(stereo)) + 1e-9)
    stereo = (stereo / peak * 0.9).astype(np.float32)
    wavfile.write(str(path), sr, (stereo * 32767).astype(np.int16))


def energy(path: Path) -> float:
    import numpy as np

    _, data = media.read_wav(path)
    return float(np.sqrt(np.mean(data.astype(np.float64) ** 2)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="fast", choices=["fast", "ai"])
    parser.add_argument("--model", default=separator.DEFAULT_MODEL_KEY)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()

    print(f"[1/5] 建立測試音檔…")
    sid = library.create("selftest.mp3")["id"]
    folder = library.song_dir(sid)
    wav_src = folder / "test_source.wav"
    make_test_song(wav_src, 20.0)

    meta = library.load(sid)
    meta.update({"source_file": wav_src.name, "status": "preparing", "title": "分離測試"})
    library.save(meta)

    print("[2/5] 抽音軌 + 波形")
    started = time.time()
    job = jobs.submit("prepare", sid, "測試準備")
    jobs.start()
    _wait(job["id"])
    meta = library.load(sid)
    print(f"      長度 {meta['duration']:.1f}s，波形點數 {len(meta['peaks'])}，耗時 {time.time() - started:.1f}s")

    print(f"[3/5] 分離（{args.engine}）")
    started = time.time()
    job = jobs.submit("separate", sid, "測試分離",
                      {"mode": args.engine, "model": args.model})
    _wait(job["id"], verbose=True)
    print(f"      耗時 {time.time() - started:.1f}s")

    print("[4/5] 檢查成品")
    inst = folder / "instrumental.mp3"
    voc = folder / "vocals.mp3"
    kara = folder / "karaoke.mp3"
    for path in (inst, voc, kara):
        size = path.stat().st_size / 1024 if path.exists() else 0
        print(f"      {path.name:20s} {size:8.1f} KB")

    _, inst_data = media.read_wav(folder / "stems/instrumental.wav")
    _, voc_data = media.read_wav(folder / "stems/vocals.wav")
    import numpy as np

    # 伴奏裡 330/392Hz 應該還在，人聲主頻 220Hz 應該明顯變小
    def band(data, freq, width=6.0):
        mono = data.mean(axis=1).astype(np.float64)
        spec = np.abs(np.fft.rfft(mono))
        freqs = np.fft.rfftfreq(mono.size, 1.0 / config.SAMPLE_RATE)
        sel = (freqs > freq - width) & (freqs < freq + width)
        return float(spec[sel].max() + 1e-9)

    v220_inst = band(inst_data, 220.0)
    v220_voc = band(voc_data, 220.0)
    i330_inst = band(inst_data, 330.0)
    i330_voc = band(voc_data, 330.0)

    print("[5/5] 分離品質檢查（頻帶能量）")
    print(f"      220Hz(人聲)  伴奏={v220_inst:10.1f}  人聲軌={v220_voc:10.1f}")
    print(f"      330Hz(樂器)  伴奏={i330_inst:10.1f}  人聲軌={i330_voc:10.1f}")
    vocal_ratio = v220_voc / v220_inst
    inst_ratio = i330_inst / i330_voc
    print(f"      人聲/伴奏 在 220Hz 的比例 = {vocal_ratio:.2f}（越大越好，>1 代表分離有效）")
    print(f"      伴奏/人聲 在 330Hz 的比例 = {inst_ratio:.2f}（越大越好）")

    ok = vocal_ratio > 1.5 and inst_ratio > 1.5
    print("      結果：" + ("通過 ✅" if ok else "分離效果偏弱 ⚠"))

    if not args.keep:
        library.delete(sid)
        print("      已清除測試資料")
    return 0 if ok else 2


def _wait(job_id: str, verbose: bool = False) -> None:
    last = ""
    while True:
        job = jobs.get(job_id)
        if job is None:
            raise SystemExit("工作遺失")
        if verbose:
            line = f"      {job['progress'] * 100:5.1f}%  {job['step']}"
            if line != last:
                print(line)
                last = line
        if job["status"] in ("done", "error", "cancelled"):
            if job["status"] == "error":
                print("      錯誤：" + job["error"])
                print("\n".join(job["log"][-6:]))
                raise SystemExit(1)
            return
        time.sleep(0.3)


if __name__ == "__main__":
    raise SystemExit(main())
