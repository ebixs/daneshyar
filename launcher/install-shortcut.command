#!/bin/bash
# یک بار اجرا کنید (دابل‌کلیک): آیکون «سامانه دانشیار» روی دسکتاپ ساخته می‌شود.
# با هر بار کلیک روی آن آیکون: git pull + اجرای سامانه + باز شدن در مرورگر (start.command).
main() {
  cd "$(dirname "$0")/.." || exit 1
  PROJECT="$(pwd)"
  APP="$HOME/Desktop/سامانه دانشیار.app"
  echo "ساخت میانبر روی دسکتاپ برای: $PROJECT"
  rm -rf "$APP"
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
  cat > "$APP/Contents/MacOS/launch" <<LAUNCH
#!/bin/bash
open -a Terminal "$PROJECT/start.command"
LAUNCH
  chmod +x "$APP/Contents/MacOS/launch" "$PROJECT/start.command"
  cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>سامانه دانشیار</string>
  <key>CFBundleDisplayName</key><string>سامانه دانشیار</string>
  <key>CFBundleIdentifier</key><string>ir.daneshyar.system</string>
  <key>CFBundleExecutable</key><string>launch</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1.0</string>
</dict></plist>
PLIST
  # آیکون از لوگوی موسسه
  ICONSET="$(mktemp -d)/AppIcon.iconset"; mkdir -p "$ICONSET"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$PROJECT/launcher/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    sips -z $((s*2)) $((s*2)) "$PROJECT/launcher/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns" && touch "$APP"
  echo
  echo "✔ آیکون «سامانه دانشیار» روی دسکتاپ ساخته شد. از این به بعد فقط روی آن کلیک کنید."
  echo "  (می‌توانید آن را به Dock هم بکشید.)"
  echo; echo "Enter برای بستن"; read -r
}
main "$@"
exit
