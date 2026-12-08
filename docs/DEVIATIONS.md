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
4. **Hubble plateaus need a minimum length (6 of 32 scales).** The plan defines a plateau as a run of
   consecutive partitions with VI < 0.05 but gives no minimum length. On the synthetic universes the true
   levels last 9-17 scales, while transitional partitions between them (modules of a group merging one
   pair at a time) last up to 5. Six scales (about a fifth of the log-tau range) gives exactly two plateaus
   on all eight seeds checked. Louvain robustness across seeds did not separate them, so it is not used.
5. **Holes normalise each simplex by its weakest face, with +2 smoothing.** "Time-decayed co-change frequency
   normalised to [0, 1]" was first implemented as division by the strongest edge: one always-together pair
   (the planted hidden coupling) squashed every other strength and no hole was found. Dividing an edge by its
   least active file and a triangle by its weakest edge (a conditional frequency) makes the planted ring the
   most persistent H1 class on all 11 synthetic repositories checked, with no in-module cycle above 0.25.
   The smoothing constant (2 decayed commits) was chosen on synthetic seeds 1-10; the corpus validation in
   P8 is the independent test. The ring reaches the 0.25 threshold on 9 of the 10 full-size seeds and on
   none of the small quick repository (0.248), where it is still the most persistent class.
6. **Redshift's benchmark states its query rate.** The token saving depends on how often the memory is
   consulted relative to how often code changes, which the plan leaves open. The claim is measured with the
   memory consulted at every commit (4 questions per commit); the result file also reports every 3rd and
   every 10th commit. At every 10th commit Redshift costs about as much as always re-reading (1.03x) and
   the age-TTL baseline is cheaper; this is stated on the site. Re-observation pays for a `git diff
   --numstat` and then for the diff or the file, whichever the numstat says is cheaper.
7. **Event Horizon reports a strict metric next to support recall, and its summary share was chosen off the
   benchmark.** Support recall counts a file when a single verbatim cited line of it is in the pack, so
   module summaries raise it cheaply. `horizon.json` therefore also reports full-file recall. The share of
   the budget summaries may take (0.4) was chosen on synthetic seeds 3 and 11 by a declared rule (the
   largest share whose full-file recall stays within 5 points of BM25 at the two smallest budgets) and then
   applied unchanged to the benchmark repository (seed 7). There, full-file recall is 1.5 points below BM25
   at 1,000 tokens and above it from 2,000 tokens.
