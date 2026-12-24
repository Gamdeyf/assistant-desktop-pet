# 打包 Assistant 为 Windows onedir 程序。
# 生成的 dist\Assistant 需要整体保留，不能只拷贝 exe。
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root "env\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    $Python = "python"
}

$OutDir = Join-Path $Root "dist\Assistant"
$Icon = Join-Path $Root "assets\assistant_v2.ico"
$Entry = Join-Path $Root "run.py"

Write-Host "使用 Python: $Python"
& $Python -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "未安装 PyInstaller，请先执行: python -m pip install -r requirements.txt"
}

if (Test-Path -LiteralPath $OutDir) {
    Remove-Item -LiteralPath $OutDir -Recurse -Force
}

# 只收集运行所需资源和 Qt 插件，避免把录制/模型等大文件打进去。
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name Assistant `
    --distpath (Join-Path $Root "dist") `
    --workpath (Join-Path $Root "build") `
    --specpath (Join-Path $Root "build") `
    --paths (Join-Path $Root "src\python") `
    --hidden-import Tools.tools `
    --hidden-import UI.setting `
    --add-data "$Root\src\python\UI\style.qss;UI" `
    --add-data "$Root\src\python\Services\assets;Services\assets" `
    --icon $Icon `
    $Entry

if (-not (Test-Path -LiteralPath (Join-Path $OutDir "Assistant.exe"))) {
    throw "打包失败：未生成 Assistant.exe"
}

# 运行数据放在 exe 同级目录，Config 会自动定位到这里。
$DataDir = Join-Path $OutDir "data"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
Copy-Item -LiteralPath (Join-Path $Root "data\config.json") -Destination $DataDir -Force
Copy-Item -LiteralPath (Join-Path $Root "data\tools_instruction.txt") -Destination $DataDir -Force
Copy-Item -LiteralPath (Join-Path $Root "data\ICO.png") -Destination $DataDir -Force
if (Test-Path -LiteralPath (Join-Path $Root "data\char_names.json")) {
    Copy-Item -LiteralPath (Join-Path $Root "data\char_names.json") -Destination $DataDir -Force
}

$SpriteSrc = Join-Path $Root "data\sprites\pet_idle_boc4"
$SpriteDst = Join-Path $DataDir "sprites\pet_idle_boc4"
New-Item -ItemType Directory -Force -Path $SpriteDst | Out-Null
Copy-Item -Path (Join-Path $SpriteSrc "frame_*.png") -Destination $SpriteDst -Force
Copy-Item -LiteralPath (Join-Path $SpriteSrc "meta.json") -Destination $SpriteDst -Force

$WalkSrc = Join-Path $Root "data\sprites\pet_walk_boc4"
$WalkDst = Join-Path $DataDir "sprites\pet_walk_boc4"
New-Item -ItemType Directory -Force -Path $WalkDst | Out-Null
Copy-Item -Path (Join-Path $WalkSrc "frame_*.png") -Destination $WalkDst -Force
Copy-Item -LiteralPath (Join-Path $WalkSrc "meta.json") -Destination $WalkDst -Force

# 打包后做一次无窗口自检，确认资源和 Qt 都能加载。
$SmokeFile = Join-Path $env:TEMP "assistant_smoke_test.txt"
if (Test-Path -LiteralPath $SmokeFile) {
    Remove-Item -LiteralPath $SmokeFile -Force
}
$env:QT_QPA_PLATFORM = "offscreen"
$Process = Start-Process -FilePath (Join-Path $OutDir "Assistant.exe") `
    -ArgumentList "--smoke-test" `
    -WorkingDirectory $OutDir `
    -PassThru `
    -Wait

if (-not (Test-Path -LiteralPath $SmokeFile)) {
    throw "自检失败：程序未生成 $SmokeFile"
}

$Smoke = Get-Content -LiteralPath $SmokeFile -Raw
Write-Host "自检结果: $Smoke"
if ($Smoke -notmatch "frames=\d+") {
    throw "自检失败：没有加载到桌宠帧"
}

Write-Host ""
Write-Host "打包完成: $OutDir\Assistant.exe"
Write-Host "下一步: powershell -ExecutionPolicy Bypass -File .\scripts\create_shortcut.ps1"
