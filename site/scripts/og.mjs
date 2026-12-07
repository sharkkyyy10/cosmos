// Render public/og.png (1200x630), the Open Graph card. Run: node scripts/og.mjs
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const font = (p) => readFileSync(join(root, "node_modules", p)).toString("base64");
const serif = font("@fontsource/newsreader/files/newsreader-latin-600-normal.woff2");
const mono = font("@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2");
const orbits = Array.from({ length: 6 }, (_, i) => {
  const a = (i * Math.PI) / 3;
  const cx = 960 + 170 * Math.cos(a);
  const cy = 315 + 170 * Math.sin(a);
  const sats = Array.from({ length: 7 }, (_, j) => {
    const b = (j * 2 * Math.PI) / 7 + i;
    return `<circle cx="${cx + 40 * Math.cos(b)}" cy="${cy + 40 * Math.sin(b)}" r="5" fill="#1F2328"/>`;
  }).join("");
  return `<circle cx="${cx}" cy="${cy}" r="24" fill="#ECE9F6" stroke="#3B2F8F" stroke-width="2"/>${sats}`;
}).join("");
const html = `<!doctype html><html><head><style>
@font-face{font-family:N;src:url(data:font/woff2;base64,${serif})}
@font-face{font-family:M;src:url(data:font/woff2;base64,${mono})}
body{margin:0;width:1200px;height:630px;background:#FBFAF6;color:#1F2328;font-family:N}
.k{font:20px M;color:#3B2F8F;letter-spacing:.05em;position:absolute;left:72px;top:72px}
h1{position:absolute;left:72px;top:110px;width:640px;font-size:64px;line-height:1.08;margin:0}
p{position:absolute;left:72px;top:440px;width:620px;font:22px/1.5 M;color:#4A4F55;margin:0}
svg{position:absolute;left:0;top:0}
</style></head><body>
<svg width="1200" height="630">${orbits}<line x1="0" y1="600" x2="1200" y2="600" stroke="#E6E2D8"/></svg>
<div class="k">MEANING BUDGET LAB · COSMOS</div>
<h1>Your codebase has a forecast, a limit and a proof.</h1>
<p>One forecast of change, measured in bits. Every claim ships with a certificate that can fail.</p>
</body></html>`;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.setContent(html);
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: join(root, "public/og.png") });
await browser.close();
console.log("wrote public/og.png");
