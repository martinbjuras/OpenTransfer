#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> Building React frontend..."
npm --prefix frontend ci || npm --prefix frontend install
npm --prefix frontend run build

echo "==> Packaging standalone macOS app with PyInstaller..."
.venv/bin/pyinstaller --noconfirm --clean packaging/opentransfer.spec

ARCH="$(uname -m)"
OUT_ZIP="dist/OpenTransfer-macOS-${ARCH}.zip"
OUT_DMG="dist/OpenTransfer-macOS-${ARCH}.dmg"

echo "==> Creating ZIP archive: ${OUT_ZIP}"
rm -f "$OUT_ZIP" "$OUT_DMG"
ditto -c -k --sequesterRsrc --keepParent "dist/OpenTransfer.app" "$OUT_ZIP"

if command -v hdiutil >/dev/null 2>&1; then
  echo "==> Creating DMG image: ${OUT_DMG}"
  DMG_STAGE="$(mktemp -d)"
  cp -R "dist/OpenTransfer.app" "${DMG_STAGE}/"
  ln -s /Applications "${DMG_STAGE}/Applications"
  hdiutil create -volname "OpenTransfer" -srcfolder "$DMG_STAGE" -ov -format UDZO "$OUT_DMG"
  rm -rf "$DMG_STAGE"
fi

echo "==> Done! Artifacts in dist/:"
ls -lh dist/OpenTransfer-macOS-*
