<#
.SYNOPSIS
    安裝／升級 KaraokeSplit 的 Python 套件，並依顯示卡自動選擇 CPU 或 GPU 版本。

.DESCRIPTION
    - 偵測 NVIDIA 顯卡（nvidia-smi）→ 安裝 CUDA 版 PyTorch + onnxruntime-gpu
    - 偵測失敗或無顯卡 → 安裝 CPU 版（可加 -DirectML 試用 DX12 加速）
    - 最後印出實際可用的運算裝置

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -CudaIndex cu124
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Cpu
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -DirectML
#>
[CmdletBinding()]
param(
    [string]$CudaIndex = "cu121",
    [switch]$Cpu,
    [switch]$DirectML,
    [switch]$SkipBase
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

$python = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "[1/5] 建立 Python 3.12 虛擬環境…" -ForegroundColor Cyan
    py -3.12 -m venv venv
    if (-not (Test-Path $python)) {
        throw "找不到 Python 3.12，請先安裝：winget install Python.Python.3.12"
    }
}

function Invoke-Pip {
    param([string[]]$Arguments)
    & $python -m pip @Arguments
    if ($LASTEXITCODE -ne 0) { throw "pip $($Arguments -join ' ') 失敗" }
}

function Get-NvidiaInfo {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($smi) {
        try {
            $line = & nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>$null |
                    Select-Object -First 1
            if ($line) {
                $parts = ($line -split ",") | ForEach-Object { $_.Trim() }
                return [pscustomobject]@{
                    Name   = $parts[0]
                    VramMb = if ($parts.Count -gt 1) { [int]$parts[1] } else { 0 }
                    Driver = if ($parts.Count -gt 2) { $parts[2] } else { "" }
                }
            }
        } catch { }
    }

    # 沒有 nvidia-smi（舊驅動）時改用 WMI
    try {
        $gpu = Get-CimInstance Win32_VideoController -ErrorAction Stop |
               Where-Object { $_.Name -match "NVIDIA" } |
               Select-Object -First 1
        if ($gpu) {
            return [pscustomobject]@{
                Name   = $gpu.Name
                VramMb = if ($gpu.AdapterRAM) { [int]($gpu.AdapterRAM / 1MB) } else { 0 }
                Driver = $gpu.DriverVersion
            }
        }
    } catch { }

    return $null
}

if (-not $SkipBase) {
    Write-Host "[2/5] 安裝基礎套件…" -ForegroundColor Cyan
    Invoke-Pip @("install", "--upgrade", "pip")
    Invoke-Pip @("install", "--retries", "20", "--timeout", "120", "-r", "requirements.txt")
    Invoke-Pip @("install", "--retries", "20", "--timeout", "120", "audio-separator")
}

$nvidia = Get-NvidiaInfo
$useCuda = $false

if (-not $Cpu) {
    if ($nvidia) {
        Write-Host "[3/5] 偵測到 NVIDIA 顯卡：$($nvidia.Name)（$($nvidia.VramMb) MB，驅動 $($nvidia.Driver)）" -ForegroundColor Green
        Write-Host "      安裝 CUDA 版 PyTorch（$CudaIndex）與 onnxruntime-gpu…" -ForegroundColor Cyan
        try {
            Invoke-Pip @("uninstall", "-y", "torch", "torchvision", "torchaudio")
        } catch { Write-Host "      （移除舊版 torch 時有警告，可忽略）" -ForegroundColor DarkYellow }
        Invoke-Pip @("install", "--retries", "20", "--timeout", "180",
                     "torch", "torchvision", "--index-url", "https://download.pytorch.org/whl/$CudaIndex")
        try { Invoke-Pip @("uninstall", "-y", "onnxruntime", "onnxruntime-directml") } catch { }
        Invoke-Pip @("install", "--retries", "20", "--timeout", "180", "onnxruntime-gpu")
        $useCuda = $true
    }
    elseif ($DirectML) {
        Write-Host "[3/5] 未偵測到 NVIDIA 顯卡，改裝 DirectML 版（DX12）…" -ForegroundColor Yellow
        try { Invoke-Pip @("uninstall", "-y", "onnxruntime") } catch { }
        Invoke-Pip @("install", "--retries", "20", "--timeout", "180", "onnxruntime-directml")
    }
    else {
        Write-Host "[3/5] 未偵測到 NVIDIA 顯卡，使用 CPU 版。" -ForegroundColor Yellow
        Write-Host "      若你的顯卡不是 NVIDIA（AMD／Intel），可執行：" -ForegroundColor DarkGray
        Write-Host "      scripts\install.ps1 -DirectML" -ForegroundColor DarkGray
    }
}

Write-Host "[4/5] 安裝 CPU 版 ONNX Runtime（沒 GPU 時使用）…" -ForegroundColor Cyan
if (-not $useCuda) {
    $has = & $python -c "import importlib.util as u; print(bool(u.find_spec('onnxruntime') or u.find_spec('onnxruntime_directml')))" 2>$null
    if ($has -notmatch "True") {
        try { Invoke-Pip @("install", "--retries", "20", "--timeout", "120", "onnxruntime") } catch { }
    }
}

Write-Host "[5/5] 檢查實際可用的運算裝置…" -ForegroundColor Cyan

$prefer = if ($Cpu) { "cpu" } elseif ($DirectML -and -not $useCuda) { "dml" } else { "auto" }
& $python -c "from backend import devices; devices.write_preference('$prefer'); print('preference =', '$prefer')"
& $python -c @"
import json
from backend import devices
info = devices.detect()
print(json.dumps({
    'kind': info['kind'],
    'name': info['name'],
    'reason': info['reason'],
    'providers': info['providers'],
    'torch': info['torch'],
}, ensure_ascii=False, indent=2))
"@

Write-Host ""
Write-Host "完成。啟動方式：雙擊 start.bat" -ForegroundColor Green
Write-Host "若顯示 CPU 但你有 NVIDIA 顯卡，請先更新 NVIDIA 驅動（建議 535 以上）後重跑本腳本。" -ForegroundColor DarkGray
