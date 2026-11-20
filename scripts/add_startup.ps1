# 将 Assistant V0.3 加入当前用户的开机启动项。
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Exe = Join-Path $Root "dist\Assistant\Assistant.exe"
$Icon = Join-Path $Root "assets\assistant_v2.ico"

if (-not (Test-Path -LiteralPath $Exe)) {
    throw "找不到 $Exe，请先运行 scripts\build_exe.ps1"
}

$Startup = [Environment]::GetFolderPath("Startup")
if ([string]::IsNullOrWhiteSpace($Startup)) {
    $Startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
}

$LinkPath = Join-Path $Startup "Assistant V0.3.lnk"
foreach ($old in @("Assistant V0.1.lnk", "Assistant V0.2.lnk")) {
    Remove-Item -LiteralPath (Join-Path $Startup $old) -Force -ErrorAction SilentlyContinue
}
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($LinkPath)
$Shortcut.TargetPath = $Exe
$Shortcut.WorkingDirectory = Split-Path -Parent $Exe
$Shortcut.IconLocation = "$Icon,0"
$Shortcut.Description = "Assistant 桌宠 V0.3"
$Shortcut.Save()

Write-Host "开机自启动已添加: $LinkPath"
