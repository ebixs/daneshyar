#!/bin/bash
# اجرای کامل سامانه روی مک — با آیکون روی دسکتاپ یا دابل‌کلیک روی همین فایل (D-94، D-95)
# هر بار: آخرین نسخه از گیت‌هاب، نصب وابستگی‌های تازه، بستن نسخه‌ی قبلیِ در حال اجرا،
# روشن کردن Backend و صبر تا آماده شود، بعد باز شدن سامانه در مرورگر.
# (همه‌چیز داخل main است تا اگر git pull همین فایل را عوض کرد، اجرای فعلی به‌هم نریزد)
main() {
  cd "$(dirname "$0")" || exit 1
  ROOT="$(pwd)"
  REPO="$(git -C "$ROOT" rev-parse --show-toplevel 2>/dev/null)"
  printf '\033]0;سامانه دانشیار\007'
  echo "================  سامانه دانشیار  ================"
  echo
  echo "۱) دریافت آخرین تغییرات از گیت‌هاب..."
  if [ -n "$REPO" ]; then
    # npm گاهی package-lock را عوض می‌کند؛ نباید جلوی git pull را بگیرد
    git -C "$ROOT/frontend" checkout -- package-lock.json 2>/dev/null
    if git -C "$REPO" pull --ff-only; then
      echo "   آخرین تغییر: $(git -C "$REPO" log -1 --format='%cd · %s' --date=format:'%Y-%m-%d %H:%M' | cut -c1-110)"
    else
      echo "   !! git pull انجام نشد (اینترنت یا تغییر محلی)؛ با نسخه‌ی موجود ادامه می‌دهیم"
    fi
  fi

  echo "۲) بستن نسخه‌ی قبلی (اگر باز مانده)..."
  for port in 8000 5173; do
    pids=$(lsof -ti tcp:$port 2>/dev/null); [ -n "$pids" ] && kill $pids 2>/dev/null
  done
  sleep 1

  echo "۳) روشن کردن Backend..."
  cd "$ROOT/backend" || exit 1
  PY=python3
  [ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python"
  [ -x "$ROOT/backend/.venv/bin/python" ] && PY="$ROOT/backend/.venv/bin/python"
  [ -n "$REPO" ] && [ -x "$REPO/.venv/bin/python" ] && PY="$REPO/.venv/bin/python"
  "$PY" -m pip install -q -r requirements.txt 2>&1 | grep -v "^\[notice\]" | tail -3
  "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > "$ROOT/backend.log" 2>&1 &
  BACK=$!
  trap 'kill $BACK 2>/dev/null' EXIT
  for i in $(seq 1 60); do curl -s http://127.0.0.1:8000/health >/dev/null && break; sleep 0.5; done
  if ! curl -s http://127.0.0.1:8000/health >/dev/null; then
    echo "   !! Backend روشن نشد. آخر گزارش خطا:"; tail -25 "$ROOT/backend.log"
    echo; echo "این پنجره را برای پیام خطا نگه دارید (Enter برای بستن)"; read -r; exit 1
  fi
  echo "   Backend آماده است — $(curl -s http://127.0.0.1:8000/health)"

  echo "۴) باز کردن سامانه..."
  cd "$ROOT/frontend" || exit 1
  if [ ! -d node_modules ]; then npm install; else npm install --silent >/dev/null 2>&1; fi
  (for i in $(seq 1 40); do curl -s http://localhost:5173 >/dev/null && break; sleep 0.5; done; open http://localhost:5173) &
  echo
  echo "سامانه باز است: http://localhost:5173"
  echo "تا وقتی با سامانه کار می‌کنید این پنجره را باز بگذارید؛ بستنش سامانه را خاموش می‌کند."
  echo
  npm run dev -- --clearScreen false
}
main "$@"
exit
