# start.ps1 - 一键启动面试实时助手（后端 + 前端）
# 用法: 双击工作区里的 "面试助手.lnk"，或双击 start.cmd，或
#       powershell -ExecutionPolicy Bypass -File .\start.ps1
#
# 已经在运行的服务会自动跳过，可以重复执行。

param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = (Get-Command python -ErrorAction Stop).Source }
$npm = (Get-Command npm.cmd -ErrorAction Stop).Source

$tmp = $env:TEMP
$srvOut = Join-Path $tmp "ia_srv.out.log"
$srvErr = Join-Path $tmp "ia_srv.err.log"
$webOut = Join-Path $tmp "ia_web.out.log"
$webErr = Join-Path $tmp "ia_web.err.log"

function Test-Port([int]$Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

Write-Host ""
Write-Host "=== 面试实时助手 · 启动 ===" -ForegroundColor Cyan
Write-Host ""

# ---------------- 后端 (FastAPI + Whisper + Chroma) ----------------
if (Test-Port 8000) {
    Write-Host "[后端] 已在运行 (http://127.0.0.1:8000)，跳过启动。" -ForegroundColor Yellow
} else {
    if (-not (Test-Path $python)) { throw "找不到 Python: $python" }

    $env:PYTHONIOENCODING = "utf-8"
    $env:PYTHONUTF8 = "1"
    # 首次启动允许下载模型；模型缓存后可自行设置 HF_HUB_OFFLINE=1
    $env:NO_PROXY = "localhost,127.0.0.1,::1"
    $env:no_proxy = "localhost,127.0.0.1,::1"

    $proc = Start-Process -FilePath $python `
        -ArgumentList "-m", "uvicorn", "interview_agent.main:app", "--host", "127.0.0.1", "--port", "8000" `
        -WorkingDirectory (Join-Path $root "backend") `
        -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $srvOut -RedirectStandardError $srvErr
    Set-Content -Path (Join-Path $tmp "ia_srv.pid") -Value $proc.Id
    Write-Host "[后端] 已启动 pid=$($proc.Id)，正在加载 Whisper 模型和向量库..." -ForegroundColor Green

    $ok = $false
    foreach ($i in 1..90) {
        Start-Sleep -Seconds 1
        if ($proc.HasExited) { throw "后端启动失败，请查看日志: $srvErr" }
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:8000/api/audio/diagnostics" -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { $ok = $true; break }
        } catch { }
    }
    if ($ok) {
        Write-Host "[后端] 就绪。" -ForegroundColor Green
    } else {
        Write-Host "[后端] 等待超时（模型可能还在加载），稍后刷新页面即可。日志: $srvErr" -ForegroundColor Yellow
    }
}

# ---------------- 前端 (Vite dev server) ----------------
if (Test-Port 5173) {
    Write-Host "[前端] 已在运行 (http://127.0.0.1:5173)，跳过启动。" -ForegroundColor Yellow
} else {
    if (-not (Test-Path $npm)) { throw "找不到 npm: $npm" }

    $web = Start-Process -FilePath $npm `
        -ArgumentList "run", "dev" `
        -WorkingDirectory (Join-Path $root "frontend") `
        -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $webOut -RedirectStandardError $webErr
    Set-Content -Path (Join-Path $tmp "ia_web.pid") -Value $web.Id
    Write-Host "[前端] 已启动 pid=$($web.Id)" -ForegroundColor Green

    $ok = $false
    foreach ($i in 1..45) {
        Start-Sleep -Seconds 1
        if ($web.HasExited) { throw "前端启动失败，请查看日志: $webErr" }
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:5173/" -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { $ok = $true; break }
        } catch { }
    }
    if ($ok) {
        Write-Host "[前端] 就绪。" -ForegroundColor Green
    } else {
        Write-Host "[前端] 等待超时，日志: $webErr" -ForegroundColor Yellow
    }
}

$url = "http://127.0.0.1:5173/audio"
Write-Host ""
Write-Host "面试页面: $url" -ForegroundColor Cyan
Write-Host "用法: 按 F2 开始/停止截取面试官的问题（或点页面上的录制按钮）。" -ForegroundColor Cyan
Write-Host "停止服务: 双击工作区里的 stop.cmd" -ForegroundColor DarkGray
Write-Host ""

if (-not $NoBrowser) { Start-Process $url }
