# 端對端 API 測試：啟動伺服器 → 上傳 → 快速分離 → 變調 → 匯出 → 串流 → 關閉
# 用法：powershell -ExecutionPolicy Bypass -File tests\api_test.ps1

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

$port = 8799
$base = "http://127.0.0.1:$port"
$py = Join-Path $root 'venv\Scripts\python.exe'
$src = Join-Path $root 'data\tmp\測試MV.mp4'

Write-Host "啟動伺服器（port $port）…"
$proc = Start-Process -FilePath $py -ArgumentList "server.py --port $port --host 127.0.0.1" `
    -WorkingDirectory $root -PassThru -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $root 'data\api_test.out') `
    -RedirectStandardError (Join-Path $root 'data\api_test.err')

function Wait-Server {
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $r = Invoke-RestMethod "$base/api/system" -TimeoutSec 3
            if ($r.ok) { return $r }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    throw "伺服器沒有起來"
}

function Wait-Job($id) {
    for ($i = 0; $i -lt 600; $i++) {
        $j = Invoke-RestMethod "$base/api/jobs/$id" -TimeoutSec 10
        if ($j.status -in @('done', 'error', 'cancelled')) { return $j }
        Start-Sleep -Milliseconds 700
    }
    throw "工作逾時"
}

try {
    $sys = Wait-Server
    Write-Host ("[1] 系統：AI={0} 引擎={1}" -f $sys.separator.ai_available, $sys.separator.engine)

    Write-Host "[2] 上傳測試 MP4…"
    $name = [uri]::EscapeDataString('測試MV.mp4')
    $bytes = [System.IO.File]::ReadAllBytes($src)
    $up = Invoke-RestMethod "$base/api/upload?name=$name" -Method Post -Body $bytes `
        -ContentType 'application/octet-stream' -TimeoutSec 120
    $sid = $up.song.id
    Write-Host "    歌曲 id=$sid，工作=$($up.job)"
    $j = Wait-Job $up.job
    if ($j.status -ne 'done') { throw "抽音軌失敗：$($j.error)" }

    $song = Invoke-RestMethod "$base/api/songs/$sid"
    Write-Host ("[3] 抽音軌完成：{0} / {1}s / 影片={2} {3}x{4} / 波形點={5} / 縮圖={6}" -f `
        $song.title, $song.duration, $song.has_video, $song.width, $song.height, $song.peaks.Count, $song.thumb)

    Write-Host "[4] 快速分離…"
    $sep = Invoke-RestMethod "$base/api/songs/$sid/separate" -Method Post `
        -Body '{"mode":"fast"}' -ContentType 'application/json' -TimeoutSec 30
    $j = Wait-Job $sep.job
    if ($j.status -ne 'done') { throw "分離失敗：$($j.error)" }

    $song = Invoke-RestMethod "$base/api/songs/$sid"
    Write-Host ("    狀態={0} 引擎={1} 模型={2} KEY={3}" -f $song.status, $song.engine, $song.model, $song.key)
    Write-Host ("    路徑：伴奏={0}" -f $song.paths.instrumental)

    Write-Host "[5] 媒體串流（Range 請求）…"
    Add-Type -AssemblyName System.Net.Http
    $client = New-Object System.Net.Http.HttpClient
    $req = New-Object System.Net.Http.HttpRequestMessage('GET', "$base$($song.paths.karaoke)")
    $req.Headers.Range = New-Object System.Net.Http.Headers.RangeHeaderValue(0, 1023)
    $resp = $client.SendAsync($req).GetAwaiter().GetResult()
    $body = $resp.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult()
    Write-Host ("    卡拉OK 檔：HTTP {0}，取得 {1} bytes，Content-Range={2}" -f `
        [int]$resp.StatusCode, $body.Length, $resp.Content.Headers.ContentRange)
    $client.Dispose()

    Write-Host "[6] 升 2 個半音…"
    $k = Invoke-RestMethod "$base/api/songs/$sid/key" -Method Post `
        -Body '{"semitones":2}' -ContentType 'application/json' -TimeoutSec 30
    if ($k.job) { $j = Wait-Job $k.job; if ($j.status -ne 'done') { throw "變調失敗：$($j.error)" } }
    $song = Invoke-RestMethod "$base/api/songs/$sid"
    Write-Host ("    KEY 現在 = {0:+0;-0;0}，伴奏路徑 = {1}" -f $song.key, $song.paths.instrumental)

    Write-Host "[7] 匯出 ZIP…"
    $zipPath = Join-Path $root 'data\tmp\export_test.zip'
    $dl = Invoke-WebRequest "$base/api/songs/$sid/export.zip?kinds=instrumental,vocals,karaoke,mix,original" `
        -TimeoutSec 120
    [System.IO.File]::WriteAllBytes($zipPath, $dl.Content)
    $mb = [math]::Round((Get-Item $zipPath).Length / 1MB, 2)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
    $entries = $archive.Entries | ForEach-Object { $_.FullName }
    $archive.Dispose()
    Write-Host ("    ZIP {0} MB，內容：{1}" -f $mb, ($entries -join ' | '))

    Write-Host "[8] 改歌名與歌詞…"
    $patch = Invoke-RestMethod "$base/api/songs/$sid" -Method Patch `
        -Body '{"title":"測試曲","artist":"測試歌手","lyrics":"[00:01.00] 第一句\n[00:05.00] 第二句"}' `
        -ContentType 'application/json' -TimeoutSec 30
    Write-Host ("    標題={0} 歌手={1} 歌詞行數={2}" -f $patch.title, $patch.artist, ($patch.lyrics -split "`n").Count)

    Write-Host "[9] 刪除歌曲…"
    Invoke-RestMethod "$base/api/songs/$sid" -Method Delete -TimeoutSec 30 | Out-Null
    $list = Invoke-RestMethod "$base/api/songs"
    Write-Host ("    剩餘歌曲數 = {0}" -f $list.songs.Count)

    Write-Host "`n全部通過 ✔"
}
catch {
    Write-Host "`n失敗 ✘ $_" -ForegroundColor Red
    Get-Content (Join-Path $root 'data\api_test.err') -Tail 20 -ErrorAction SilentlyContinue
    exit 1
}
finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
}
