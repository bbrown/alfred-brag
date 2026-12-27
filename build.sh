#!/bin/sh
# Builds dist/Brag.alfredworkflow from workflow/ and README.md.
set -eu
cd "$(dirname "$0")"
plutil -lint workflow/info.plist
mkdir -p dist
rm -f dist/Brag.alfredworkflow
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp workflow/info.plist workflow/brag.py workflow/template.md workflow/icon.png README.md "$stage"
# Alfred shows this text under "About this Workflow".
plutil -replace readme -string "$(cat README.md)" "$stage/info.plist"
(cd "$stage" && zip -qr - .) > dist/Brag.alfredworkflow
echo "Built dist/Brag.alfredworkflow"
