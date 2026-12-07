import { defineConfig } from "vite";

// frame-ancestors is ignored (with a console error) inside a <meta> CSP, so it is sent as a real header:
// here by the preview server, in production by worker/index.js. The rest of the policy is in index.html.
const FRAME_HEADERS = {
  "Content-Security-Policy": "frame-ancestors 'none'",
  "X-Frame-Options": "DENY",
};

export default defineConfig({
  build: { target: "es2022", assetsInlineLimit: 0, sourcemap: false },
  preview: { headers: FRAME_HEADERS },
});
