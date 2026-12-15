// Inline the built JS and CSS into one HTML file.
//
// The FastAPI preset serves only the files that exist in the repository's
// public/ directory; files a build step writes into public/assets are not
// published. So the app ships as a single self-contained page, which is also
// what the brief asks for: one HTML file, no external requests.

import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "web", "dist");

let html = readFileSync(join(dist, "index.html"), "utf8");

html = html.replace(
  /<script[^>]*src="([^"]+)"[^>]*><\/script>/,
  (_match, src) => {
    const code = readFileSync(join(dist, src.replace(/^\//, "")), "utf8")
      .replace(/<\/script/gi, "<\\/script");
    return `<script type="module">${code}</script>`;
  },
);

html = html.replace(
  /<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"[^>]*>/,
  (_match, href) => {
    const css = readFileSync(join(dist, href.replace(/^\//, "")), "utf8");
    return `<style>${css}</style>`;
  },
);

writeFileSync(join(root, "public", "index.html"), html);
console.log(`inlined page: ${html.length} bytes`);
