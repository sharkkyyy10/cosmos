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
8. **Each corpus repository's test year is its last full calendar year with at least 30 commits.** The plan
   tests every repository on the last full calendar year before the lock (2025). junit4 and sinatra are
   nearly dormant there, so they use 2021 and 2024; the year is recorded in every result file.
9. **Hubble computes the heat kernel from one eigendecomposition.** `expm_multiply`'s cost grows with
   tau times the norm of the Laplacian, and the largest scales made it take many minutes on okhttp. For the
   symmetric normalised Laplacian, `exp(-tau L) = V exp(-tau Lambda) V^T` is the same operator, exact.
10. **The Limit uses a dense eigensolver up to 3,000 files.** `eigsh(which="SA")` converged very slowly
    for the smallest Laplacian eigenvalues (about 20 minutes on okhttp); dense `eigvalsh` takes seconds.
11. **Strata keeps the smaller of two content encodings.** Besides one zstd frame per blob against the
    previous version of the same path (the plan's method), it can store every blob in one long-window zstd
    frame with the versions of each path adjacent. On cobra this cut the archive from 637 kB to 399 kB, below
    the tar baseline. With generators allowed it builds the archive with and without executable compression
    and keeps the smaller: on the synthetic universe the generator record costs more than the derived
    file's compressed versions, so no file is stored as a generator there.
12. **Corpus placement has no telemetry or Visas.** The public repositories have no runtime, so Liquid
    Topology's replay forms units from forecast change independence alone and assumes every remote edge
    would be certified; the Constellation sample exercises the Visa gate instead.
13. **Unification's "separate" heuristics.** Redshift: age TTL (metric: tokens per correct answer). Strata:
    zstd -19 --long over a tar of blobs, with no footprint model (bits per commit). Event Horizon: BM25 only
    (support recall at 1,000 tokens). Wind Tunnel: training-year co-change clustering (held-out bits per
    commit). Liquid Topology: directory split (multi-unit deploys). Wins need non-overlapping 95% bootstrap
    intervals of the per-repository means; paired differences are reported alongside.
14. **Three deploy-toolkit fixes (Appendix A), each proven by a failing deploy.** Cloudflare answers asset bucket
    uploads with HTTP 202, which `deploy.sh` rejected; the SPA smoke check piped `curl` into `grep -q`, which
    exits at the first match and makes `curl` fail under `pipefail`; and assets were served without passing
    through the worker, so the frame-blocking headers of deviation 1 were missing on every asset.
    `deploy.sh` now accepts 202, lets `grep` read the whole page, and checks the header; `cf-assets.mjs` sets
    `run_worker_first: true`.
