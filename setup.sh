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
# A face already in vendor/ is never replaced (`unzip -n`, `[ -f ] ||`): the
# docx-layout baselines are measured with the files that are there, and
# a newer upstream build of the same face moves them -- Noto v2.015's
# usWinDescent is 395 against the Debian v2.004 copy's 293, and
# LibreOffice sets every tier-3 baseline 0.1em lower for it (tes4
# mean_dy 0.89 -> 2.15, tes3 3.82 -> 4.50). Delete a file to refetch it.
FONTS="$ROOT/vendor/fonts"
mkdir -p "$FONTS"
fetch_font () {   # fetch_font <url-of-zip> <glob-inside-zip>
  # One shell glob per family, `unzip`'s own syntax: it does NOT brace-
  # expand, so a pattern like 'NotoSans-{Regular,Bold}.ttf' is matched
  # literally (exit 11, "filename not matched") and extracts nothing --
  # which is what happened here until the system-copy loop below hid it.
  tmp="$(mktemp)"
  if curl -fsSL "$1" -o "$tmp" && unzip -n -j -q "$tmp" "$2" -d "$FONTS"; then
    :
  else
    echo "warn: $1 not fetched"
  fi
  rm -f "$tmp"
}
fetch_tar () {    # fetch_tar <url-of-tar.gz> <glob-inside-tar>
  tmp="$(mktemp)"; dir="$(mktemp -d)"
  if curl -fsSL "$1" -o "$tmp" && tar xzf "$tmp" -C "$dir" --wildcards "$2"; then
    for f in $(find "$dir" -name '*.ttf'); do
      [ -f "$FONTS/$(basename "$f")" ] || cp "$f" "$FONTS/"
    done
  else
    echo "warn: $1 not fetched"
  fi
  rm -rf "$tmp" "$dir"
}
# Selawik: the branch zip is sources only (.glyphs/UFO); the compiled faces
# are the 1.01 release's `selawk.ttf`/`selawkb.ttf`, named unlike the
# `<Family>-<Cut>.ttf` `vendor_font` reads -- a rename step, not ruled on.
fetch_font https://github.com/microsoft/Selawik/archive/refs/heads/master.zip '*/fonts/Selawik-*.ttf'
fetch_font https://github.com/googlefonts/carlito/archive/refs/heads/main.zip '*/fonts/ttf/Carlito-*.ttf'
fetch_font https://github.com/googlefonts/caladea/archive/refs/heads/master.zip '*/fonts/ttf/Caladea-*.ttf'
# The Liberation release asset is a tar.gz (the ".tar.gz.zip" the file
# server once wrapped it in has no ttf a zip glob can match).
fetch_tar https://github.com/liberationfonts/liberation-fonts/files/7261482/liberation-fonts-ttf-2.1.5.tar.gz '*/Liberation*.ttf'
fetch_font https://github.com/SorkinType/Gelasio/archive/refs/heads/main.zip '*/fonts/ttf/Gelasio-*.ttf'
# Noto LGC publishes one release PER family, so `releases/latest` is
# whichever family shipped last (NotoSerif-v2.015 on 2026-09-19) and its
# asset is `<Family>-<version>.zip`; pin each family's own release. The
# zip carries every weight and width (60 files per family, ~30 MB);
# `[RBI][eot]` is the one glob that takes Regular, Bold, Italic and
# BoldItalic and leaves Black, ExtraBold, Light, Medium, SemiBold, Thin
# and the Condensed widths behind.
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/download/NotoSans-v2.015/NotoSans-v2.015.zip '*/hinted/ttf/NotoSans-[RBI][eot]*.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/download/NotoSerif-v2.015/NotoSerif-v2.015.zip '*/hinted/ttf/NotoSerif-[RBI][eot]*.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/download/NotoSansMono-v2.014/NotoSansMono-v2.014.zip '*/hinted/ttf/NotoSansMono-[RBI][eot]*.ttf'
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
