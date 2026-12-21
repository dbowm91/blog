#!/bin/bash
# Refresh marked.js from its CDN; Prism is generated with npm install && npm run build.

set -e

ASSETS_DIR="app/static/js/lib"
mkdir -p "$ASSETS_DIR"

curl -sL https://cdn.jsdelivr.net/npm/marked/marked.min.js -o "$ASSETS_DIR/marked.min.js"

echo "Assets updated successfully"
