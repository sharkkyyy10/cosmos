// Edge entry point: serves the static site and a health check.
// Every response forbids framing; browsers ignore frame-ancestors in a <meta> CSP, so it must be a header.
const SECURITY_HEADERS = {
  "content-security-policy": "frame-ancestors 'none'",
  "x-frame-options": "DENY",
};

function secure(res) {
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) out.headers.set(k, v);
  return out;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/healthz") {
      return secure(new Response("ok", { headers: { "content-type": "text/plain", "cache-control": "no-store" } }));
    }
    const res = await env.ASSETS.fetch(request);
    if (res.status === 404 && (request.headers.get("accept") || "").includes("text/html")) {
      return secure(await env.ASSETS.fetch(new Request(new URL("/index.html", url), request)));
    }
    return secure(res);
  },
};
