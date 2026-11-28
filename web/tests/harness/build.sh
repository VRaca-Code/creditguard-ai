#!/bin/sh
# Build the browser harness into $1 (test-only; see shims/README.md).
set -e
H=$(cd "$(dirname "$0")" && pwd); WEB=$(cd "$H/../.." && pwd); OUT=$1
mkdir -p "$OUT"
# web/node_modules in CI; the build environment's preinstalled tools otherwise
MODS=${HARNESS_NODE_PATH:-$WEB/node_modules}; [ -d "$MODS/react-dom" ] || MODS=/opt/npm-tools/node_modules
ESBUILD=$MODS/.bin/esbuild; [ -x "$ESBUILD" ] || ESBUILD=/opt/npm-tools/node_modules/esbuild/bin/esbuild
NODE_PATH=$MODS "$ESBUILD" "$H/entry.tsx" --bundle --format=esm \
  --jsx=automatic --loader:.css=empty --tsconfig="$WEB/tsconfig.json" --define:process.env.NODE_ENV='"development"' \
  --define:process.env.NEXT_PUBLIC_API_BASE='""' \
  --alias:next/navigation="$H/shims/next-navigation.ts" --alias:next/link="$H/shims/next-link.tsx" \
  --alias:@tanstack/react-query="$H/shims/react-query.tsx" --alias:@xyflow/react="$H/shims/xyflow.tsx" \
  --alias:@xyflow/react/dist/style.css="$H/shims/empty.css" --alias:recharts="$H/shims/recharts.tsx" --alias:lucide-react="$H/shims/lucide.tsx" \
  --alias:@radix-ui/react-slot="$H/shims/radix-slot.tsx" --alias:@radix-ui/react-tabs="$H/shims/radix-tabs.tsx" \
  --outfile="$OUT/harness.js" --log-level=warning
TAILWIND_DIR=$MODS/tailwindcss node "$H/tailwind-compile.mjs" "$WEB" "$OUT/app.css" >/dev/null
printf '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>CreditGuard AI (harness)</title><link rel="stylesheet" href="app.css"></head><body><div id="root"></div><script type="module" src="harness.js"></script></body></html>' > "$OUT/index.html"
echo "harness built in $OUT"
