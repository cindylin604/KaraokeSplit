"""檢查運算裝置偵測是否正常（不載入模型，秒級完成）。

用法：venv\\Scripts\\python.exe tests\\device_test.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import devices  # noqa: E402

REQUIRED = {"kind", "name", "reason", "torch", "providers", "vram_mb", "forced"}


def main() -> int:
    info = devices.detect()
    print("detect() =")
    print(json.dumps(info, ensure_ascii=False, indent=2, default=str))

    missing = REQUIRED - set(info)
    if missing:
        print(f"\n✘ 缺少欄位：{sorted(missing)}")
        return 1
    if info["kind"] not in devices.VALID_KINDS:
        print(f"\n✘ kind 不合法：{info['kind']}")
        return 1

    opts = devices.separation_options()
    print(f"\nseparation_options() = {opts}")
    if info["kind"] == "cuda" and opts.get("mdx_params", {}).get("batch_size", 1) < 1:
        print("✘ CUDA 模式的 batch_size 不合法")
        return 1

    print(f"summary_line() = {devices.summary_line()}")
    print(f"install_hint() = {devices.install_hint()}")

    # 環境變數覆寫：KARAOKE_DEVICE=cpu 應強制 CPU
    os.environ["KARAOKE_DEVICE"] = "cpu"
    forced = devices.refresh()
    print(f"\nKARAOKE_DEVICE=cpu → kind={forced['kind']} forced={forced['forced']}")
    os.environ.pop("KARAOKE_DEVICE", None)
    devices.refresh()

    if forced["kind"] != "cpu":
        print("✘ 環境變數覆寫沒有生效")
        return 1

    print("\n裝置偵測正常 ✔")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
