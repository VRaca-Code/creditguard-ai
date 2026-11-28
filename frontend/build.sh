#!/bin/sh
# Bundle the frontend into the backend's static folder. Uses the local esbuild,
# or ESBUILD=/path/to/esbuild if set.
set -e
cd "$(dirname "$0")"
OUT=../creditguard/static/app
ESBUILD=${ESBUILD:-./node_modules/.bin/esbuild}
rm -rf "$OUT" && mkdir -p "$OUT"
"$ESBUILD" src/main.tsx --bundle --minify --target=es2020 \
  --define:process.env.NODE_ENV='"production"' --jsx=automatic --outfile="$OUT/app.js"
cp index.html styles.css "$OUT/"
echo "built $OUT"
