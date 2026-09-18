#!/usr/bin/env bash
# Bootstrap the dockit toolchain. No sudo, no system pip.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

uv sync --extra dev

# Free fonts docx-layout embeds (spec 2026-09-18 §3.2). Never committed.
FONTS="$ROOT/vendor/fonts"
mkdir -p "$FONTS"
fetch_font () {   # fetch_font <url-of-zip> <glob-inside-zip>
  tmp="$(mktemp)"
  if curl -fsSL "$1" -o "$tmp" && unzip -o -j -q "$tmp" "$2" -d "$FONTS"; then
    :
  else
    echo "warn: $1 not fetched"
  fi
  rm -f "$tmp"
}
fetch_font https://github.com/microsoft/Selawik/archive/refs/heads/master.zip '*/fonts/Selawik-*.ttf'
fetch_font https://github.com/googlefonts/carlito/archive/refs/heads/main.zip '*/fonts/ttf/Carlito-*.ttf'
fetch_font https://github.com/googlefonts/caladea/archive/refs/heads/main.zip '*/fonts/ttf/Caladea-*.ttf'
fetch_font https://github.com/liberationfonts/liberation-fonts/files/7261482/liberation-fonts-ttf-2.1.5.tar.gz.zip '*Liberation*.ttf'
fetch_font https://github.com/SorkinType/Gelasio/archive/refs/heads/main.zip '*/fonts/ttf/Gelasio-*.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/latest/download/NotoSans-hinted.zip 'NotoSans-{Regular,Bold,Italic,BoldItalic}.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/latest/download/NotoSerif-hinted.zip 'NotoSerif-{Regular,Bold,Italic,BoldItalic}.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/latest/download/NotoSansMono-hinted.zip 'NotoSansMono-{Regular,Bold}.ttf'
# System copies are the fallback when a download fails (fontconfig, see fonts_embed.vendor_font).
for f in /usr/share/fonts/truetype/liberation/Liberation{Sans,Serif,Mono}-{Regular,Bold,Italic,BoldItalic}.ttf \
         /usr/share/fonts/truetype/crosextra/{Carlito,Caladea}-{Regular,Bold,Italic,BoldItalic}.ttf \
         /usr/share/fonts/truetype/noto/Noto{Sans,Serif,SansMono}-{Regular,Bold,Italic,BoldItalic}.ttf; do
  [ -f "$f" ] && [ ! -f "$FONTS/$(basename "$f")" ] && cp "$f" "$FONTS/"
done
echo "vendor fonts: $(ls "$FONTS" | wc -l)"

echo
echo "--- dockit doctor ---"
./bin/dockit doctor
