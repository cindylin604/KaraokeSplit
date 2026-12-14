# 🎤 KaraokeSplit — 卡拉 OK 分離工作站

**把任何影音檔丟進去，AI 拆成人聲與伴奏，直接輸出卡拉 OK 左右聲道。**

[![Python](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.1xx-009688.svg)](https://fastapi.tiangolo.com/)
[![UVR MDX-Net](https://img.shields.io/badge/model-UVR%20MDX--Net-orange.svg)](https://github.com/Anjok07/ultimatevocalremovergui)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows-lightgrey.svg)](#)

上傳 **MP4 / MOV / MKV / MP3 / WAV / FLAC / M4A …** 任一影音檔，
用 AI 把人聲與伴奏分離，自動做出 **卡拉 OK 左右聲道（左＝伴奏、右＝人聲）**，
可即時調音量、升降 KEY、貼歌詞、匯出成品。

![介面截圖](docs/screenshot.png)

> 純「人聲分離 + 卡拉 OK」工具，**不含 MIDI 轉譜**。所有處理都在本機完成，不上傳到任何雲端。

---

## 快速開始

### Windows（一鍵）

1. 安裝 [Python 3.12](https://www.python.org/downloads/) 與 [FFmpeg](https://www.gyan.dev/ffmpeg/builds/)（需在 PATH 中）
2. 雙擊 `start.bat`
   - 首次會自動建立虛擬環境並安裝套件（含 AI 分離引擎，約 10–20 分鐘）
   - **會自動偵測顯示卡：有 NVIDIA 顯卡就裝 CUDA 版，沒有就裝 CPU 版**
   - 之後會自動開啟 <http://127.0.0.1:8770>

### 手動

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

powershell -ExecutionPolicy Bypass -File scripts\install.ps1
python server.py --port 8770
```

| 指令 | 說明 |
| --- | --- |
| `start.bat` | 啟動（已在執行則直接開瀏覽器） |
| `stop.bat` | 關閉佔用 8770 的服務 |
| `scripts\install.ps1` | 重裝／修復套件（自動選 CPU 或 GPU） |

---

## 功能

| 功能 | 說明 |
| --- | --- |
| **影音通吃** | MP4／MOV／MKV／AVI／WEBM／FLV／WMV／TS 影片，以及 MP3／WAV／FLAC／M4A／AAC／OGG／OPUS／WMA…，一律自動抽音軌 |
| **AI 人聲分離** | UVR MDX-Net ONNX 模型（卡拉 OK／伴奏 HQ3／伴奏 HQ2／人聲 FT 四種可選），長音訊自動分段並交叉淡化接合 |
| **快速分離** | 內建相位頻譜法，不需模型、數秒完成，適合先試聽 |
| **卡拉 OK 左右聲道** | 左聲道＝伴奏、右聲道＝人聲，一鍵匯出 `karaoke.mp3`，可直接餵給卡拉 OK 擴大機 |
| **伴奏影片 (MP4)** | 上傳影片時，**分離完成後自動**把伴奏音軌（卡拉 OK 左聲道的內容）接回原影片，輸出 `instrumental.mp4`（影片不重新編碼，秒級完成）；換 KEY 會自動重做 |
| **卡拉 OK 影片 (MP4)** | 需要左右分開時，可按按鈕另外合成 `karaoke.mp4`（L＝伴奏、R＝人聲） |
| **即時混音** | 人聲／伴奏各自 0–150% 音量，三種模式（卡拉 OK／純伴奏／導唱）即時切換 |
| **升降 KEY** | ±12 半音，FFmpeg rubberband 變調不變速，結果快取不重算 |
| **波形顯示** | 上傳後自動產生波形峰值，點波形直接跳段 |
| **歌詞同步** | 貼上 LRC 或純文字歌詞，播放時即時顯示當前句，可一起匯出 |
| **匯出** | 伴奏／導唱人聲／卡拉 OK 左右聲道／導唱混音／原曲／歌詞 → 下載 ZIP 或直接存到自選資料夾 |
| **影片背景** | 上傳影片時右下角同步播放畫面（靜音），聲音由分離後的音軌驅動 |

---

## 分離模型

| 模型 | 適合 |
| --- | --- |
| `UVR_MDXNET_KARA_2.onnx`（卡拉 OK 專用） | 預設，去人聲最積極（實測伴奏中置能量降 7.9 dB），伴奏側向樂器會一併壓低一點 |
| `UVR-MDX-NET-Inst_HQ_3.onnx`（伴奏 HQ3） | 樂器保留最完整，音樂性最好，速度較慢 |
| `UVR-MDX-NET-Inst_HQ_2.onnx`（伴奏 HQ2） | 輕量版，速度稍快 |
| `UVR-MDX-NET-Voc_FT.onnx`（人聲 FT） | 要留下細節豐富的導唱軌 |

模型會在首次使用時自動下載到 `data/models/`（每個約 50–70 MB）。

> ⚠️ **踩過的坑**：UVR 的「卡拉 OK 模型」主輸出其實是**伴奏**
> （`primary_stem=Instrumental`、`is_karaoke=True`），兩軌順序與一般模型相反。
> 本專案會自動偵測並交換，再用「人聲軌中置能量應高於伴奏軌」做保險校正，避免左右聲道對調。

---

## 實測數據

### 分離品質（A-Lin《幸福在歌唱》20 秒，中置／側向能量法）

| 引擎 | 伴奏中置能量下降 | 伴奏側向變化 | 備註 |
| --- | --- | --- | --- |
| 快速（內建頻譜） | −4.8 dB | −0.0 dB | 樂器保留最好，人聲殘留較多 |
| AI KARA 2 | **−7.9 dB** | −7.2 dB | 人聲殘留明顯更少，伴奏稍悶 |

### 速度（測試機：Intel Pentium 3805U／2 執行緒／無 GPU）

| 動作 | 30 秒片段 | 4 分鐘歌曲（推估） |
| --- | --- | --- |
| 抽音軌＋波形 | 3–4 秒 | 15–25 秒 |
| 快速分離（頻譜） | 7–8 秒 | 1–2 分鐘 |
| AI 分離（KARA 2，CPU） | 約 5.8 分鐘 | 約 45–55 分鐘 |
| 升降 KEY（單次） | 10–20 秒 | 30–60 秒（之後走快取） |

AI 分離約 **0.09× 實時**（純 CPU、2 核心）。有 GPU 時會快上數倍，見下節。

---

## GPU 加速

**裝在任何一台 PC 上都會自動判斷能不能用 GPU**，不需要手改程式。

### 一鍵安裝（推薦）

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

腳本會：

1. 用 `nvidia-smi`（舊驅動則改用 WMI）偵測顯示卡
2. 有 NVIDIA 顯卡 → 安裝 CUDA 版 PyTorch + `onnxruntime-gpu`
3. 沒偵測到 → 安裝 CPU 版（不影響功能，只是慢）
4. 最後印出實際可用的裝置與 provider

| 參數 | 用途 |
| --- | --- |
| （無） | 自動：有 NVIDIA 就 CUDA，否則 CPU |
| `-CudaIndex cu124` | 指定 CUDA 版本（預設 `cu121`） |
| `-DirectML` | AMD／Intel 或 CUDA 不可用時，改試 DX12 加速 |
| `-Cpu` | 強制 CPU（例如 GPU 一直出錯時） |

### 執行時的行為

- 偵測順序：**CUDA → DirectML（選用）→ CPU**，任何一步失敗都會安全降級。
- CUDA 模式會自動開啟 autocast，並依 VRAM 選 batch size：<4 GB → 1、4–8 GB → 2、≥8 GB → 4。
- 側欄會顯示 `GPU · CUDA` / `GPU · DirectML` / `CPU` 徽章與顯卡名稱，可按「↻ 重新偵測」。
- 想手動指定裝置（三種方式，優先序由高到低）：

```powershell
$env:KARAOKE_DEVICE = "cuda"   # 環境變數（cuda / dml / cpu）
# 或 POST /api/device/preference  { "prefer": "dml" }
# 或編輯 data/device.json：{ "prefer": "cpu" }
```

### 實測參考（同一張 2048×256 頻譜）

| 裝置 | 每次推論 | 備註 |
| --- | --- | --- |
| CPU（2 核心 Pentium 3805U） | 約 27.6 秒 | 本專案預設回退路徑 |
| CUDA（GTX 10 系列以上） | 通常 1–4 秒 | 依顯卡等級而定，約 5–15 倍 |
| DirectML | 依驅動而定 | 新驅動＋足夠 VRAM 才穩定 |

### 已知不支援的情況

| 路徑 | 結果 |
| --- | --- |
| Kepler 世代（如 GeForce 920M）＋ CUDA | ❌ PyTorch 2.x 不支援 sm_35，且舊驅動不足 |
| DirectML（`onnxruntime-directml`） | ⚠️ 舊驅動可能在第一個節點就 `E_FAIL`（VRAM／驅動限制）。可用 `tests/dml_check.py` 驗證 |

> 這兩種情況程式都會自動退回 CPU，功能不受影響，只是速度較慢。

---

## 架構

```
KaraokeSplit/
├─ server.py               FastAPI 服務（API + 靜態頁 + Range 串流）
├─ start.bat / stop.bat    一鍵啟動 / 關閉
├─ requirements.txt
├─ backend/
│  ├─ config.py            路徑與參數（分段秒數、取樣率、上傳上限）
│  ├─ devices.py           運算裝置偵測（CUDA／DirectML／CPU）與參數選擇
│  ├─ media.py             FFmpeg 抽音軌／波形／變調／卡拉 OK 混音／截圖
│  ├─ separator.py         AI 分離（audio-separator）＋ 內建頻譜分離
│  ├─ pipeline.py          prepare／separate／key／export 工作流程
│  ├─ jobs.py              單執行緒工作佇列（含進度、剩餘時間、日誌）
│  ├─ library.py           歌曲資料庫（data/songs/<id>/meta.json）
│  └─ exporter.py          ZIP／資料夾匯出
├─ frontend/               介面（index.html / styles.css / app.js，Web Audio 雙軌播放）
├─ scripts/install.ps1     依顯卡自動安裝 CPU／CUDA／DirectML 套件
└─ data/                   songs/、models/、tmp/、exports/（皆不進版控）
```

處理流程：

```
影音檔 ──FFmpeg──▶ audio.wav ──AI 分離──▶ vocals.wav + instrumental.wav
                                             │
                        ┌────────────────────┼────────────────────┐
                        ▼                    ▼                    ▼
                 instrumental.mp3       vocals.mp3        karaoke.mp3
                    （伴奏）            （導唱）       （L=伴奏 / R=人聲）
```

---

## API 速查

| 方法 | 端點 | 說明 |
| --- | --- | --- |
| `POST` | `/api/upload?name=<檔名>` | body 直接放檔案二進位，回傳 `{song, job}` |
| `GET` | `/api/songs` | 曲庫列表（含進行中的工作進度） |
| `GET` | `/api/songs/<id>` | 單曲資訊（完成後附 `paths`） |
| `PATCH` | `/api/songs/<id>` | 改標題／歌手／歌詞 |
| `DELETE` | `/api/songs/<id>` | 刪除歌曲與所有成品 |
| `POST` | `/api/songs/<id>/separate` | `{ "mode": "ai" \| "fast", "model": "karaoke" }` |
| `POST` | `/api/songs/<id>/key` | `{ "semitones": 2 }`，可能回傳背景工作 |
| `POST` | `/api/songs/<id>/mux` | `{ "kinds": ["instrumental"], "key": 0 }`，把音軌換回原影片輸出 MP4（預設 instrumental） |
| `GET` | `/api/jobs/<jobId>` | 進度、步驟、日誌 |
| `GET` | `/api/songs/<id>/export.zip?kinds=...` | 打包下載（`kinds` 可含 `instrumental_mp4`、`karaoke_mp4`、`guide_mp4`） |
| `POST` | `/api/songs/<id>/export` | `{ "dest_dir": "D:\\我的歌", "kinds": [...] }` |
| `GET` | `/api/system` | 引擎狀態、模型下載狀態、運算裝置（CUDA／DirectML／CPU） |
| `POST` | `/api/device/refresh` | 重新偵測運算裝置 |
| `POST` | `/api/device/preference` | `{ "prefer": "auto\|cuda\|dml\|cpu" }` |
| `GET` | `/api/media/<id>/<path>` | 支援 HTTP Range 的音訊／影片串流 |

---

## 驗證與測試

```powershell
# 離線自我測試：合成測試音 → 分離 → 量測頻帶能量
.\venv\Scripts\python.exe selftest.py --engine fast
.\venv\Scripts\python.exe selftest.py --engine ai

# 端對端 API 測試（自動開伺服器 → 上傳 → 分離 → 串流 → 變調 → ZIP → 改標籤 → 刪除）
.\venv\Scripts\python.exe tests\api_test.py --port 8798

# 用真實歌曲片段量測分離品質與速度
.\venv\Scripts\python.exe tests\midtest.py "D:\path\song.mp3" 20 --models karaoke
.\venv\Scripts\python.exe tests\quality.py "D:\path\song.mp3" 20

# 確認 GPU（CUDA／DirectML）是否真的可用
.\venv\Scripts\python.exe tests\dml_check.py

# 檢查裝置偵測與環境變數覆寫
.\venv\Scripts\python.exe tests\device_test.py
```

---

## 注意事項

- 分離品質取決於原始混音：主唱置中、伴奏立體的流行歌效果最好；
  現場版、大合唱、重殘響素材仍可能有人聲殘留。
- 卡拉 OK 左右聲道是「單聲道化後分左右」，用耳機聽會偏一邊，接卡拉 OK 擴大機才正常。
- 換 KEY 後會自動重建該 KEY 的伴奏／人聲／卡拉 OK 三種檔案並快取，重複切換不需重算。
- 上傳上限 2 GB。
- 請僅處理你擁有合法使用權的音源。

---

## 授權

[MIT](LICENSE)

分離模型來自 [Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui) 公開模型庫，
使用前請自行確認模型授權條款。
