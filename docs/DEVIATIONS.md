# Deviations from the build plan

Each entry names what differs from `docs/BUILD_PLAN.md`, why, and which check proved it necessary.

1. **`frame-ancestors` moved out of the `<meta>` CSP (site, worker).** Browsers ignore `frame-ancestors`
   in a `<meta>` policy and Chromium logs a console error, which fails the required e2e test "zero console
   errors". The directive is now sent as a real `Content-Security-Policy` header (plus `X-Frame-Options: DENY`)
   by the Vite preview server and by `worker/index.js`. The rest of the policy is unchanged in `index.html`.
2. **P0 walking-skeleton sample has two components, not one.** `scripts/check.sh` validates
   `"$TMP"/visa/*.json`; a one-component sample has no edge, hence no Visa file, and the glob would fail. The
   smallest sample that keeps the gate meaningful has one edge (`cart -> catalog`).
3. **Credentials.** There is no `../.env`; Cloudflare credentials are read from a sibling project's `.env`
   and the GitHub token from `gh auth token`, as the task allows.
