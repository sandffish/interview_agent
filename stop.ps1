# stop.ps1 - 停止面试实时助手（后端 + 前端）
# 用法: 双击 stop.cmd，或 powershell -ExecutionPolicy Bypass -File .\stop.ps1

$tmp = $env:TEMP

Write-Host ""
Write-Host "=== 停止面试实时助手 ===" -ForegroundColor Cyan

# 1) 按 pid 文件结束整棵进程树（npm.cmd 会派生子进程）
foreach ($name in @("ia_srv.pid", "ia_web.pid")) {
    $file = Join-Path $tmp $name
    if (-not (Test-Path $file)) { continue }
    $procId = (Get-Content $file -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($procId -and $procId -match "^\d+$") {
        taskkill /PID $procId /T /F 2>$null | Out-Null
        Write-Host "已停止 $name (pid=$procId)"
    }
    Remove-Item $file -Force -ErrorAction SilentlyContinue
}

# 2) 兜底：清理仍占用端口的进程（例如 pid 文件丢失/过期）
foreach ($port in @(8000, 5173)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $owner = $c.OwningProcess
        if ($owner -and $owner -ne 0) {
            taskkill /PID $owner /T /F 2>$null | Out-Null
            Write-Host "已停止端口 $port 上的进程 (pid=$owner)"
        }
    }
}

Write-Host "完成。日志在 $tmp\ia_*.log" -ForegroundColor Green
Write-Host ""
