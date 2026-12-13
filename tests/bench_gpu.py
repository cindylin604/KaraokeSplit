"""比較 ONNX Runtime 在 CPU 與 DirectML（GPU）上的實際推論速度。

用法：venv\\Scripts\\python.exe tests/bench_gpu.py [秒數]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from backend import config, media  # noqa: E402

CLIP_SRC = Path(r"D:\APP_Antigravity\KaraokeMidiStudio\data\songs"
                r"\A-Lin_幸福在歌唱_Happiness_Is_Singing_Officia_f5df734d\original.mp3")


def main() -> int:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0

    import onnxruntime as ort

    print("onnxruntime", ort.__version__)
    print("providers:", ort.get_available_providers())

    tmp = config.TMP_DIR / "bench"
    tmp.mkdir(parents=True, exist_ok=True)
    clip = tmp / "clip.wav"
    media.ffmpeg("-t", f"{seconds:.1f}", "-i", str(CLIP_SRC), "-vn",
                 "-ac", "2", "-ar", "44100", "-c:a", "pcm_f32le", str(clip))

    model = config.MODELS_DIR / "UVR_MDXNET_KARA_2.onnx"
    if not model.exists():
        print("找不到模型", model)
        return 1

    session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    inp = session.get_inputs()[0]
    print("input:", inp.name, inp.shape, inp.type)
    shape = [d if isinstance(d, int) else 1 for d in inp.shape]
    # 典型 MDX 輸入 (1, 4, dim_f, dim_t)
    if any(d is None for d in inp.shape):
        shape = [1, 4, 2048, 256]
    dummy = np.random.rand(*shape).astype(np.float32)
    print("dummy shape:", dummy.shape)

    for provider in ("CPUExecutionProvider", "DmlExecutionProvider"):
        if provider not in ort.get_available_providers():
            print(f"{provider}: 不可用，跳過")
            continue
        try:
            sess = ort.InferenceSession(str(model), providers=[provider, "CPUExecutionProvider"])
            used = sess.get_providers()
            x = np.random.rand(*shape).astype(np.float32)
            sess.run(None, {inp.name: x})  # warm-up
            t0 = time.time()
            runs = 3
            for _ in range(runs):
                sess.run(None, {inp.name: x})
            dt = (time.time() - t0) / runs
            print(f"{provider}: 實際使用 {used} → 每次推論 {dt * 1000:.0f} ms")
        except Exception as exc:  # noqa: BLE001
            print(f"{provider}: 失敗 {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
