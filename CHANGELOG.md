# 更新紀錄

## v1.2.1 — 預設改為「伴奏 MP4」

### 變更
- 上傳影片後**自動合成的是伴奏 MP4**（`instrumental.mp4`）——即卡拉 OK 左聲道的內容，保留立體聲。
- 預設 API `POST /api/songs/<id>/mux` 的 `kinds` 改為 `["instrumental"]`。
- `GET /api/songs/<id>` 新增 `primary_video`（優先伴奏 MP4，否則退回卡拉 OK MP4）。
- 換 KEY 後自動重做的是 `instrumental.mp4`。
- UI：「合成伴奏 MP4」／「下載伴奏 MP4」，匯出預設勾選「伴奏影片 (MP4)」。
- 卡拉 OK 左右聲道 MP4（`karaoke.mp4`）仍然保留，按按鈕或勾選即可另外合成。

### 驗證
- MP4 音軌 vs 伴奏軌：包絡相關係數 **1.000**（延遲 0 ms）
- MP4 音軌 vs 人聲軌：**0.642**（明顯較低）
- 新工具 `tests/verify_mp4_audio.py` 可隨時重驗。

---

## v1.2.0 — MP4 音軌回填（卡拉 OK 影片）

### 新增
- **上傳影片後自動輸出卡拉 OK MP4**：分離完成時自動把 `karaoke.mp3`（L＝伴奏、R＝人聲）接回原影片，產生 `karaoke.mp4`。
- **影片不重新編碼**（`-c:v copy`），只把音軌轉 AAC，30 秒影片約 1–2 秒完成。
- 可另外合成 `guide.mp4`（導唱混音）與 `instrumental.mp4`（純伴奏）。
- **換 KEY 自動重做**：變調後會用新 KEY 的音軌重新合成對應的 MP4。
- **UI**：「合成卡拉 OK MP4」按鈕與「下載卡拉 OK MP4」連結，播放器副標會顯示 `卡拉 OK MP4 ✓`。
- **匯出**：新增 `karaoke_mp4` / `guide_mp4` / `instrumental_mp4` 三種影片類型（ZIP 或存資料夾）。
- 新 API：`POST /api/songs/<id>/mux`，`GET /api/songs/<id>` 回傳 `videos` 物件。
- 端對端測試新增「合成 MP4」與「ZIP 含 MP4」驗證。

### 實測
- 輸出 MP4：h264 影片串流（copy）＋ AAC 44.1 kHz 立體聲。
- 聲道驗證：MP4 左聲道與伴奏軌相關 **1.000**、右聲道與人聲軌相關 **1.000**（證明左右聲道正確）。
- HTTP Range 串流回 206、ZIP 內含「卡拉OK影片.mp4」。

---

## v1.1.0 — GPU 自動加速

### 新增
- **自動偵測運算裝置**：CUDA → DirectML（選用）→ CPU，依序降級，永不因缺少 GPU 而啟動失敗。
- **一鍵安裝腳本** `scripts/install.ps1`：
  - 偵測到 NVIDIA 顯卡 → 自動安裝 CUDA 版 PyTorch + `onnxruntime-gpu`
  - 沒偵測到 → 安裝 CPU 版
  - `-DirectML` 可改用 DX12 加速（AMD／Intel／NVIDIA 皆可）
  - `-Cpu` 可強制 CPU；`-CudaIndex cu124` 可換 CUDA 版本
- **裝置偏好檔** `data/device.json`：安裝腳本會寫入，也可用 API 或環境變數 `KARAOKE_DEVICE` 覆寫。
- **依顯卡自動調整分離參數**：CUDA 啟用 autocast，並依 VRAM 自動選 batch size（<4 GB → 1、4–8 GB → 2、≥8 GB → 4）。
- **UI 顯示運算裝置**：側欄顯示 `GPU · CUDA` / `GPU · DirectML` / `CPU` 徽章、顯卡名稱與 VRAM，並提供「重新偵測」按鈕。
- **診斷訊息**：有 NVIDIA 顯卡但 CUDA 不可用時，明確提示「請更新驅動並重跑 `scripts/install.ps1`」。
- 新 API：`POST /api/device/refresh`、`POST /api/device/preference`。
- 新測試：`tests/device_test.py`（裝置偵測與環境變數覆寫）。

### 變更
- `requirements.txt` 不再固定 `audio-separator[cpu]`，改由安裝腳本依顯卡決定 torch 版本。
- `start.bat` 首次啟動改呼叫 `scripts/install.ps1`，安裝訊息改為英文以避開 `cmd.exe` 編碼問題。
- `/api/system` 回傳 `device`（kind／name／reason／vram／providers／torch）與 `version`。

### 修正
- 舊版把 DirectML 套件誤判為不可用（`onnxruntime-directml` 的 import 名稱仍是 `onnxruntime`）。
- DirectML 不再自動啟用，避免舊驅動在第一個運算節點失敗（需明確指定）。

---

## v1.0.0 — 首發

- 影音檔上傳、FFmpeg 抽音軌、波形、縮圖
- UVR MDX-Net AI 人聲／伴奏分離（KARA2 / Inst HQ3 / Inst HQ2 / Voc FT）
- 內建快速頻譜分離
- 卡拉 OK 左右聲道（L=伴奏、R=人聲）、即時混音、三種模式
- 升降 KEY ±12 半音（快取）
- LRC 歌詞同步、ZIP／資料夾匯出
- 修正 UVR 卡拉 OK 模型兩軌對調問題
