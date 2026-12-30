# پشتیبان‌گیری سامانه دانشیار — D-112
# دیتابیس (کپی سالم حتی وقتی سامانه روشن است) + پوشه‌ی بایگانی، روی هارد پشتیبان.
# اجرا:  powershell -ExecutionPolicy Bypass -File "<پوشه‌ی سامانه>\launcher\backup.ps1" -Dest "E:\Daneshyar-Backup"
param([Parameter(Mandatory = $true)][string]$Dest, [int]$Keep = 60)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$Root = Split-Path $PSScriptRoot -Parent
$Repo = Split-Path $Root -Parent
$Backend = Join-Path $Root "backend"

$Py = $null
foreach ($c in @("$Repo\.venv\Scripts\python.exe", "$Root\.venv\Scripts\python.exe", "$Backend\.venv\Scripts\python.exe")) { if (Test-Path $c) { $Py = $c; break } }
if (-not $Py) { $Py = "python" }

# همان جاهایی که سامانه استفاده می‌کند (متغیرهای محیطی DATABASE_URL و FILES_ROOT، وگرنه پیش‌فرض‌ها)
$Db = Join-Path $Backend "mosa_erp.db"
# D-166: آدرس دیتابیس از فایل database_url.txt (اگر سامانه روی PostgreSQL رفته باشد)
$UrlFile = Join-Path $Backend "database_url.txt"
if (-not $env:DATABASE_URL -and (Test-Path $UrlFile)) {
  $line = Get-Content $UrlFile -Encoding UTF8 | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith("#") } | Select-Object -First 1
  if ($line) { $env:DATABASE_URL = $line.Trim() }
}
$Pg = $false
if ($env:DATABASE_URL -like "postgresql*") { $Pg = $true }
if ($env:DATABASE_URL) {
  if ($env:DATABASE_URL -like "sqlite:///*") { $Db = $env:DATABASE_URL.Substring(10); if (-not [IO.Path]::IsPathRooted($Db)) { $Db = Join-Path $Backend $Db } }
  else { $Db = $null }
}
$Files = Join-Path $Backend "Mossese"
if ($env:FILES_ROOT) { $Files = $env:FILES_ROOT; if (-not [IO.Path]::IsPathRooted($Files)) { $Files = Join-Path $Backend $Files } }

$Stamp = Get-Date -Format "yyyy-MM-dd_HHmm"
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "db") | Out-Null

if ($Db) {
  if (-not (Test-Path $Db)) { throw "فایل دیتابیس پیدا نشد: $Db" }
  $Out = Join-Path $Dest "db\mosa_erp-$Stamp.db"
  & $Py -c "import sqlite3,sys;s=sqlite3.connect(sys.argv[1]);d=sqlite3.connect(sys.argv[2]);s.backup(d);d.close();s.close()" $Db $Out
  if ($LASTEXITCODE -ne 0) { throw "پشتیبان دیتابیس گرفته نشد" }
  Write-Host "دیتابیس: $Out" -ForegroundColor Green
  # فقط $Keep پشتیبان آخر دیتابیس نگه داشته می‌شود
  Get-ChildItem (Join-Path $Dest "db") -Filter "mosa_erp-*.db" | Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item -Force
}

if ($Pg) {
  $Out = Join-Path $Dest "db\daneshyar-$Stamp.dump"
  Push-Location $Backend
  & $Py -c "import sys;from pathlib import Path;from app.auto_backup import pg_dump_to;pg_dump_to(Path(sys.argv[1]))" $Out
  $code = $LASTEXITCODE
  Pop-Location
  if ($code -ne 0) { throw "پشتیبان PostgreSQL (pg_dump) گرفته نشد" }
  Write-Host "دیتابیس (PostgreSQL): $Out" -ForegroundColor Green
  Get-ChildItem (Join-Path $Dest "db") -Filter "daneshyar-*.dump" | Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item -Force
}

if (Test-Path $Files) {
  # /E: همه‌ی پوشه‌ها؛ چیزی از پشتیبان پاک نمی‌شود (حتی اگر در سامانه پاک شده باشد)
  robocopy "$Files" (Join-Path $Dest "Mossese") /E /R:1 /W:1 /NP /NFL /NDL /LOG:"$(Join-Path $Dest 'last-backup.log')" | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "کپی پوشه‌ی بایگانی خطا داشت؛ last-backup.log را ببینید" }
  Write-Host "بایگانی: $(Join-Path $Dest 'Mossese')" -ForegroundColor Green
} else {
  Write-Host "پوشه‌ی بایگانی پیدا نشد: $Files" -ForegroundColor Yellow
}
"$(Get-Date -Format 'yyyy-MM-dd HH:mm') OK" | Out-File -Append -Encoding utf8 (Join-Path $Dest "backup-history.txt")
