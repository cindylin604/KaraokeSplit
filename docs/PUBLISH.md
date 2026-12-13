# 發佈到 GitHub

> ✅ **已發佈**：<https://github.com/cindylin604/KaraokeSplit>
> 以下留作日後重新發佈或搬移 repo 的參考。

本專案已經初始化成 git repo 並完成第一個 commit（分支 `main`），
只差「推到 GitHub」這一步 —— 這一步需要**你自己的 GitHub 帳號授權**。

---

## 方式 A：用 GitHub CLI 一鍵發佈（推薦）

```powershell
# 1) 登入（會開瀏覽器，輸入一次性代碼）
gh auth login --hostname github.com --git-protocol https --web

# 2) 建立 repo 並推送（public）
cd d:\APP_Antigravity\KaraokeSplit
gh repo create KaraokeSplit --public --source=. --remote=origin --push `
  --description "卡拉 OK 分離工作站：影音 → AI 人聲/伴奏分離 → 左右聲道卡拉 OK"
```

## 方式 B：先建好空 repo，再用 git 推

1. 到 <https://github.com/new> 建一個 **不要** 勾 README / .gitignore / license 的空 repo，名稱例如 `KaraokeSplit`
2. 執行：

```powershell
cd d:\APP_Antigravity\KaraokeSplit
git remote add origin https://github.com/<你的帳號>/KaraokeSplit.git
git push -u origin main
```

推送時若要求登入，請用 **Personal Access Token** 當密碼
（GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic) → 勾 `repo`）。

## 方式 C：用 Token 直接推（不裝 gh）

```powershell
cd d:\APP_Antigravity\KaraokeSplit
git remote add origin https://<帳號>:<TOKEN>@github.com/<帳號>/KaraokeSplit.git
git push -u origin main
```

> ⚠️ 用完請把 remote 改回不含 token 的網址，避免 token 留在 `.git/config`：
> `git remote set-url origin https://github.com/<帳號>/KaraokeSplit.git`

---

## 已幫你準備好的東西

| 檔案 | 用途 |
| --- | --- |
| `README.md` | 完整專案說明（功能、模型、實測數據、GPU 說明、API） |
| `LICENSE` | MIT |
| `.gitignore` | 排除 `venv/`、`data/songs`、`data/models`、`__pycache__`、log |
| `.gitattributes` | 統一換行，二進位檔標記 |
| `docs/screenshot.png` | README 用的介面截圖 |
| 第一個 commit | `feat: KaraokeSplit 卡拉 OK 分離工作站`（32 個檔案） |

## 發佈後建議加的東西

- **Repository topics**：`karaoke` `vocal-removal` `audio-separation` `uvr` `mdx-net` `fastapi` `python`
- **Releases**：打個 `v1.0.0` tag，附上 `start.bat` 使用說明
- 若要公開展示，記得 `data/models` 的模型授權需自行確認（來自 UVR 公開模型庫）
