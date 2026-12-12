#!/bin/zsh
# Builds Anrufe.app and puts it in /Applications (or ~/Applications). Only needs the
# Xcode command line tools. The app remembers the path of this folder: if you move
# the folder, just build again.
#   ./bauen.sh          build + install
#   ./bauen.sh start    build + install + open
set -e
cd "$(dirname "$0")"
ORDNER="$(cd .. && pwd)"
B="build/Anrufe.app/Contents"
rm -rf build
mkdir -p "$B/MacOS" "$B/Resources"

echo "1/4 checking hoeren (mic)"
if [[ ! -x ../hoeren || ../hoeren.swift -nt ../hoeren ]]; then (cd .. && swiftc -O hoeren.swift -o hoeren); fi
if [[ ! -x ../pdftext || ../pdftext.swift -nt ../pdftext ]]; then (cd .. && swiftc -O pdftext.swift -o pdftext); fi

echo "2/4 compiling the app"
swiftc -O -parse-as-library Anrufe.swift -o "$B/MacOS/Anrufe" \
  -framework SwiftUI -framework WebKit -framework AVFoundation -framework CoreImage -framework Carbon 2>&1 | grep -v "^$" || true
[[ -x "$B/MacOS/Anrufe" ]] || { echo "Compiling failed"; exit 1; }

echo "3/4 icon"
swiftc -O icon.swift -o build/icon 2>/dev/null && ./build/icon >/dev/null && iconutil -c icns build/Anrufe.iconset -o "$B/Resources/Anrufe.icns"

echo "4/4 bundle + signature"
cp Info.plist "$B/Info.plist"
/usr/libexec/PlistBuddy -c "Add :AnrufeOrdner string $ORDNER" "$B/Info.plist"
printf 'APPL????' > "$B/PkgInfo"
xattr -cr build/Anrufe.app          # extended attributes (e.g. from cloud folders) break the signature
codesign --force --deep --sign - build/Anrufe.app
codesign --verify --deep --strict build/Anrufe.app && echo "signature ok"
ZIEL="/Applications/Anrufe.app"
[[ -w /Applications ]] || ZIEL="$HOME/Applications/Anrufe.app"
rm -rf "$ZIEL"
cp -R build/Anrufe.app "$ZIEL"
xattr -cr "$ZIEL"                    # the copy brings attributes along, so sign cleanly here
codesign --force --deep --sign - "$ZIEL"
codesign --verify --deep --strict "$ZIEL" && echo "installed signature ok"
echo "done: $ZIEL"
[[ "$1" == "start" ]] && open "$ZIEL" || true
