"""快速檢查 DirectML（GPU）是否可用，並比較單次推論時間。

用法：venv\\Scripts\\python.exe -u tests/dml_check.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from backend import config  # noqa: E402


def main() -> int:
    import onnxruntime as ort

    print("onnxruntime", ort.__version__, flush=True)
    providers = ort.get_available_providers()
    print("providers:", providers, flush=True)

    model = config.MODELS_DIR / "UVR_MDXNET_KARA_2.onnx"
    sess_cpu = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    inp = sess_cpu.get_inputs()[0]
    shape = [d if isinstance(d, int) else 1 for d in inp.shape]
    print("input:", inp.name, shape, inp.type, flush=True)
    x = np.zeros(shape, dtype=np.float32)

    t0 = time.time()
    sess_cpu.run(None, {inp.name: x})
    cpu_ms = (time.time() - t0) * 1000
    print(f"CPU: {cpu_ms:.0f} ms/次", flush=True)

    if "DmlExecutionProvider" not in providers:
        print("DirectML 不在可用 providers 內，無法用 GPU", flush=True)
        return 1

    try:
        sess_gpu = ort.InferenceSession(str(model), providers=["DmlExecutionProvider"])
        print("DML 實際 providers:", sess_gpu.get_providers(), flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"DML 建立 session 失敗：{type(exc).__name__}: {exc}", flush=True)
        return 2

    t0 = time.time()
    try:
        sess_gpu.run(None, {inp.name: x})
    except Exception as exc:  # noqa: BLE001
        print(f"DML 推論失敗：{type(exc).__name__}: {exc}", flush=True)
        return 3
    gpu_ms = (time.time() - t0) * 1000
    print(f"DirectML: {gpu_ms:.0f} ms/次", flush=True)
    print(f"加速倍率：{cpu_ms / max(gpu_ms, 1):.2f}×", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
