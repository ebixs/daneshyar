# اجرای کامل سامانه روی ویندوز (با آیکون دسکتاپ) — D-95، D-96
# هر بار: آخرین تغییرات از گیت‌هاب ← بستن نسخه‌ی قبلی ← روشن کردن Backend ← باز شدن سامانه.
$ErrorActionPreference = "Continue"
$Host.UI.RawUI.WindowTitle = "سامانه دانشیار"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$Root = $PSScriptRoot
$Repo = Split-Path $Root -Parent
$RepoUrl = "https://github.com/ebixs/daneshyar.git"

function Step($t) { Write-Host ""; Write-Host $t -ForegroundColor Cyan }
function Fail($t) {
  Write-Host ""; Write-Host "!! $t" -ForegroundColor Red
  Write-Host "این پنجره را برای دیدن خطا نگه دارید؛ Enter برای بستن." ; [void](Read-Host); exit 1
}
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

Write-Host "================  سامانه دانشیار  ================" -ForegroundColor Yellow

# ---------------------------------------------------------------- ۱. به‌روزرسانی
Step "۱) دریافت آخرین تغییرات از گیت‌هاب..."
if (-not (Have git)) {
  Write-Host "   Git روی این کامپیوتر نصب نیست؛ به‌روزرسانی خودکار انجام نمی‌شود." -ForegroundColor Yellow
  Write-Host "   از https://git-scm.com/download/win نصبش کنید و دوباره آیکون را بزنید."
} else {
  if (-not (Test-Path (Join-Path $Repo ".git"))) {
    # پوشه از ZIP گیت‌هاب آمده؛ یک بار به نسخه‌ی گیت تبدیل می‌شود (فایل‌های داده‌ی شما دست نمی‌خورد)
    Write-Host "   این پوشه با ZIP دانلود شده؛ یک بار به گیت وصل می‌شود (ممکن است ورود به گیت‌هاب بخواهد)..."
    git -C "$Repo" init -q
    git -C "$Repo" remote add origin $RepoUrl 2>$null
    git -C "$Repo" fetch -q origin main
    if ($LASTEXITCODE -eq 0) {
      git -C "$Repo" reset -q --hard origin/main
      git -C "$Repo" branch -q -M main
      git -C "$Repo" branch -q --set-upstream-to=origin/main main
      Write-Host "   وصل شد." -ForegroundColor Green
    } else {
      Write-Host "   اتصال به گیت‌هاب ممکن نشد (اینترنت یا ورود)؛ با نسخه‌ی موجود ادامه می‌دهیم." -ForegroundColor Yellow
    }
  } else {
    git -C "$Root\frontend" checkout -- package-lock.json 2>$null
    # شاخه‌ی محلی به گیت‌هاب وصل نیست (مثلاً master به جای main)؛ یک بار به origin/main وصل می‌شود (D-97)
    git -C "$Repo" rev-parse --abbrev-ref "@{u}" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
      git -C "$Repo" fetch -q origin main
      git -C "$Repo" branch -q --set-upstream-to=origin/main 2>$null
    }
    git -C "$Repo" pull --ff-only
    if ($LASTEXITCODE -ne 0) { Write-Host "   git pull انجام نشد؛ با نسخه‌ی موجود ادامه می‌دهیم." -ForegroundColor Yellow }
  }
  if (Test-Path (Join-Path $Repo ".git")) {
    Write-Host ("   آخرین تغییر: " + (git -C "$Repo" log -1 --format="%cd · %s" --date=format:"%Y-%m-%d %H:%M"))
  }
}

# ---------------------------------------------------------------- ۲. بستن نسخه‌ی قبلی
Step "۲) بستن نسخه‌ی قبلی (اگر باز مانده)..."
# صاحب پورت ممکن است ناظر reload باشد که خودش مرده ولی سرورِ زیرمجموعه‌اش هنوز پورت را دارد (پنجره با ✕ بسته شده)؛
# پس هم صاحب پورت و هم پروسه‌های فرزندش با کل درخت بسته می‌شوند (D-98)
foreach ($port in 8000, 5173) {
  $owners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
  foreach ($o in $owners) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$o" -ErrorAction SilentlyContinue |
      ForEach-Object { taskkill /T /F /PID $_.ProcessId 2>$null | Out-Null }
    taskkill /T /F /PID $o 2>$null | Out-Null
  }
}
Start-Sleep -Milliseconds 800

# ---------------------------------------------------------------- ۳. Backend
Step "۳) روشن کردن Backend..."
$Py = $null
foreach ($c in @("$Repo\.venv\Scripts\python.exe", "$Root\.venv\Scripts\python.exe", "$Root\backend\.venv\Scripts\python.exe")) { if (Test-Path $c) { $Py = $c; break } }
if (-not $Py) {
  # پایتون خیلی تازه (مثل 3.15) برای بعضی بسته‌ها (pyyaml) نسخه‌ی آماده ندارد و نصب به Visual C++ گیر می‌کند؛
  # پس یک بار با پایتون پایدار (3.13 تا 3.10) یک .venv در backend ساخته می‌شود (D-97)
  $Base = $null
  if (Have py) {
    foreach ($v in "3.13", "3.12", "3.11", "3.10") {
      & py "-$v" -c "import sys" 2>$null
      if ($LASTEXITCODE -eq 0) { $Base = @("py", "-$v"); break }
    }
  }
  if (-not $Base -and (Have python)) { $Base = @("python") }
  if (-not $Base) { Fail "Python نصب نیست (python.org، نسخه‌ی 3.12 — هنگام نصب تیک Add to PATH را بزنید)." }
  Write-Host "   یک بار محیط پایتون سامانه ساخته می‌شود ($($Base -join ' '))..."
  $Exe = $Base[0]; $BaseArgs = @($Base | Select-Object -Skip 1)
  & $Exe @BaseArgs -m venv "$Root\backend\.venv"
  if (Test-Path "$Root\backend\.venv\Scripts\python.exe") { $Py = "$Root\backend\.venv\Scripts\python.exe" }
  else { Fail "ساخت محیط پایتون (.venv) ممکن نشد." }
}
Set-Location "$Root\backend"
& $Py -m pip install -q --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) {
  Fail "نصب بسته‌های پایتون انجام نشد (گزارش بالا). اگر پایتون شما خیلی تازه است (مثل 3.15)، Python 3.12 را از python.org نصب کنید، پوشه‌ی backend\.venv را پاک کنید و دوباره آیکون را بزنید."
}
# --reload: با ذخیره‌ی هر فایل backend\app، سرور خودش ظرف چند ثانیه دوباره راه می‌افتد و لازم نیست سامانه بسته و باز شود (D-98)؛ اگر درخواستی نیمه‌کاره مانده باشد، حداکثر ۳ ثانیه منتظرش می‌ماند تا reload گیر نکند
# ناظر reload سرور را به‌صورت پروسه‌ی فرزند اجرا می‌کند؛ پس هنگام بستن، کل درخت پروسه بسته می‌شود
function StopBackend { if ($Back) { taskkill /T /F /PID $Back.Id 2>$null | Out-Null } }
$Log = "$Root\backend.log"
# حالت پایدار (پیش‌فرض): بدون reload؛ ذخیره‌ی فایل کد سامانه‌ی در حال کار را عوض نمی‌کند و تغییرات با بستن و باز کردن دوباره اعمال می‌شود.
# حالت توسعه: اگر فایل backend\.dev وجود داشته باشد (یا DANESHYAR_DEV=1)، مثل قبل با reload اجرا می‌شود.
$UvArgs = @("-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000","--timeout-graceful-shutdown","3")
if ((Test-Path "$Root\backend\.dev") -or $env:DANESHYAR_DEV -eq "1") { $UvArgs += @("--reload","--reload-dir","app"); Write-Host "   (حالت توسعه: reload روشن)" -ForegroundColor DarkYellow }
$Back = Start-Process -FilePath $Py -ArgumentList $UvArgs `
          -WorkingDirectory "$Root\backend" -WindowStyle Hidden -PassThru -RedirectStandardError $Log -RedirectStandardOutput "$Root\backend.out.log"
$ok = $false
for ($i = 0; $i -lt 80; $i++) {
  try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2; $ok = $true; break } catch { Start-Sleep -Milliseconds 500 }
}
if (-not $ok) { Get-Content $Log -Tail 25 -ErrorAction SilentlyContinue; Fail "Backend روشن نشد (گزارش بالا)." }
Write-Host "   Backend آماده است — نسخه‌ی $($h.version)" -ForegroundColor Green

# ---------------------------------------------------------------- ۴. صفحه‌ی سامانه
Step "۴) باز کردن سامانه..."
if (-not (Have npm)) { StopBackend; Fail "Node.js نصب نیست (nodejs.org، نسخه‌ی LTS)." }
Set-Location "$Root\frontend"
if (-not (Test-Path "node_modules")) { npm install } else { npm install --silent 2>$null | Out-Null }
Start-Job -ScriptBlock {
  for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -UseBasicParsing "http://localhost:5173" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Milliseconds 500 } }
  Start-Process "http://localhost:5173"
} | Out-Null
Write-Host ""
Write-Host "سامانه باز است: http://localhost:5173" -ForegroundColor Green
Write-Host "تا وقتی با سامانه کار می‌کنید این پنجره را باز بگذارید؛ بستنش سامانه را خاموش می‌کند."
Write-Host ""
try { npm run dev -- --clearScreen false }
finally { StopBackend }
