#!/bin/sh
set -eu

ASSETS_COMMIT="${ASSETS_COMMIT:-028c18f713baecad011301ff7a69acc39bcc2ae7}"
ICONS_LICENSE_URL="https://raw.githubusercontent.com/tangrams/icons/master/LICENSE.md"
ground_dir="$(cd "$(dirname "$0")/../.." && pwd)"
basemap_dir="${FP_BASEMAP_DIR:-$ground_dir/../../data/firepoint/basemap}"
target="$basemap_dir/assets"
archive_root="basemaps-assets-$ASSETS_COMMIT"

staging="$(mktemp -d)"
trap 'rm -rf "$staging"' EXIT

curl -fsSL "https://github.com/protomaps/basemaps-assets/archive/$ASSETS_COMMIT.tar.gz" -o "$staging/assets.tar.gz"
mkdir "$staging/tree"
tar -xzf "$staging/assets.tar.gz" -C "$staging/tree" --strip-components=1 \
  "$archive_root/README.md" \
  "$archive_root/fonts/OFL.txt" \
  "$archive_root/fonts/Noto Sans Regular" \
  "$archive_root/fonts/Noto Sans Medium" \
  "$archive_root/fonts/Noto Sans Italic" \
  "$archive_root/fonts/Noto Sans Devanagari Regular v1" \
  "$archive_root/sprites/v4"
curl -fsSL "$ICONS_LICENSE_URL" -o "$staging/tree/sprites/LICENSE.tangrams-icons.md"
echo "$ASSETS_COMMIT" > "$staging/tree/COMMIT"

mkdir -p "$basemap_dir"
rm -rf "$target.new"
cp -R "$staging/tree" "$target.new"
rm -rf "$target"
mv "$target.new" "$target"
echo "basemap assets $ASSETS_COMMIT -> $target"
