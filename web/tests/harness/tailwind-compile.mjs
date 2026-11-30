// Compile web/app/globals.css with the real Tailwind v4 compiler and the class candidates found in the sources.
//   node tailwind-compile.mjs <web dir> <out.css>   (TAILWIND_DIR: the tailwindcss package directory)
const tw = process.env.TAILWIND_DIR ?? "/opt/npm-tools/node_modules/tailwindcss";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
const { compile } = await import(pathToFileURL(resolve(tw, "dist/lib.mjs")).href);
import { readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
const web = process.argv[2];
const files = [];
const walk = (d) => { for (const f of readdirSync(d)) { const p = join(d, f); if (f === "node_modules" || f === "types") continue;
  statSync(p).isDirectory() ? walk(p) : /\.(tsx|ts)$/.test(f) && files.push(p); } };
["app", "components", "lib"].forEach((d) => walk(join(web, d)));
const candidates = new Set();
for (const f of files) for (const m of readFileSync(f, "utf8").matchAll(/[A-Za-z0-9_\-:\[\]\/\.\(\)%#=&>~*,"'@!]+/g))
  for (const c of m[0].split(/["'`]/)) if (c) candidates.add(c);
const compiler = await compile(readFileSync(join(web, "app/globals.css"), "utf8"), {
  base: join(web, "app"),
  loadStylesheet: async (id, base) => {
    const path = id === "tailwindcss" ? join(tw, "index.css") : join(base, id);
    return { path, base: dirname(path), content: readFileSync(path, "utf8") };
  },
});
const css = compiler.build([...candidates]);
writeFileSync(process.argv[3] ?? "/tmp/twcheck/out.css", css);
const must = [".bg-rail", ".text-rail-ink", ".border-dashed", ".bg-verified-bg", ".grid-cols-\\[240px_1fr\\]", ".validation-band",
              ".rounded-\\[var\\(--radius-card\\)\\]", ".data-\\[state\\=active\\]\\:border-action", ".text-ink-2"];
const missing = must.filter((s) => !css.includes(s));
console.log(`compiled ${css.length} bytes from ${files.length} files; theme colors: ${(css.match(/--color-(rail|ink|verified|action)[^:]*:/g) || []).length}`);
console.log(missing.length ? `MISSING: ${missing.join(" ")}` : "all checked utilities generated");
if (missing.length) process.exit(1);
